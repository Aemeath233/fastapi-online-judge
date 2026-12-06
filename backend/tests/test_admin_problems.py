"""管理端题库接口：越权 404、建题/版本/发布/归档、数据包上传、审计与清洗。"""

from __future__ import annotations

import asyncio
import io
import json
import os
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import func, select

from app import storage
from app.core.db import session_scope
from app.models.problem import AuditLog, Problem
from app.models.problem import TestSuite as SuiteModel
from tests.conftest import ORIGIN, get_csrf, login, register, write
from tests.test_admin_accounts import make_admin
from tests.test_package_validation import BASE_MANIFEST, build_zip, package

ADMIN_PASSWORD = "admin-password-1"
STATEMENT = "## 题目描述\n\n给定两个整数 A 和 B，输出 A+B。"

ADMIN_ROUTES = [
    ("GET", "/api/v1/admin/problems", {}),
    ("POST", "/api/v1/admin/problems", {"json": {"title": "t", "slug": "route-t"}}),
    ("POST", "/api/v1/admin/problems/import", {}),
    ("POST", "/api/v1/admin/problems/publish-batch", {"json": {}}),
    ("POST", "/api/v1/admin/problems/update-batch", {"json": {}}),
    ("GET", "/api/v1/admin/problems/1", {}),
    ("PATCH", "/api/v1/admin/problems/1", {"json": {"title": "t"}}),
    ("POST", "/api/v1/admin/problems/1/publish", {"json": {}}),
    ("DELETE", "/api/v1/admin/problems/1", {}),
    ("POST", "/api/v1/admin/problems/1/versions", {"json": {}}),
    ("GET", "/api/v1/admin/problems/1/versions", {}),
    ("GET", "/api/v1/admin/versions/1", {}),
    ("PATCH", "/api/v1/admin/versions/1", {"json": {"statement_md": "x"}}),
    ("POST", "/api/v1/admin/versions/1/publish", {}),
    ("GET", "/api/v1/admin/test-suites/1", {}),
]

IMPORT_URL = "/api/v1/admin/problems/import"
BATCH_PUBLISH_URL = "/api/v1/admin/problems/publish-batch"
BATCH_UPDATE_URL = "/api/v1/admin/problems/update-batch"
IMPORT_EXAMPLE = (
    Path(__file__).resolve().parents[2] / "frontend/public/examples/problem-package-v2.zip"
)


def _import_file(payload: bytes) -> dict[str, tuple[str, bytes, str]]:
    return {"file": ("problem.zip", payload, "application/zip")}


async def test_problem_zip_import_publishes_public_problem_with_bound_suite(admin, client):
    files = _import_file(IMPORT_EXAMPLE.read_bytes())
    assert (
        await admin.post(IMPORT_URL, headers={"Origin": ORIGIN}, files=files)
    ).status_code == 403
    imported = await write(admin, "POST", IMPORT_URL, files=files)
    assert imported.status_code == 201, imported.text
    body = imported.json()
    detail = body["problem"]
    assert detail["status"] == "published" and detail["visibility"] == "public"
    assert detail["draft_version"] is None
    assert body["report"]["case_count"] == 3 and body["report"]["warnings"] == []
    version_id = detail["published_version"]["id"]
    response = await admin.get(f"/api/v1/admin/versions/{version_id}")
    version = response.json()
    assert "给定两个整数" in version["statement_md"]
    assert "::sample[1 基础示例]" in version["statement_md"]
    assert version["input_spec_md"] == version["output_spec_md"] == ""
    assert [sample["output"] for sample in version["samples"]] == ["5\n", "0\n"]
    assert [sample["ref"] for sample in version["samples"]] == ["1", "2"]
    assert version["checker"] == "tokens" and version["status"] == "published"
    suite_id = version["test_suite_id"]
    async with session_scope() as db:
        suite = await db.get(SuiteModel, int(suite_id))
        assert suite is not None
        content = storage.content_dir(suite.storage_key)
        assert not (content / "problem.json").exists()
        assert not (content / "README.md").exists()
        assert not (content / "AI_GUIDE.md").exists()
        assert (content / "tests/2.out").read_bytes() == b"0\n"
    public = await client.get(f"/api/v1/problems/{detail['slug']}")
    assert public.status_code == 200 and public.json()["version"]["id"] == version_id
    listing = await client.get("/api/v1/problems")
    assert [item["id"] for item in listing.json()["items"]] == [detail["id"]]
    duplicate = await write(admin, "POST", IMPORT_URL, files=files)
    assert duplicate.status_code == 201, duplicate.text
    duplicate_problem = duplicate.json()["problem"]
    assert duplicate_problem["slug"] == f"{detail['slug']}-2"
    assert duplicate_problem["id"] != detail["id"]
    assert (await admin.get(f"/api/v1/admin/problems/{detail['id']}")).json()["published_version"][
        "test_suite_id"
    ] == suite_id


