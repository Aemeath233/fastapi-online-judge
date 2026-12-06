"""公开题库接口：契约形状、过滤分页与统一 404 语义（§4）。"""

from __future__ import annotations

import httpx
import pytest_asyncio

from tests.conftest import write
from tests.test_admin_problems import create_problem, publish_flow, upload_suite

LIST_ITEM_KEYS = {
    "id",
    "slug",
    "title",
    "difficulty",
    "tags",
    "accepted_count",
    "submission_count",
    "my_practice_status",
}
DETAIL_KEYS = {
    "id",
    "slug",
    "title",
    "difficulty",
    "tags",
    "statement_md",
    "input_spec_md",
    "output_spec_md",
    "hint_md",
    "samples",
    "limits",
    "checker",
    "allowed_languages",
    "version",
    "visibility",
    "status",
    "context",
}


@pytest_asyncio.fixture
async def admin(app):
    from tests.conftest import login
    from tests.test_admin_accounts import make_admin

    await make_admin()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        r = await login(c, "root", "admin-password-1")
        assert r.status_code == 200, r.text
        yield c


async def test_public_list_shape_filters_and_validation(
    admin: httpx.AsyncClient, client: httpx.AsyncClient
):
    # 空态
    r = await client.get("/api/v1/problems")
    assert r.status_code == 200
    assert r.json() == {"items": [], "page": 1, "page_size": 20, "total": 0}

    await publish_flow(admin, slug="a-easy", difficulty="easy", tags=["入门"])
    await publish_flow(admin, slug="b-hard", title="最短路", difficulty="hard", tags=["图论"])
    private = await create_problem(admin, slug="c-draft", visibility="private")

    r = await client.get("/api/v1/problems")
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 2 and data["page"] == 1 and data["page_size"] == 20
    assert [i["slug"] for i in data["items"]] == ["a-easy", "b-hard"]
    for item in data["items"]:
        assert set(item) == LIST_ITEM_KEYS
        assert isinstance(item["id"], str)
        # 本用例没有提交：公开计数为 0，匿名状态为 null
        assert item["accepted_count"] == 0 and item["submission_count"] == 0
        assert item["my_practice_status"] is None
    assert r.headers["cache-control"] == "private, no-store"

    problem_id = data["items"][0]["id"]
    selected = await client.get(
        "/api/v1/problems", params=[("ids", problem_id), ("ids", private["id"])]
    )
    assert selected.status_code == 200
    assert [item["id"] for item in selected.json()["items"]] == [problem_id]
    assert (
        await client.get("/api/v1/problems", params={"ids": "9223372036854775808"})
    ).status_code == 422

    # 难度过滤（单值与多值）
    r = await client.get("/api/v1/problems", params={"difficulty": "hard"})
    assert [i["slug"] for i in r.json()["items"]] == ["b-hard"]
    r = await client.get(
        "/api/v1/problems", params=[("difficulty", "easy"), ("difficulty", "hard")]
    )
    assert r.json()["total"] == 2

    # 标签过滤
    r = await client.get("/api/v1/tags")
    tag_map = {t["name"]: t["id"] for t in r.json()["items"]}
    r = await client.get("/api/v1/problems", params={"tag": tag_map["图论"]})
    assert [i["slug"] for i in r.json()["items"]] == ["b-hard"]
    r = await client.get("/api/v1/problems", params={"tag": 999999})
    assert r.json()["total"] == 0

    # 关键字
    r = await client.get("/api/v1/problems", params={"q": "最短"})
    assert [i["slug"] for i in r.json()["items"]] == ["b-hard"]

    # 分页与参数校验
    r = await client.get("/api/v1/problems", params={"page_size": 1})
    assert len(r.json()["items"]) == 1 and r.json()["total"] == 2
    r = await client.get("/api/v1/problems", params={"page_size": 101})
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"
    r = await client.get("/api/v1/problems", params={"page": 0})
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"


