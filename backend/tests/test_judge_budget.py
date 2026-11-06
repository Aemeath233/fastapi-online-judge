"""发布前最坏运行预算：公式单元测试与 publish 集成校验（P3-R4）。"""

from __future__ import annotations

import json

import httpx
import pytest_asyncio
from sqlalchemy import select, text

from app.core.db import session_scope
from app.judge.budget import effective_wall_ms, estimate_worst_case
from app.models import Problem, ProblemVersion
from tests.conftest import login, write
from tests.test_admin_accounts import make_admin
from tests.test_admin_problems import ADMIN_PASSWORD, create_problem
from tests.test_package_validation import build_zip

LIMITS_OK = {
    "cpu_ms": 1000,
    "wall_ms": 3000,
    "memory_bytes": 268435456,
    "output_bytes": 4194304,
}
LIMITS_LOW = {**LIMITS_OK, "wall_ms": 2000}
LIMITS_HUGE = {**LIMITS_OK, "wall_ms": 60000}
DEFAULTS_CPP = dict(LIMITS_OK)
DEFAULTS_PY = {**LIMITS_OK, "wall_ms": 5000}


@pytest_asyncio.fixture
async def admin(app):
    await make_admin()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        response = await login(client, "root", ADMIN_PASSWORD)
        assert response.status_code == 200, response.text
        yield client


def many_case_package(count: int) -> bytes:
    manifest = {
        "format_version": 1,
        "name": "budget",
        "cases": [
            {
                "id": f"{index:03d}",
                "input": f"tests/{index:03d}.in",
                "answer": f"tests/{index:03d}.out",
            }
            for index in range(1, count + 1)
        ],
    }
    files = {"manifest.json": json.dumps(manifest).encode()}
    for index in range(1, count + 1):
        files[f"tests/{index:03d}.in"] = b"0\n"
        files[f"tests/{index:03d}.out"] = b"0\n"
    return build_zip(files)


async def upload_package(admin: httpx.AsyncClient, problem_id: str, payload: bytes) -> str:
    response = await write(
        admin,
        "POST",
        f"/api/v1/admin/problems/{problem_id}/test-suites",
        files={"file": ("pkg.zip", payload, "application/zip")},
    )
    assert response.status_code == 201, response.text
    return response.json()["test_suite_id"]


def test_budget_formula_units() -> None:
    estimate = estimate_worst_case(
        version_limits=LIMITS_OK,
        language_defaults=[("cpp17", DEFAULTS_CPP), ("python3", DEFAULTS_PY)],
        case_count=10,
        compile_wall_ms=20_000,
        overhead_seconds=5,
    )
    # 版本 limits 是实际生效值（含 wall_ms=3000），两种语言都取 3000
    assert estimate.language_key == "cpp17"
    assert estimate.wall_ms == 3000
    assert estimate.compile_seconds == 20.0
    assert estimate.run_seconds == 30.0
    assert estimate.total_seconds == 55.0

    # 版本未设置 wall_ms 时回退到 profile defaults，取允许语言中的较大值
    fallback = estimate_worst_case(
        version_limits={"cpu_ms": 1000, "memory_bytes": 268435456, "output_bytes": 4194304},
        language_defaults=[("cpp17", DEFAULTS_CPP), ("python3", DEFAULTS_PY)],
        case_count=10,
        compile_wall_ms=20_000,
        overhead_seconds=5,
    )
    assert fallback.language_key == "python3"
    assert fallback.wall_ms == 5000
    assert fallback.total_seconds == 75.0

    empty = estimate_worst_case(
        version_limits=LIMITS_OK,
        language_defaults=[],
        case_count=2,
        compile_wall_ms=20_000,
        overhead_seconds=5,
    )
    assert empty.language_key is None and empty.wall_ms == 3000
    assert empty.total_seconds == 31.0
    assert effective_wall_ms(None, DEFAULTS_PY) == 5000
    assert effective_wall_ms({"wall_ms": 2000}, DEFAULTS_PY) == 2000