async def test_problem_zip_publishes_explicit_private_problem_with_inline_samples(admin, client):
    archive = io.BytesIO()
    statement = (
        "给定两个整数 $a$、$b$。\n\n"
        "```input1 样例\n2 3\n```\n\n```output1\n5\n```\n\n"
        "## 提示\n\n输出它们的和。\n"
    )
    with ZipFile(IMPORT_EXAMPLE) as source, ZipFile(archive, "w") as target:
        config = json.loads(source.read("problem.json"))
        config["visibility"] = "private"
        config["checker"] = "float"
        target.writestr("problem.json", json.dumps(config))
        target.writestr("statement.md", statement)
        for name in source.namelist():
            if name.startswith("tests/"):
                target.writestr(name, source.read(name))

    response = await write(admin, "POST", IMPORT_URL, files=_import_file(archive.getvalue()))
    assert response.status_code == 201, response.text
    problem = response.json()["problem"]
    assert problem["visibility"] == "private" and problem["status"] == "published"
    assert (await client.get(f"/api/v1/problems/{problem['slug']}")).status_code == 404
    version_id = problem["published_version"]["id"]
    version = (await admin.get(f"/api/v1/admin/versions/{version_id}")).json()
    assert version["statement_md"].strip() == statement.strip()
    assert version["checker"] == "float"
    assert version["input_spec_md"] == version["output_spec_md"] == ""
    assert version["hint_md"] is None and version["samples"][0]["output"] == "5"


async def test_import_rolls_back_when_the_publish_budget_is_exceeded(admin, client):
    archive = io.BytesIO()
    with ZipFile(IMPORT_EXAMPLE) as source, ZipFile(archive, "w") as target:
        config = json.loads(source.read("problem.json"))
        config["limits"]["wall_ms"] = 7500
        target.writestr("problem.json", json.dumps(config))
        target.writestr("statement.md", source.read("statement.md"))
        for index in range(1, 31):
            target.writestr(f"tests/{index}.in", b"2 3\n")
            target.writestr(f"tests/{index}.out", b"5\n")

    response = await write(admin, "POST", IMPORT_URL, files=_import_file(archive.getvalue()))
    assert response.status_code == 422, response.text
    error = response.json()
    assert error["code"] == "BUDGET_EXCEEDED"
    assert error["details"]["case_count"] == 30
    assert error["details"]["worst_case_seconds"] == 250
    assert error["details"]["budget_seconds"] == 180
    assert "30 个测试点 × 7.5 秒" in error["message"]
    wall, cases = error["details"]["errors"]
    assert wall["path"] == "problem.json.limits.wall_ms" and "5166 ms" in wall["message"]
    assert cases["path"] == "tests/" and "20 个" in cases["message"]
    async with session_scope() as db:
        assert await db.scalar(select(func.count()).select_from(Problem)) == 0
        assert await db.scalar(select(func.count()).select_from(SuiteModel)) == 0
    assert (await client.get("/api/v1/problems")).json()["total"] == 0


@pytest.mark.parametrize(
    ("mutation", "expected_code"),
    [
        ("missing-answer", "CASE_ANSWER_MISSING"),
        ("script", "PATH_INVALID"),
        ("invalid-statement", "SCHEMA_VIOLATION"),
        ("duplicate-config-key", "SCHEMA_VIOLATION"),
    ],
)
async def test_invalid_problem_zip_creates_no_rows(admin, mutation, expected_code):
    archive = io.BytesIO()
    with ZipFile(IMPORT_EXAMPLE) as source, ZipFile(archive, "w") as target:
        for name in source.namelist():
            if mutation == "missing-answer" and name == "tests/2.out":
                continue
            contents = source.read(name)
            if mutation == "invalid-statement" and name == "statement.md":
                contents = b"\xff"
            if mutation == "duplicate-config-key" and name == "problem.json":
                contents = contents.replace(b"{", b'{"format_version":2,', 1)
            target.writestr(name, contents)
        if mutation == "script":
            target.writestr("solution.py", "print(0)")
    response = await write(admin, "POST", IMPORT_URL, files=_import_file(archive.getvalue()))
    assert response.status_code == 422
    assert response.json()["details"]["errors"][0]["code"] == expected_code
    async with session_scope() as db:
        assert await db.scalar(select(func.count()).select_from(Problem)) == 0
        assert await db.scalar(select(func.count()).select_from(SuiteModel)) == 0


async def test_parallel_import_assigns_distinct_numbers_and_reuses_content(admin):
    headers = await get_csrf(admin)
    archive = IMPORT_EXAMPLE.read_bytes()
    replies = await asyncio.gather(
        *[admin.post(IMPORT_URL, headers=headers, files=_import_file(archive)) for _ in range(2)]
    )
    assert sorted(reply.status_code for reply in replies) == [201, 201]
    problems = [reply.json()["problem"] for reply in replies]
    assert {problem["slug"] for problem in problems} == {
        "sum-two-integers-demo",
        "sum-two-integers-demo-2",
    }
    assert all(problem["status"] == "published" for problem in problems)
    assert len({problem["published_version"]["test_suite_id"] for problem in problems}) == 2
    async with session_scope() as db:
        assert await db.scalar(select(func.count()).select_from(Problem)) == 2
        suites = (await db.scalars(select(SuiteModel))).all()
        assert len(suites) == 2
        assert len({suite.storage_key for suite in suites}) == 1