async def test_public_detail_shape(admin: httpx.AsyncClient, client: httpx.AsyncClient):
    detail = await create_problem(admin, slug="aplusb", tags=["入门"])
    version_id = detail["versions"][0]["id"]
    uploaded = await upload_suite(admin, detail["id"])
    r = await write(
        admin,
        "PATCH",
        f"/api/v1/admin/versions/{version_id}",
        json={
            "statement_md": "## 描述\n\n求 A+B。",
            "input_spec_md": "一行两个整数。",
            "output_spec_md": "一行一个整数。",
            "hint_md": "注意边界。",
            "samples": [
                {"input": "1 2\n", "output": "3\n", "explanation": "1+2=3"},
                {"input": "0 0\n", "output": "0\n"},
            ],
            "test_suite_id": int(uploaded["test_suite_id"]),
        },
    )
    assert r.status_code == 200, r.text
    r = await write(admin, "POST", f"/api/v1/admin/versions/{version_id}/publish")
    assert r.status_code == 200, r.text

    r = await client.get("/api/v1/problems/aplusb")
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == DETAIL_KEYS
    assert body["slug"] == "aplusb" and body["status"] == "published"
    assert body["visibility"] == "public"
    assert body["statement_md"].startswith("##")
    assert body["hint_md"] == "注意边界。"
    assert [s["ordinal"] for s in body["samples"]] == [1, 2]
    assert body["samples"][0]["explanation"] == "1+2=3"
    assert body["samples"][1]["explanation"] is None
    assert body["limits"] == {
        "cpu_ms": 1000,
        "wall_ms": 3000,
        "memory_bytes": 268435456,
        "output_bytes": 4194304,
    }
    assert body["checker"] == "tokens"
    catalog = (await client.get("/api/v1/languages")).json()["items"]
    assert body["allowed_languages"] == [row["language_key"] for row in catalog if row["enabled"]]
    assert body["version"]["id"] == version_id
    assert body["version"]["version_no"] == 1
    assert body["version"]["published_at"].endswith("Z")
    assert body["context"] == {"contest_id": None, "label": None}
    assert [t["name"] for t in body["tags"]] == ["入门"]
    assert isinstance(body["id"], str)


async def test_hidden_problems_share_404_code(admin: httpx.AsyncClient, client: httpx.AsyncClient):
    # 不存在
    r = await client.get("/api/v1/problems/no-such-problem")
    # 草稿（未发布）
    await create_problem(admin, slug="draft-one", visibility="public")
    r2 = await client.get("/api/v1/problems/draft-one")
    # 已发布但私有：公开接口不暴露，管理端可见
    secret_id, _, _ = await publish_flow(admin, slug="secret", visibility="private")
    r3 = await client.get("/api/v1/problems/secret")
    r_admin = await admin.get(f"/api/v1/admin/problems/{secret_id}")
    # 归档
    pid, _, _ = await publish_flow(admin, slug="gone")
    w = await write(admin, "DELETE", f"/api/v1/admin/problems/{pid}")
    assert w.status_code == 204
    r4 = await client.get("/api/v1/problems/gone")

    for resp in (r, r2, r3, r4):
        assert resp.status_code == 404, resp.text
        assert resp.json()["code"] == "PROBLEM_NOT_PUBLISHED"
        assert resp.json()["message"] == "题目不存在或未发布"
    assert r_admin.status_code == 200
    assert r_admin.json()["visibility"] == "private"

    # 归档/私有/草稿都不出现在公开列表
    listed = await client.get("/api/v1/problems")
    assert listed.json()["total"] == 0


async def test_tags_endpoint(admin: httpx.AsyncClient, client: httpx.AsyncClient):
    r = await client.get("/api/v1/tags")
    assert r.status_code == 200 and r.json() == {"items": []}

    await publish_flow(admin, slug="tag-a", tags=["图论", "入门"])
    await publish_flow(admin, slug="tag-b", tags=["模拟"])
    r = await client.get("/api/v1/tags")
    items = r.json()["items"]
    # 按标签 id 升序（首次出现顺序）
    assert [t["name"] for t in items] == ["图论", "入门", "模拟"]
    assert all(isinstance(t["id"], str) for t in items)