async def test_publish_rejects_over_budget_and_accepts_after_limit_reduction(admin):
    detail = await create_problem(admin, slug="budget-publish")
    problem_id = detail["id"]
    version_id = detail["versions"][0]["id"]
    suite_id = await upload_package(admin, problem_id, many_case_package(60))
    bound = await write(
        admin,
        "PATCH",
        f"/api/v1/admin/versions/{version_id}",
        json={"statement_md": "预算题", "test_suite_id": int(suite_id)},
    )
    assert bound.status_code == 200, bound.text

    rejected = await write(
        admin,
        "POST",
        f"/api/v1/admin/versions/{version_id}/publish",
    )
    # 默认 wall_ms=3000：60*3 + 编译 20 + 余量 5 = 205 > 180
    assert rejected.status_code == 422, rejected.text
    body = rejected.json()
    assert body["code"] == "BUDGET_EXCEEDED"
    assert body["details"]["case_count"] == 60
    assert body["details"]["budget_seconds"] == 180
    assert body["details"]["worst_case_seconds"] == 205.0

    patched = await write(
        admin,
        "PATCH",
        f"/api/v1/admin/versions/{version_id}",
        json={"limits": LIMITS_LOW},
    )
    assert patched.status_code == 200, patched.text
    published = await write(admin, "POST", f"/api/v1/admin/versions/{version_id}/publish")
    assert published.status_code == 200, published.text


async def test_existing_published_problem_is_not_retroactively_blocked(admin):
    detail = await create_problem(admin, slug="budget-legacy")
    problem_id = detail["id"]
    version_id = detail["versions"][0]["id"]
    suite_id = await upload_package(admin, problem_id, many_case_package(60))
    patched = await write(
        admin,
        "PATCH",
        f"/api/v1/admin/versions/{version_id}",
        json={"statement_md": "历史题", "test_suite_id": int(suite_id), "limits": LIMITS_LOW},
    )
    assert patched.status_code == 200, patched.text
    published = await write(admin, "POST", f"/api/v1/admin/versions/{version_id}/publish")
    assert published.status_code == 200, published.text

    # 模拟历史发布的超预算版本（绕过发布校验的直接数据修复）
    async with session_scope() as db:
        await db.execute(
            text("UPDATE problem_versions SET limits = CAST(:limits AS jsonb) WHERE id = :id"),
            {"limits": json.dumps(LIMITS_HUGE), "id": int(version_id)},
        )
        problem = await db.get(Problem, int(problem_id))
        assert problem is not None and problem.published_version_id == int(version_id)
        current = await db.get(ProblemVersion, int(version_id))
        assert current is not None and current.limits["wall_ms"] == 60000

    public = await admin.get("/api/v1/problems/budget-legacy")
    assert public.status_code == 200, public.text
    assert public.json()["limits"]["wall_ms"] == 60000

    # 新草稿克隆历史版本 → 发布时必须重新校验并拒绝
    draft = await write(admin, "POST", f"/api/v1/admin/problems/{problem_id}/versions", json={})
    assert draft.status_code == 201, draft.text
    draft_id = draft.json()["id"]
    rejected = await write(admin, "POST", f"/api/v1/admin/versions/{draft_id}/publish")
    assert rejected.status_code == 422
    assert rejected.json()["code"] == "BUDGET_EXCEEDED"

    patched = await write(
        admin,
        "PATCH",
        f"/api/v1/admin/versions/{draft_id}",
        json={"test_suite_id": int(suite_id), "limits": LIMITS_LOW, "statement_md": "恢复预算"},
    )
    assert patched.status_code == 200, patched.text
    published = await write(admin, "POST", f"/api/v1/admin/versions/{draft_id}/publish")
    assert published.status_code == 200, published.text

    async with session_scope() as db:
        versions = list(
            (
                await db.execute(
                    select(ProblemVersion).where(ProblemVersion.problem_id == int(problem_id))
                )
            )
            .scalars()
            .all()
        )
    assert {v.id: v.status for v in versions} == {
        int(version_id): "published",
        int(draft_id): "published",
    }