async def test_import_increments_numeric_slug_and_skips_taken_numbers(admin):
    original = await create_problem(admin, slug="ssoier-0099", title="已有题目")
    await create_problem(admin, slug="ssoier-0100")
    archive = io.BytesIO()
    with ZipFile(IMPORT_EXAMPLE) as source, ZipFile(archive, "w") as target:
        for name in source.namelist():
            contents = source.read(name)
            if name == "problem.json":
                config = json.loads(contents)
                config["slug"] = original["slug"]
                contents = json.dumps(config).encode()
            target.writestr(name, contents)

    result = await write(admin, "POST", IMPORT_URL, files=_import_file(archive.getvalue()))
    assert result.status_code == 201, result.text
    assigned = result.json()["problem"]
    assert assigned["slug"] == "ssoier-0101" and assigned["status"] == "published"
    existing = (await admin.get(f"/api/v1/admin/problems/{original['id']}")).json()
    assert existing["slug"] == original["slug"] and existing["title"] == "已有题目"


@pytest_asyncio.fixture
async def admin(app):
    await make_admin()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        r = await login(c, "root", ADMIN_PASSWORD)
        assert r.status_code == 200, r.text
        yield c


async def create_problem(
    admin: httpx.AsyncClient,
    *,
    slug: str,
    title: str = "A+B 问题",
    difficulty: str = "easy",
    visibility: str = "public",
    tags: list[str] | None = None,
) -> dict:
    payload = {
        "title": title,
        "slug": slug,
        "difficulty": difficulty,
        "visibility": visibility,
        "tags": tags or [],
    }
    r = await write(admin, "POST", "/api/v1/admin/problems", json=payload)
    assert r.status_code == 201, r.text
    return r.json()


async def upload_suite(admin: httpx.AsyncClient, problem_id: str) -> dict:
    r = await write(
        admin,
        "POST",
        f"/api/v1/admin/problems/{problem_id}/test-suites",
        files={"file": ("pkg.zip", package(), "application/zip")},
    )
    assert r.status_code == 201, r.text
    return r.json()


async def prepare_draft(admin: httpx.AsyncClient, *, slug: str, **kwargs) -> tuple[str, str, str]:
    detail = await create_problem(admin, slug=slug, **kwargs)
    problem_id = detail["id"]
    version_id = detail["versions"][0]["id"]
    uploaded = await upload_suite(admin, problem_id)
    r = await write(
        admin,
        "PATCH",
        f"/api/v1/admin/versions/{version_id}",
        json={
            "statement_md": STATEMENT,
            "test_suite_id": int(uploaded["test_suite_id"]),
        },
    )
    assert r.status_code == 200, r.text
    return problem_id, version_id, uploaded["test_suite_id"]


async def publish_flow(admin: httpx.AsyncClient, *, slug: str, **kwargs) -> tuple[str, str, str]:
    """建题 -> 上传数据包 -> 编辑草稿 -> 发布，返回 (problem_id, version_id, suite_id)。"""
    problem_id, version_id, suite_id = await prepare_draft(admin, slug=slug, **kwargs)
    r = await write(admin, "POST", f"/api/v1/admin/versions/{version_id}/publish")
    assert r.status_code == 200, r.text
    return problem_id, version_id, suite_id


async def audit_actions() -> list[str]:
    async with session_scope() as db:
        rows = (await db.execute(select(AuditLog.action))).scalars().all()
    return list(rows)


async def test_batch_update_visibility_and_archive_preserve_snapshots(admin, client):
    published_id, version_id, _ = await publish_flow(admin, slug="batch-published")
    draft_id, draft_version_id, _ = await prepare_draft(
        admin, slug="batch-draft", visibility="private"
    )
    missing_id = "9223372036854775807"

    response = await write(
        admin,
        "POST",
        BATCH_UPDATE_URL,
        json={"problem_ids": [published_id, missing_id, draft_id], "action": "private"},
    )
    assert response.status_code == 200, response.text
    assert [item["problem_id"] for item in response.json()["items"]] == [
        published_id,
        missing_id,
        draft_id,
    ]
    assert response.json()["items"][1]["error"]["code"] == "NOT_FOUND"
    assert (await client.get("/api/v1/problems/batch-published")).status_code == 404

    response = await write(
        admin,
        "POST",
        BATCH_UPDATE_URL,
        json={"problem_ids": [published_id, draft_id], "action": "public"},
    )
    assert response.status_code == 200 and all(
        item["error"] is None for item in response.json()["items"]
    )
    public = await client.get("/api/v1/problems/batch-published")
    assert public.status_code == 200 and public.json()["version"]["id"] == version_id
    draft = (await admin.get(f"/api/v1/admin/problems/{draft_id}")).json()
    assert draft["visibility"] == "public" and draft["status"] == "draft"
    assert draft["draft_version"]["id"] == draft_version_id
    assert (await client.get("/api/v1/problems/batch-draft")).status_code == 404

    for _ in range(2):
        archived = await write(
            admin,
            "POST",
            BATCH_UPDATE_URL,
            json={"problem_ids": [published_id], "action": "archive"},
        )
        assert archived.status_code == 200 and archived.json()["items"][0]["error"] is None
    assert (await audit_actions()).count("problem.archive") == 1
    assert (await client.get("/api/v1/problems/batch-published")).status_code == 404
    assert (await admin.get(f"/api/v1/admin/versions/{version_id}")).status_code == 200
    active = (await admin.get("/api/v1/admin/problems?include_archived=false")).json()
    assert [row["id"] for row in active["items"]] == [draft_id]
    archives = (
        await admin.get("/api/v1/admin/problems?include_archived=false&status=archived")
    ).json()
    assert [row["id"] for row in archives["items"]] == [published_id]
    rejected = await write(
        admin,
        "POST",
        BATCH_UPDATE_URL,
        json={"problem_ids": [published_id], "action": "public"},
    )
    assert rejected.json()["items"][0]["error"]["code"] == "PROBLEM_ARCHIVED"


