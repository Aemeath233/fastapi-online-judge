"""A1 账号闭环验收：注册、登录、会话、CSRF、撤销、限流。"""

from __future__ import annotations

import asyncio
import re

import httpx
from sqlalchemy import text

from tests.conftest import ORIGIN, get_csrf, login, register, write

RFC3339_MS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")


async def _me(client: httpx.AsyncClient) -> httpx.Response:
    return await client.get("/api/v1/auth/me")


# ---------- 健康检查 ----------


async def test_health_live_and_ready(client: httpx.AsyncClient):
    r = await client.get("/api/v1/health/live")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    r = await client.get("/api/v1/health/ready")
    assert r.status_code == 200, r.text
    # 契约 §9（2026-11-06 修订）：status=ready，checks 为布尔值
    body = r.json()
    assert body["status"] == "ready"
    assert body["checks"] == {"database": True, "redis": True}
    # 根路径别名
    assert (await client.get("/health/live")).status_code == 200
    assert (await client.get("/health/ready")).status_code == 200


# ---------- CSRF ----------


async def test_csrf_stable_across_tabs(client: httpx.AsyncClient):
    """多标签页共享同一会话，令牌稳定。"""
    first = await client.get("/api/v1/auth/csrf")
    second = await client.get("/api/v1/auth/csrf")
    assert first.status_code == 200 and second.status_code == 200
    assert first.json()["csrf_token"] == second.json()["csrf_token"]
    assert RFC3339_MS.match(first.json()["expires_at"])
    # 第二个“标签页”（独立 Cookie 罐、携带同一 Cookie）也读到同一令牌
    token = client.cookies.get("oj_session")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=client._transport.app), base_url="http://testserver"
    ) as tab2:
        tab2.cookies.set("oj_session", token)
        r = await tab2.get("/api/v1/auth/csrf")
        assert r.json()["csrf_token"] == first.json()["csrf_token"]


async def test_write_requires_csrf_and_origin(client: httpx.AsyncClient):
    body = {"username": "u1", "password": "password-123"}
    # 缺少 X-CSRF-Token
    r = await client.post("/api/v1/auth/register", json=body, headers={"Origin": ORIGIN})
    assert r.status_code == 403 and r.json()["code"] == "CSRF_TOKEN_MISSING"
    # 错误令牌
    r = await client.post(
        "/api/v1/auth/register",
        json=body,
        headers={"X-CSRF-Token": "wrong", "Origin": ORIGIN},
    )
    assert r.status_code == 403 and r.json()["code"] == "CSRF_TOKEN_INVALID"
    # 缺少 Origin/Referer
    csrf = await get_csrf(client)
    r = await client.post(
        "/api/v1/auth/register", json=body, headers={"X-CSRF-Token": csrf["X-CSRF-Token"]}
    )
    assert r.status_code == 403 and r.json()["code"] == "ORIGIN_NOT_ALLOWED"
    # Origin 不在允许集合
    r = await client.post(
        "/api/v1/auth/register",
        json=body,
        headers={"X-CSRF-Token": csrf["X-CSRF-Token"], "Origin": "http://evil.example"},
    )
    assert r.status_code == 403 and r.json()["code"] == "ORIGIN_NOT_ALLOWED"
    # 缺失 Origin 时回退 Referer
    r = await client.post(
        "/api/v1/auth/register",
        json=body,
        headers={
            "X-CSRF-Token": csrf["X-CSRF-Token"],
            "Referer": f"{ORIGIN}/register",
        },
    )
    assert r.status_code == 201, r.text


# ---------- 注册 ----------


async def test_register_and_me(client: httpx.AsyncClient):
    r = await register(client, "Alice_01", "password-123", nickname="爱丽丝")
    assert r.status_code == 201, r.text
    user = r.json()["user"]
    assert user["username"] == "alice_01"  # 小写规范化
    assert user["nickname"] == "爱丽丝"
    assert user["role"] == "user" and user["status"] == "active"
    assert user["id"].isdigit()  # bigint 字符串化
    assert RFC3339_MS.match(user["created_at"])

    r = await _me(client)
    assert r.status_code == 200 and r.json()["user"]["id"] == user["id"]

    r = await client.get("/api/v1/users/alice_01")
    assert r.status_code == 200
    assert r.json()["stats"] == {
        "practice_solved": 0,
        "practice_submissions": 0,
        "practice_accepted": 0,
        "last_ac_at": None,
    }


