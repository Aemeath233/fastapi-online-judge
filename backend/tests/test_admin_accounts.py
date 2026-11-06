"""管理接口越权（一律 404）、禁用撤销、一次性重置凭据。"""

from __future__ import annotations

import httpx

from tests.conftest import login, register, write


async def make_admin(username: str = "root", password: str = "admin-password-1") -> None:
    from app.core.db import session_scope
    from app.core.security import hash_password
    from app.models.user import User

    async with session_scope() as db:
        db.add(
            User(
                username=username,
                nickname=username,
                password_hash=hash_password(password),
                role="admin",
                status="active",
            )
        )


async def test_admin_routes_hidden_from_non_admins(client: httpx.AsyncClient):
    # 匿名
    r = await client.get("/api/v1/admin/users")
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"
    # 普通用户
    await register(client, "normal-user")
    r = await client.get("/api/v1/admin/users")
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"
    # 写操作同样 404（不是 403）
    r = await write(client, "POST", "/api/v1/admin/users/1/disable")
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"
    # 管理员可见
    await make_admin()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=client._transport.app), base_url="http://testserver"
    ) as admin:
        r = await login(admin, "root", "admin-password-1")
        assert r.status_code == 200
        r = await admin.get("/api/v1/admin/users")
        assert r.status_code == 200
        assert r.json()["total"] >= 2
        assert r.json()["page"] == 1


async def test_disable_revokes_sessions_and_blocks_login(client: httpx.AsyncClient):
    await make_admin()
    r = await register(client, "victim")
    victim_id = r.json()["user"]["id"]

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=client._transport.app), base_url="http://testserver"
    ) as admin:
        await login(admin, "root", "admin-password-1")
        r = await write(admin, "POST", f"/api/v1/admin/users/{victim_id}/disable")
        assert r.status_code == 200 and r.json()["status"] == "disabled"

    # 既有会话被撤销
    r = await client.get("/api/v1/auth/me")
    assert r.status_code == 401 and r.json()["code"] == "SESSION_EXPIRED"
    # 密码正确但禁用 -> 403 ACCOUNT_DISABLED；密码错误 -> 401
    r = await login(client, "victim", "password-123")
    assert r.status_code == 403 and r.json()["code"] == "ACCOUNT_DISABLED"
    r = await login(client, "victim", "wrong-password")
    assert r.status_code == 401 and r.json()["code"] == "INVALID_CREDENTIALS"
    # 禁用账号主页不可见
    assert (await client.get("/api/v1/users/victim")).status_code == 404

    # 恢复后可登录
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=client._transport.app), base_url="http://testserver"
    ) as admin:
        await login(admin, "root", "admin-password-1")
        r = await write(admin, "POST", f"/api/v1/admin/users/{victim_id}/enable")
        assert r.status_code == 200 and r.json()["status"] == "active"
    assert (await login(client, "victim", "password-123")).status_code == 200


async def test_reset_credentials_flow(client: httpx.AsyncClient):
    await make_admin()
    r = await register(client, "reset-me", "old-password-1")
    uid = r.json()["user"]["id"]

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=client._transport.app), base_url="http://testserver"
    ) as admin:
        await login(admin, "root", "admin-password-1")
        r = await write(admin, "POST", f"/api/v1/admin/users/{uid}/reset-credentials")
        assert r.status_code == 200
        token = r.json()["token"]
        assert token

    # 匿名可用（预会话 + CSRF）完成重置
    client.cookies.delete("oj_session")
    r = await write(
        client,
        "POST",
        "/api/v1/auth/reset-password/complete",
        json={"token": token, "new_password": "brand-new-pass"},
    )
    assert r.status_code == 204

    # 旧会话撤销、旧密码失效、新密码生效
    r = await login(client, "reset-me", "old-password-1")
    assert r.status_code == 401
    r = await login(client, "reset-me", "brand-new-pass")
    assert r.status_code == 200

    # 令牌一次性
    r = await write(
        client,
        "POST",
        "/api/v1/auth/reset-password/complete",
        json={"token": token, "new_password": "another-pass-1"},
    )
    assert r.status_code == 422