async def test_batch_update_validates_every_id_before_writing(admin):
    detail = await create_problem(admin, slug="batch-invalid", visibility="public")
    problem_id = detail["id"]
    for wrong in (int(problem_id), "9223372036854775808", True):
        result = await write(
            admin,
            "POST",
            BATCH_UPDATE_URL,
            json={"problem_ids": [problem_id, wrong], "action": "archive"},
        )
        assert result.status_code == 422, result.text
    assert (await admin.get(f"/api/v1/admin/problems/{problem_id}")).json()["status"] == "draft"


async def test_publish_problem_edit_is_atomic_and_preserves_previous_snapshot(admin, client):
    problem_id, base_id, suite_id = await publish_flow(admin, slug="direct-edit")
    url = f"/api/v1/admin/problems/{problem_id}/publish"
    statement = "修改后的题面\n\n~~~input1\n\n~~~\n\n~~~output1\n10\n~~~"
    body = {
        "base_version_id": base_id,
        "base_version_status": "published",
        "problem": {"title": "修改后的标题", "tags": ["数学"]},
        "version": {"statement_md": statement, "test_suite_id": None},
    }
    rejected = await write(admin, "POST", url, json=body)
    assert rejected.status_code == 422, rejected.text
    public = (await client.get("/api/v1/problems/direct-edit")).json()
    assert public["title"] == "A+B 问题"
    assert public["version"]["id"] == base_id
    detail = (await admin.get(f"/api/v1/admin/problems/{problem_id}")).json()
    assert detail["versions_count"] == 1 and detail["draft_version"] is None

    body["version"]["test_suite_id"] = suite_id
    result = await write(admin, "POST", url, json=body)
    assert result.status_code == 200, result.text
    saved = result.json()
    assert saved["problem"]["title"] == "修改后的标题"
    assert saved["problem"]["tags"][0]["name"] == "数学"
    assert saved["version"]["statement_md"] == statement
    assert saved["version"]["samples"] == [
        {"ordinal": 1, "input": "", "output": "10", "title": None, "ref": None, "explanation": None}
    ]
    assert saved["version"]["test_suite_id"] == suite_id
    assert saved["version"]["id"] != base_id
    old = (await admin.get(f"/api/v1/admin/versions/{base_id}")).json()
    assert old["statement_md"] == STATEMENT
    assert old["test_suite_id"] == suite_id
    public = (await client.get("/api/v1/problems/direct-edit")).json()
    assert public["title"] == saved["problem"]["title"]
    assert public["version"]["id"] == saved["version"]["id"]

    stale = await write(admin, "POST", url, json=body)
    assert stale.status_code == 409 and stale.json()["code"] == "PROBLEM_EDIT_CONFLICT"


async def test_publish_problem_edit_reuses_draft_and_rejects_replay(admin):
    problem_id, draft_id, suite_id = await prepare_draft(admin, slug="first-direct-edit")
    url = f"/api/v1/admin/problems/{problem_id}/publish"
    body = {
        "base_version_id": draft_id,
        "base_version_status": "draft",
        "problem": {"visibility": "private"},
        "version": {"statement_md": "第一份正式题面", "test_suite_id": suite_id},
    }
    result = await write(admin, "POST", url, json=body)
    assert result.status_code == 200, result.text
    assert result.json()["version"]["id"] == draft_id
    assert result.json()["problem"]["visibility"] == "private"
    assert result.json()["problem"]["versions_count"] == 1
    stale = await write(admin, "POST", url, json=body)
    assert stale.status_code == 409 and stale.json()["code"] == "PROBLEM_EDIT_CONFLICT"