async def test_register_duplicate_username(client: httpx.AsyncClient):
    assert (await register(client, "bob")).status_code == 201
    # 大小写不同视为同一用户名
    r = await register(client, "BOB")
    assert r.status_code == 409 and r.json()["code"] == "USERNAME_TAKEN"


async def test_register_concurrent_unique(app):
    """并发注册同一用户名：恰好一个成功、一个 409。"""
    results = []

    async def _do(name: str):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as c:
            results.append(await register(c, "racer"))

    await asyncio.gather(_do("a"), _do("b"), _do("c"))
    codes = sorted(r.status_code for r in results)
    assert codes == [201, 409, 409], codes
    assert sum(1 for r in results if r.status_code == 201) == 1


async def test_register_validation_errors(client: httpx.AsyncClient):
    r = await register(client, "bad name!", "password-123")
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"
    assert r.json()["details"]["fields"]
    r = await register(client, "okuser", "short")
    assert r.status_code == 422


# ---------- 登录与轮换 ----------


async def test_login_wrong_password_and_unknown_user(client: httpx.AsyncClient):
    await register(client, "carol")
    r = await login(client, "carol", "wrong-password")
    assert r.status_code == 401 and r.json()["code"] == "INVALID_CREDENTIALS"
    r = await login(client, "ghost", "password-123")
    assert r.status_code == 401 and r.json()["code"] == "INVALID_CREDENTIALS"


async def test_login_rotates_session(client: httpx.AsyncClient):
    """登录轮换：预会话被删除，换发新 Cookie 与新 csrf 令牌。"""
    pre = await client.get("/api/v1/auth/csrf")
    pre_token = pre.json()["csrf_token"]
    old_cookie = client.cookies.get("oj_session")

    await register(client, "dave")
    client.cookies.delete("oj_session")
    r = await login(client, "dave")
    assert r.status_code == 200
    new_cookie = client.cookies.get("oj_session")
    assert new_cookie and new_cookie != old_cookie

    r = await client.get("/api/v1/auth/csrf")
    assert r.json()["csrf_token"] != pre_token

    # 旧预会话已删除：旧 Cookie 直接请求视为失效
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=client._transport.app), base_url="http://testserver"
    ) as old:
        old.cookies.set("oj_session", old_cookie)
        r = await old.get("/api/v1/auth/me")
        assert r.status_code == 401 and r.json()["code"] == "SESSION_EXPIRED"


async def test_session_expiry_returns_401(client: httpx.AsyncClient):
    from app.core.db import session_scope

    await register(client, "frank")
    async with session_scope() as db:
        await db.execute(text("UPDATE user_sessions SET expires_at = now() - interval '1 minute'"))

    r = await _me(client)
    assert r.status_code == 401 and r.json()["code"] == "SESSION_EXPIRED"


async def test_logout_revokes(client: httpx.AsyncClient):
    await register(client, "grace")
    r = await write(client, "POST", "/api/v1/auth/logout")
    assert r.status_code == 204
    r = await _me(client)
    assert r.status_code == 401 and r.json()["code"] == "AUTH_REQUIRED"


async def test_change_password_revokes_all_sessions(client: httpx.AsyncClient):
    await register(client, "heidi", "old-password-1")
    # 再开一个会话（第二处登录）
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=client._transport.app), base_url="http://testserver"
    ) as second:
        r = await login(second, "heidi", "old-password-1")
        assert r.status_code == 200

        r = await write(
            client,
            "POST",
            "/api/v1/auth/change-password",
            json={"current_password": "old-password-1", "new_password": "new-password-2"},
        )
        assert r.status_code == 204

        # 当前与第二会话均被撤销
        assert (await _me(client)).status_code == 401
        assert (await second.get("/api/v1/auth/me")).status_code == 401

        # 旧密码失效、新密码可登录
        r = await login(second, "heidi", "old-password-1")
        assert r.status_code == 401
        r = await login(second, "heidi", "new-password-2")
        assert r.status_code == 200


async def test_change_password_wrong_current(client: httpx.AsyncClient):
    await register(client, "ivan")
    r = await write(
        client,
        "POST",
        "/api/v1/auth/change-password",
        json={"current_password": "not-my-password", "new_password": "new-password-2"},
    )
    assert r.status_code == 401 and r.json()["code"] == "INVALID_CREDENTIALS"
    # 密码未被修改
    assert (await login(client, "ivan")).status_code == 200


# ---------- 资料 ----------