async def test_bulk_publish_handles_invalid_rows_and_applies_visibility_atomically(admin, client):
    first, first_version, _ = await prepare_draft(admin, slug="batch-first", visibility="private")
    last, last_version, _ = await prepare_draft(admin, slug="batch-last", visibility="private")
    invalid = await create_problem(admin, slug="batch-invalid", visibility="private")
    wrong = await create_problem(admin, slug="batch-wrong", visibility="private")
    targets = [
        {"problem_id": first, "version_id": first_version},
        {"problem_id": invalid["id"], "version_id": invalid["draft_version"]["id"]},
        {"problem_id": wrong["id"], "version_id": last_version},
        {"problem_id": last, "version_id": last_version},
    ]
    body = {"items": targets, "visibility": "public"}
    denied = await admin.post(BATCH_PUBLISH_URL, json=body, headers={"Origin": ORIGIN})
    assert denied.status_code == 403

    response = await write(admin, "POST", BATCH_PUBLISH_URL, json=body)
    assert response.status_code == 200, response.text
    results = response.json()["items"]
    assert [
        {k: item[k] for k in target} for item, target in zip(results, targets, strict=True)
    ] == (targets)
    assert [item["error"]["code"] if item["error"] else None for item in results] == [
        None,
        "VALIDATION_ERROR",
        "NOT_FOUND",
        None,
    ]
    assert results[1]["error"]["details"]["errors"]
    assert (await client.get("/api/v1/problems/batch-first")).status_code == 200
    assert (await client.get("/api/v1/problems/batch-last")).status_code == 200
    for problem in [invalid, wrong]:
        detail = (await admin.get(f"/api/v1/admin/problems/{problem['id']}")).json()
        assert detail["status"] == "draft" and detail["visibility"] == "private"
    assert (await audit_actions()).count("version.publish") == 2

    replay = await write(
        admin, "POST", BATCH_PUBLISH_URL, json={"items": targets[:1], "visibility": "private"}
    )
    assert replay.json()["items"][0]["error"]["code"] == "PROBLEM_NOT_DRAFT"
    assert (await client.get("/api/v1/problems/batch-first")).status_code == 200
    assert (await audit_actions()).count("version.publish") == 2


async def test_bulk_publish_validates_all_ids_before_writes_and_preserves_visibility(admin, client):
    problem_id, version_id, _ = await prepare_draft(
        admin, slug="batch-private", visibility="private"
    )
    target = {"problem_id": problem_id, "version_id": version_id}
    for items in [
        [target, target],
        [target, {"problem_id": "9223372036854775808", "version_id": "1"}],
        [target, {"problem_id": "01", "version_id": "1"}],
        [target, {"problem_id": True, "version_id": "1"}],
        [],
        [target] * 101,
    ]:
        rejected = await write(
            admin, "POST", BATCH_PUBLISH_URL, json={"items": items, "visibility": "public"}
        )
        assert rejected.status_code == 422
    assert "version.publish" not in await audit_actions()

    headers = await get_csrf(admin)
    body = {"items": [target], "visibility": "keep"}
    responses = await asyncio.gather(
        *(admin.post(BATCH_PUBLISH_URL, json=body, headers=headers) for _ in range(2))
    )
    assert all(response.status_code == 200 for response in responses)
    errors = [response.json()["items"][0]["error"] for response in responses]
    assert errors.count(None) == 1
    assert next(error for error in errors if error)["code"] == "PROBLEM_NOT_DRAFT"
    assert (await audit_actions()).count("version.publish") == 1
    detail = (await admin.get(f"/api/v1/admin/problems/{problem_id}")).json()
    assert detail["status"] == "published" and detail["visibility"] == "private"
    assert (await client.get("/api/v1/problems/batch-private")).status_code == 404


# ---------- 越权与 CSRF ----------


@pytest.mark.parametrize("method,url,kwargs", ADMIN_ROUTES)
async def test_admin_problem_routes_hidden_from_non_admins(
    client: httpx.AsyncClient, method: str, url: str, kwargs: dict
):
    # 匿名
    r = await write(client, method, url, **kwargs)
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND", r.text
    # 普通用户（统一 404，不是 403）
    await register(client, "normal-user")
    r = await write(client, method, url, **kwargs)
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND", r.text


async def test_upload_route_hidden_from_non_admins(client: httpx.AsyncClient):
    files = {"file": ("pkg.zip", package(), "application/zip")}
    r = await write(client, "POST", "/api/v1/admin/problems/1/test-suites", files=files)
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND", r.text
    await register(client, "uploader")
    r = await write(client, "POST", "/api/v1/admin/problems/1/test-suites", files=files)
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND", r.text


async def test_admin_write_requires_origin_and_csrf(admin: httpx.AsyncClient):
    body = {"title": "t", "slug": "csrf-case"}
    # 缺 Origin -> 403 ORIGIN_NOT_ALLOWED
    r = await admin.post("/api/v1/admin/problems", json=body)
    assert r.status_code == 403 and r.json()["code"] == "ORIGIN_NOT_ALLOWED"
    # 有 Origin 缺 CSRF 头 -> 403 CSRF_TOKEN_MISSING
    r = await admin.post("/api/v1/admin/problems", json=body, headers={"Origin": ORIGIN})
    assert r.status_code == 403 and r.json()["code"] == "CSRF_TOKEN_MISSING"
    # 错误 CSRF 令牌 -> 403 CSRF_TOKEN_INVALID
    r = await admin.post(
        "/api/v1/admin/problems",
        json=body,
        headers={"Origin": ORIGIN, "X-CSRF-Token": "wrong-token"},
    )
    assert r.status_code == 403 and r.json()["code"] == "CSRF_TOKEN_INVALID"
    # 确认未产生任何写入
    async with session_scope() as db:
        count = (await db.execute(select(func.count()).select_from(Problem))).scalar_one()
        assert count == 0


# ---------- 建题 ----------


async def test_create_problem_shape_tags_and_audit(admin: httpx.AsyncClient):
    detail = await create_problem(admin, slug="hello-world", tags=["入门", " 入门 ", "模拟"])
    assert isinstance(detail["id"], str)
    assert detail["status"] == "draft"
    assert detail["visibility"] == "public"
    assert detail["versions_count"] == 1
    assert len(detail["versions"]) == 1
    v = detail["versions"][0]
    assert v["version_no"] == 1 and v["status"] == "draft" and v["is_current"] is False
    assert detail["published_version"] is None
    assert detail["draft_version"]["id"] == v["id"]
    assert detail["created_at"].endswith("Z")
    # casefold 去重后两个标签
    assert [t["name"] for t in detail["tags"]] == ["入门", "模拟"]
    # 标签全局复用
    other = await create_problem(admin, slug="second-problem", tags=["入门"])
    assert other["tags"][0]["id"] == detail["tags"][0]["id"]
    # 审计
    assert "problem.create" in await audit_actions()


async def test_slug_conflict_422(admin: httpx.AsyncClient):
    await create_problem(admin, slug="dup-slug")
    r = await write(
        admin,
        "POST",
        "/api/v1/admin/problems",
        json={"title": "again", "slug": "dup-slug"},
    )
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"
    fields = r.json()["details"]["fields"]
    assert fields[0]["field"] == "slug"
    # 非法 slug 格式 -> 422（DTO 层）
    r = await write(
        admin,
        "POST",
        "/api/v1/admin/problems",
        json={"title": "bad", "slug": "Bad_Slug"},
    )
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"


async def test_draft_version_conflict(admin: httpx.AsyncClient):
    detail = await create_problem(admin, slug="draft-conflict")
    r = await write(
        admin,
        "POST",
        f"/api/v1/admin/problems/{detail['id']}/versions",
        json={"change_note": "再建一个"},
    )
    assert r.status_code == 409 and r.json()["code"] == "DRAFT_ALREADY_EXISTS"


# ---------- 发布校验 ----------


async def test_publish_validation_errors(admin: httpx.AsyncClient):
    detail = await create_problem(admin, slug="check-me")
    version_id = detail["versions"][0]["id"]
    r = await write(admin, "POST", f"/api/v1/admin/versions/{version_id}/publish")
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"
    errors = r.json()["details"]["errors"]
    assert {e["code"] for e in errors} == {"STATEMENT_EMPTY", "TEST_SUITE_REQUIRED"}
    assert {e["path"] for e in errors} == {"statement_md", "test_suite_id"}

    r = await write(
        admin,
        "PATCH",
        f"/api/v1/admin/versions/{version_id}",
        json={
            "statement_md": STATEMENT,
            "allowed_languages": ["rust"],
            "limits": {"cpu_ms": 10},
        },
    )
    assert r.status_code == 200, r.text
    r = await write(admin, "POST", f"/api/v1/admin/versions/{version_id}/publish")
    assert r.status_code == 422
    errors = r.json()["details"]["errors"]
    assert {e["code"] for e in errors} == {
        "TEST_SUITE_REQUIRED",
        "LIMIT_OUT_OF_RANGE",
    }
    limit_err = next(e for e in errors if e["code"] == "LIMIT_OUT_OF_RANGE")
    assert limit_err["path"] == "limits.cpu_ms"
    # 状态未被破坏
    r = await admin.get(f"/api/v1/admin/versions/{version_id}")
    assert r.json()["status"] == "draft"


# ---------- 真实闭环 ----------


async def test_full_flow_publish_clone_immutability_archive(
    admin: httpx.AsyncClient, client: httpx.AsyncClient
):
    problem_id, version_id, _ = await publish_flow(admin, slug="a-plus-b", tags=["入门"])

    # 管理详情：已发布、当前版本
    r = await admin.get(f"/api/v1/admin/problems/{problem_id}")
    d = r.json()
    assert d["status"] == "published"
    assert d["published_version"]["id"] == version_id
    assert d["published_version"]["is_current"] is True
    assert d["versions_count"] == 1 and len(d["versions"]) == 1

    # 公开可见
    r = await client.get("/api/v1/problems/a-plus-b")
    assert r.status_code == 200, r.text
    assert r.json()["version"]["id"] == version_id

    # 发布后不可变
    r = await write(
        admin, "PATCH", f"/api/v1/admin/versions/{version_id}", json={"statement_md": "改"}
    )
    assert r.status_code == 409 and r.json()["code"] == "VERSION_NOT_DRAFT"
    r = await write(admin, "POST", f"/api/v1/admin/versions/{version_id}/publish")
    assert r.status_code == 409 and r.json()["code"] == "VERSION_NOT_DRAFT"

    # 新草稿克隆已发布版本（题面与测试集绑定一并克隆）
    r = await write(
        admin,
        "POST",
        f"/api/v1/admin/problems/{problem_id}/versions",
        json={"change_note": "修订"},
    )
    assert r.status_code == 201, r.text
    v2 = r.json()
    assert v2["version_no"] == 2 and v2["status"] == "draft"
    assert v2["statement_md"] == STATEMENT
    assert v2["test_suite_id"] is not None
    r = await write(admin, "POST", f"/api/v1/admin/problems/{problem_id}/versions", json={})
    assert r.status_code == 409 and r.json()["code"] == "DRAFT_ALREADY_EXISTS"

    # 发布 v2 -> 成为当前版本
    r = await write(admin, "POST", f"/api/v1/admin/versions/{v2['id']}/publish")
    assert r.status_code == 200 and r.json()["is_current"] is True
    r = await client.get("/api/v1/problems/a-plus-b")
    assert r.json()["version"]["version_no"] == 2

    # 版本列表
    r = await admin.get(f"/api/v1/admin/problems/{problem_id}/versions")
    items = r.json()["items"]
    assert [i["version_no"] for i in items] == [1, 2]
    assert items[0]["is_current"] is False and items[1]["is_current"] is True

    # 归档（幂等），公开入口消失
    r = await write(admin, "DELETE", f"/api/v1/admin/problems/{problem_id}")
    assert r.status_code == 204
    r = await write(admin, "DELETE", f"/api/v1/admin/problems/{problem_id}")
    assert r.status_code == 204
    r = await admin.get(f"/api/v1/admin/problems/{problem_id}")
    assert r.json()["status"] == "archived"
    r = await client.get("/api/v1/problems/a-plus-b")
    assert r.status_code == 404 and r.json()["code"] == "PROBLEM_NOT_PUBLISHED"
    r = await client.get("/api/v1/problems")
    assert all(item["slug"] != "a-plus-b" for item in r.json()["items"])

    actions = await audit_actions()
    for action in (
        "problem.create",
        "test_suite.upload",
        "version.update",
        "version.publish",
        "version.create",
        "problem.archive",
    ):
        assert action in actions, action