async def test_update_me_and_profile_visibility(client: httpx.AsyncClient):
    r = await register(client, "judy")
    uid = r.json()["user"]["id"]

    r = await write(client, "PATCH", "/api/v1/users/me", json={"nickname": "新昵称"})
    assert r.status_code == 200
    assert r.json()["user"]["nickname"] == "新昵称"
    assert r.json()["own_stats"]["practice_solved"] == 0

    r = await client.get(f"/api/v1/users/{uid}")  # 用 id 查会按用户名匹配 -> 404
    assert r.status_code == 404
    r = await client.get("/api/v1/users/judy")
    assert r.status_code == 200 and r.json()["user"]["nickname"] == "新昵称"
    assert (await client.get("/api/v1/users/nobody")).status_code == 404

    r = await write(
        client,
        "PATCH",
        "/api/v1/users/me",
        json={
            "bio": "专注于图论与动态规划",
            "organization": "计算机学院",
            "website": "https://github.com/judy-oj",
            "default_language": "cpp17",
            "avatar_color": "sky",
        },
    )
    assert r.status_code == 200
    updated = r.json()["user"]
    assert updated["bio"] == "专注于图论与动态规划"
    assert updated["organization"] == "计算机学院"
    assert updated["website"] == "https://github.com/judy-oj"
    assert updated["default_language"] == "cpp17"
    assert updated["avatar_color"] == "sky"

    public_user = (await client.get("/api/v1/users/judy")).json()["user"]
    assert public_user["bio"] == "专注于图论与动态规划"
    assert public_user["organization"] == "计算机学院"
    assert public_user["website"] == "https://github.com/judy-oj"
    assert public_user["avatar_color"] == "sky"

    bad_url = await write(
        client, "PATCH", "/api/v1/users/me", json={"website": "javascript:alert(1)"}
    )
    assert bad_url.status_code == 422
    bad_lang = await write(
        client, "PATCH", "/api/v1/users/me", json={"default_language": "unknown-lang"}
    )
    assert bad_lang.status_code == 422

    cleared = await write(
        client, "PATCH", "/api/v1/users/me", json={"bio": "", "website": None}
    )
    assert cleared.status_code == 200
    assert cleared.json()["user"]["bio"] is None
    assert cleared.json()["user"]["website"] is None


async def test_session_list_and_revoke_other_sessions(client: httpx.AsyncClient):
    await register(client, "lina")
    transport = httpx.ASGITransport(app=client._transport.app)  # type: ignore[union-attr]
    async with (
        httpx.AsyncClient(transport=transport, base_url="http://testserver") as second,
        httpx.AsyncClient(transport=transport, base_url="http://testserver") as outsider,
    ):
        assert (await login(second, "lina")).status_code == 200
        await register(outsider, "mike")

        listed = await client.get("/api/v1/auth/sessions")
        assert listed.status_code == 200
        assert listed.headers["cache-control"] == "private, no-store"
        body = listed.json()
        assert body["total"] == 2
        current = next(item for item in body["items"] if item["is_current"])
        other = next(item for item in body["items"] if not item["is_current"])

        # 不能用此接口下线当前会话，也不能下线他人会话
        self_del = await write(client, "DELETE", f"/api/v1/auth/sessions/{current['id']}")
        assert self_del.status_code == 409
        cross_del = await write(outsider, "DELETE", f"/api/v1/auth/sessions/{other['id']}")
        assert cross_del.status_code == 404

        # 下线其他单条会话后，该会话立即失效
        ok_del = await write(client, "DELETE", f"/api/v1/auth/sessions/{other['id']}")
        assert ok_del.status_code == 204
        assert (await second.get("/api/v1/auth/me")).status_code == 401
        assert (await _me(client)).status_code == 200

        # 再登录一次并用 others 批量下线
        assert (await login(second, "lina")).status_code == 200
        bulk = await write(client, "DELETE", "/api/v1/auth/sessions/others")
        assert bulk.status_code == 200 and bulk.json() == {"revoked": 1}
        assert (await second.get("/api/v1/auth/me")).status_code == 401
        assert (await _me(client)).status_code == 200


# ---------- 限流 ----------


async def test_login_rate_limit(client: httpx.AsyncClient):
    await register(client, "kate")
    codes = []
    for _ in range(12):
        r = await login(client, "kate", "wrong-password")
        codes.append(r.status_code)
        if r.status_code == 429:
            assert r.headers.get("Retry-After")
            assert r.json()["code"] == "RATE_LIMITED"
            break
    assert 429 in codes, codes