# ---------- 数据包上传 ----------


async def test_upload_valid_suite_and_report(admin: httpx.AsyncClient):
    detail = await create_problem(admin, slug="upload-case")
    uploaded = await upload_suite(admin, detail["id"])
    report = uploaded["report"]
    assert report["ok"] is True
    assert report["case_count"] == 2 and report["file_count"] == 4
    assert report["total_bytes"] > 0
    assert report["content_hash"].startswith("sha256:")
    assert report["errors"] == [] and report["warnings"] == []
    assert report["manifest"] == {"format_version": 1}

    r = await admin.get(f"/api/v1/admin/test-suites/{uploaded['test_suite_id']}")
    assert r.status_code == 200
    fetched = r.json()
    assert fetched["case_count"] == 2
    assert fetched["content_hash"] == report["content_hash"]
    assert "test_suite.upload" in await audit_actions()


async def test_upload_invalid_package_leaves_no_residue(admin: httpx.AsyncClient):
    detail = await create_problem(admin, slug="bad-upload")
    url = f"/api/v1/admin/problems/{detail['id']}/test-suites"

    # manifest 缺失
    bad = build_zip({"tests/001.in": b"1 2\n"})
    r = await write(admin, "POST", url, files={"file": ("bad.zip", bad, "application/zip")})
    assert r.status_code == 422 and r.json()["code"] == "TEST_SUITE_INVALID"
    assert r.json()["details"]["errors"][0]["code"] == "MANIFEST_NOT_FOUND"

    # 非 ZIP
    r = await write(admin, "POST", url, files={"file": ("x.zip", b"not-a-zip", "application/zip")})
    assert r.status_code == 422 and r.json()["code"] == "TEST_SUITE_INVALID"
    assert r.json()["details"]["errors"][0]["code"] == "SCHEMA_VIOLATION"

    # 临时文件无残留、无测试集行
    leftovers = [
        p.name for p in storage.tmp_dir().iterdir() if p.name.startswith(("upload_", "extract_"))
    ]
    assert leftovers == []
    async with session_scope() as db:
        count = (await db.execute(select(func.count()).select_from(SuiteModel))).scalar_one()
    assert count == 0

    # 题目不存在 -> 404
    r = await write(
        admin,
        "POST",
        "/api/v1/admin/problems/999999/test-suites",
        files={"file": ("p.zip", package(), "application/zip")},
    )
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"


async def test_orphan_content_after_commit_failure_reclaimed_by_gc(
    admin: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    from sqlalchemy.ext.asyncio import AsyncSession

    detail = await create_problem(admin, slug="orphan-case")
    url = f"/api/v1/admin/problems/{detail['id']}/test-suites"
    headers = await get_csrf(admin)
    content_root = storage.root_dir() / "content"
    before = set(content_root.iterdir()) if content_root.is_dir() else set()
    # manifest 名唯一 -> 内容指纹唯一，避免复用其它用例已落位的内容目录
    payload = package(manifest={**BASE_MANIFEST, "name": f"orphan-{uuid4().hex}"})

    async def boom(self):
        raise RuntimeError("commit boom")

    monkeypatch.setattr(AsyncSession, "commit", boom)
    try:
        r = await admin.post(
            url,
            headers=headers,
            files={"file": ("pkg.zip", payload, "application/zip")},
        )
    except RuntimeError:
        pass  # 异常穿透 ASGI（raise_app_exceptions）
    else:
        assert r.status_code == 500
    finally:
        monkeypatch.undo()

    # DB 事务未提交：无测试集行；内容目录已落位（孤儿）
    async with session_scope() as db:
        count = (await db.execute(select(func.count()).select_from(SuiteModel))).scalar_one()
    assert count == 0
    after = set(content_root.iterdir()) if content_root.is_dir() else set()
    new_dirs = after - before
    assert len(new_dirs) == 1
    # 临时上传文件已清理
    leftovers = [
        p.name for p in storage.tmp_dir().iterdir() if p.name.startswith(("upload_", "extract_"))
    ]
    assert leftovers == []

    # 宽限期 GC 回收孤儿内容目录
    target = new_dirs.pop()
    old = os.stat(target).st_mtime - 72 * 3600
    os.utime(target, (old, old))
    async with session_scope() as db:
        counts = await storage.gc_test_data(db, grace_hours=24)
    assert counts["content_removed"] >= 1
    assert not target.exists()


# ---------- 列表与过滤 ----------


async def test_admin_list_filters_pagination_and_validation(admin: httpx.AsyncClient):
    await publish_flow(admin, slug="alpha", title="Alpha 题")
    await create_problem(admin, slug="beta", title="Beta 题", visibility="private")

    r = await admin.get("/api/v1/admin/problems")
    assert r.status_code == 200
    data = r.json()
    assert data["page"] == 1 and data["page_size"] == 20 and data["total"] == 2
    # 列表项不含完整版本列表
    assert all(item["versions"] == [] for item in data["items"])
    assert all(item["versions_count"] >= 1 for item in data["items"])

    r = await admin.get("/api/v1/admin/problems", params={"q": "alpha"})
    assert [i["slug"] for i in r.json()["items"]] == ["alpha"]
    r = await admin.get("/api/v1/admin/problems", params={"status": "published"})
    assert [i["slug"] for i in r.json()["items"]] == ["alpha"]
    r = await admin.get("/api/v1/admin/problems", params={"status": "draft"})
    assert [i["slug"] for i in r.json()["items"]] == ["beta"]
    r = await admin.get("/api/v1/admin/problems", params={"visibility": "private"})
    assert [i["slug"] for i in r.json()["items"]] == ["beta"]
    r = await admin.get("/api/v1/admin/problems", params={"q": "不存在"})
    assert r.json()["total"] == 0 and r.json()["items"] == []
    # 分页
    r = await admin.get("/api/v1/admin/problems", params={"page_size": 1, "page": 2})
    assert len(r.json()["items"]) == 1 and r.json()["total"] == 2
    # 参数校验
    r = await admin.get("/api/v1/admin/problems", params={"page_size": 101})
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"
    r = await admin.get("/api/v1/admin/problems", params={"page": 0})
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"


async def test_bad_ids_return_404(admin: httpx.AsyncClient):
    for bad in ("abc", "0", "-3"):
        r = await admin.get(f"/api/v1/admin/problems/{bad}")
        assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND", bad
    r = await write(admin, "POST", "/api/v1/admin/versions/abc/publish")
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"
    r = await admin.get("/api/v1/admin/test-suites/999999")
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"


# ---------- Markdown 源文保真（R4） ----------

CODE_BLOCK = """## 题解示例

```cpp
#include <iostream>
#include <bits/stdc++.h>
int main() { std::vector<int> v; if (1 < 2 && 3 > 2) return 0; }
```

行内代码：`vector<int>`、`a < b`、`x && y`。
"""


async def test_markdown_source_fidelity(admin: httpx.AsyncClient):
    """服务端保存原始 Markdown：代码块/尖括号/运算符/实体不被改写，反复读写稳定。"""
    detail = await create_problem(admin, slug="fidelity-problem")
    version_id = detail["versions"][0]["id"]
    payload = CODE_BLOCK + "\n**加粗保留**，[正常链接](https://example.com)"
    for _ in range(2):
        r = await write(
            admin,
            "PATCH",
            f"/api/v1/admin/versions/{version_id}",
            json={"statement_md": payload},
        )
        assert r.status_code == 200, r.text
        stored = r.json()["statement_md"]
        assert stored == payload
        assert "#include <iostream>" in stored
        assert "#include <bits/stdc++.h>" in stored
        assert "1 < 2 && 3 > 2" in stored
        assert "`vector<int>`" in stored
        assert "&lt;" not in stored and "&amp;" not in stored

    # 经发布与公开读取后仍为同一源文
    uploaded = await upload_suite(admin, detail["id"])
    r = await write(
        admin,
        "PATCH",
        f"/api/v1/admin/versions/{version_id}",
        json={"test_suite_id": int(uploaded["test_suite_id"])},
    )
    assert r.status_code == 200
    r = await write(admin, "POST", f"/api/v1/admin/versions/{version_id}/publish")
    assert r.status_code == 200, r.text
    assert r.json()["statement_md"] == payload


async def test_markdown_raw_html_stored_but_frontend_sanitizes(admin: httpx.AsyncClient):
    """原始 HTML/危险链接按源码保存（前端渲染入口负责清洗），不再服务端改写。"""
    detail = await create_problem(admin, slug="raw-md-problem")
    version_id = detail["versions"][0]["id"]
    payload = (
        "<script>alert(1)</script>\n\n"
        "[点我](javascript:alert(2))\n\n"
        "<img src=x onerror=alert(3)>\n\n"
        "**保留加粗**"
    )
    r = await write(
        admin,
        "PATCH",
        f"/api/v1/admin/versions/{version_id}",
        json={"statement_md": payload},
    )
    assert r.status_code == 200, r.text
    assert r.json()["statement_md"] == payload
