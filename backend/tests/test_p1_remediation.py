"""A1R 修订回归（R2/R3/R4 与契约相邻检查）。

对应 docs/P1_REMEDIATION_PLAN.md §4–§6 与 ACCEPTANCE_CHECKLIST A1R。
所有用例运行在 R1 隔离出的专用测试实例上（conftest 先校验 TEST_*）。
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

from tests.conftest import ORIGIN, get_csrf, login, register, write

ORIGIN_EVIL = "http://evil.example"


# ---------- 公共辅助 ----------


async def _issue_reset_token(username: str, ttl_hours: int = 24) -> str:
    """直接发放一次性重置凭据（等价 CLI 发放路径），返回原文。"""
    from app.core.db import session_scope
    from app.models.user import User
    from app.services import auth_service

    async with session_scope() as db:
        user = (await db.execute(select(User).where(User.username == username))).scalar_one()
        token, _ = await auth_service.issue_reset_token(db, user, ttl_hours=ttl_hours)
    return token


async def _session_row_exists(raw_token: str) -> bool:
    from app.core.db import session_scope
    from app.core.security import token_digest
    from app.models.user import UserSession

    async with session_scope() as db:
        row = (
            await db.execute(
                select(UserSession).where(UserSession.token_hash == token_digest(raw_token))
            )
        ).scalar_one_or_none()
        return row is not None


async def _set_session_expiry(raw_token: str, delta: timedelta) -> None:
    """直接改库将会话置为过期（模拟 TTL 到期）。"""
    from app.core.db import session_scope
    from app.core.security import token_digest
    from app.models.user import UserSession

    async with session_scope() as db:
        row = (
            await db.execute(
                select(UserSession).where(UserSession.token_hash == token_digest(raw_token))
            )
        ).scalar_one()
        row.expires_at = datetime.now(UTC) + delta


async def _delete_session_row(raw_token: str) -> None:
    """直接删库模拟“记录已撤销但客户端仍持 Cookie”。"""
    from app.core.db import session_scope
    from app.core.security import token_digest
    from app.models.user import UserSession

    async with session_scope() as db:
        row = (
            await db.execute(
                select(UserSession).where(UserSession.token_hash == token_digest(raw_token))
            )
        ).scalar_one_or_none()
        if row is not None:
            await db.delete(row)


async def _set_user_status(username: str, status: str) -> None:
    from app.core.db import session_scope
    from app.models.user import User

    async with session_scope() as db:
        user = (await db.execute(select(User).where(User.username == username))).scalar_one()
        user.status = status


async def _reset_row_state(token: str) -> tuple[bool, bool]:
    """返回 (凭据行存在, 已标记使用)。"""
    from app.core.db import session_scope
    from app.core.security import token_digest
    from app.models.user import PasswordResetToken

    async with session_scope() as db:
        row = (
            await db.execute(
                select(PasswordResetToken).where(
                    PasswordResetToken.token_hash == token_digest(token)
                )
            )
        ).scalar_one_or_none()
        if row is None:
            return False, False
        return True, row.used_at is not None


def _fresh_client(app, **kwargs) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, **kwargs), base_url="http://testserver"
    )


# ---------- R2：一次性凭据原子消费 ----------


async def test_concurrent_reset_exactly_one_204_one_422(app, client, monkeypatch):
    """两个独立客户端、独立事务并发消费同一凭据：恰一次 204、一次 422。

    开始同步用 asyncio.Barrier（两者都到达消费点后同时放行），
    整体等待上限 15s，超时即失败，可重复运行。
    """
    from app.services import auth_service

    await register(client, "race-user", "old-password-1")
    token = await _issue_reset_token("race-user")

    barrier = asyncio.Barrier(2)
    original = auth_service.complete_reset

    async def synced(db, *, token, new_password):
        await barrier.wait()  # 明确的开始同步点
        return await original(db, token=token, new_password=new_password)

    monkeypatch.setattr(auth_service, "complete_reset", synced)

    async def attempt(c: httpx.AsyncClient, new_password: str) -> tuple[int, str]:
        r = await write(
            c,
            "POST",
            "/api/v1/auth/reset-password/complete",
            json={"token": token, "new_password": new_password},
        )
        return r.status_code, new_password

    async with _fresh_client(app) as c2:
        results = await asyncio.wait_for(
            asyncio.gather(attempt(client, "winner-pass-1"), attempt(c2, "winner-pass-2")),
            timeout=15,
        )

    codes = sorted(status for status, _ in results)
    assert codes == [204, 422], f"期望恰一次 204 与一次 422，实际 {results}"

    winner_pw = next(pw for status, pw in results if status == 204)
    loser_pw = next(pw for status, pw in results if status == 422)
    # 仅成功请求的密码生效；败者密码与旧密码均失效
    assert (await login(client, "race-user", winner_pw)).status_code == 200
    assert (await login(client, "race-user", loser_pw)).status_code == 401
    assert (await login(client, "race-user", "old-password-1")).status_code == 401
    # 凭据已被消费
    assert await _reset_row_state(token) == (True, True)


async def test_reset_revokes_existing_sessions(client):
    """成功重置后该用户的既有会话被撤销。"""
    r = await register(client, "session-victim", "old-password-1")
    assert r.status_code == 201
    assert (await client.get("/api/v1/auth/me")).status_code == 200  # 既有会话有效

    token = await _issue_reset_token("session-victim")
    async with _fresh_client(client._transport.app) as c2:
        r = await write(
            c2,
            "POST",
            "/api/v1/auth/reset-password/complete",
            json={"token": token, "new_password": "brand-new-pass"},
        )
        assert r.status_code == 204

    r = await client.get("/api/v1/auth/me")
    assert r.status_code == 401 and r.json()["code"] == "SESSION_EXPIRED"


async def test_reset_expired_and_random_token_contract_error(client):
    """过期凭据与随机凭据均得到 422 VALIDATION_ERROR。"""
    await register(client, "expired-user", "old-password-1")
    expired = await _issue_reset_token("expired-user", ttl_hours=-1)
    r = await write(
        client,
        "POST",
        "/api/v1/auth/reset-password/complete",
        json={"token": expired, "new_password": "new-password-1"},
    )
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"

    r = await write(
        client,
        "POST",
        "/api/v1/auth/reset-password/complete",
        json={"token": "f" * 64, "new_password": "new-password-1"},
    )
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"


async def test_reset_rollback_on_failure_before_commit(client, monkeypatch):
    """密码写入后、提交前注入失败：回滚后凭据、旧密码与会话保持一致。"""
    from app.core.db import session_scope
    from app.services import auth_service

    await register(client, "rollback-user", "old-password-1")
    token = await _issue_reset_token("rollback-user")

    original_set_password = auth_service.set_password

    async def failing_set_password(db, user, new_password):
        await original_set_password(db, user, new_password)  # 密码已写入（flush）
        raise RuntimeError("injected failure before commit")

    monkeypatch.setattr(auth_service, "set_password", failing_set_password)
    with pytest.raises(RuntimeError, match="injected failure"):
        async with session_scope() as db:
            await auth_service.complete_reset(db, token=token, new_password="brand-new-pass")
    monkeypatch.undo()  # 恢复正常实现后再走 HTTP 路径

    # 回滚后三方一致：凭据未消费、旧密码有效、既有会话未被撤销
    assert await _reset_row_state(token) == (True, False)
    assert (await client.get("/api/v1/auth/me")).status_code == 200
    assert (await login(client, "rollback-user", "old-password-1")).status_code == 200
    assert (await login(client, "rollback-user", "brand-new-pass")).status_code == 401

    # 凭据仍可正常消费（一次成功）
    r = await write(
        client,
        "POST",
        "/api/v1/auth/reset-password/complete",
        json={"token": token, "new_password": "brand-new-pass"},
    )
    assert r.status_code == 204
    assert (await login(client, "rollback-user", "brand-new-pass")).status_code == 200


async def test_reset_token_expired_during_lock_wait_rejected(client):
    """行锁等待跨过有效期后必须拒绝消费（clock_timestamp 而非 now）。

    有效期检查在取锁之后、以真实墙钟求值：有效期设为 300ms 后届满，
    另一会话持行锁迫使消费方等待 500ms，解锁后必须 422。
    若用 now()（事务开始时间，早于锁等待），跨期仍会被放行（204），此用例即捕获该回归。
    """
    from sqlalchemy import text

    from app.core.db import session_factory, session_scope
    from app.core.security import token_digest
    from app.models.user import PasswordResetToken

    await register(client, "lockwait-user", "old-password-1")
    token = await _issue_reset_token("lockwait-user")

    async with session_scope() as db:
        await db.execute(
            text(
                "UPDATE password_reset_tokens "
                "SET expires_at = clock_timestamp() + interval '300 milliseconds' "
                "WHERE token_hash = :h"
            ),
            {"h": token_digest(token)},
        )

    locker = session_factory()
    try:
        locked = (
            await locker.execute(
                select(PasswordResetToken)
                .where(PasswordResetToken.token_hash == token_digest(token))
                .with_for_update()
            )
        ).scalar_one_or_none()
        assert locked is not None  # 行锁已持有

        task = asyncio.create_task(
            write(
                client,
                "POST",
                "/api/v1/auth/reset-password/complete",
                json={"token": token, "new_password": "after-wait-pass"},
            )
        )
        await asyncio.sleep(0.5)  # 锁等待跨过有效期
        await locker.rollback()  # 释放行锁，被阻塞的消费继续
        r = await asyncio.wait_for(task, timeout=15)
    finally:
        await locker.rollback()
        await locker.close()

    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"
    # 凭据未被消费、旧密码仍有效
    assert await _reset_row_state(token) == (True, False)
    assert (await login(client, "lockwait-user", "old-password-1")).status_code == 200
    assert (await login(client, "lockwait-user", "after-wait-pass")).status_code == 401


# ---------- R3：过期会话与 CSRF 恢复 ----------


async def test_expired_formal_session_rotates_csrf_then_login_succeeds(client):
    """复现基线修复：过期正式会话下曾连续两次 403 CSRF_TOKEN_INVALID。"""
    await register(client, "alice", "password-123")
    old_cookie = client.cookies.get("oj_session")
    await _set_session_expiry(old_cookie, timedelta(seconds=-1))

    # 换发：新 Cookie、新 CSRF，旧记录持久化删除
    r = await client.get("/api/v1/auth/csrf")
    assert r.status_code == 200
    new_cookie = client.cookies.get("oj_session")
    assert new_cookie and new_cookie != old_cookie
    assert not await _session_row_exists(old_cookie)
    # 新会话是预会话：Max-Age 与 pre_session_ttl 对齐
    assert f"Max-Age={24 * 3600}" in r.headers.get("set-cookie", "")

    # 修复后的关键断言：正确密码登录一次成功（曾为连续 403）
    r = await login(client, "alice", "password-123")
    assert r.status_code == 200
    # 正式会话 Cookie TTL 与 session_ttl_days 对齐
    assert f"Max-Age={7 * 86400}" in r.headers.get("set-cookie", "")
    assert (await client.get("/api/v1/auth/me")).status_code == 200


async def test_expired_pre_session_register_and_login_recover(app):
    """匿名预会话过期后，注册与登录均可恢复。"""
    async with _fresh_client(app) as c1:
        await c1.get("/api/v1/auth/csrf")
        old = c1.cookies.get("oj_session")
        await _set_session_expiry(old, timedelta(seconds=-1))
        r = await write(
            c1,
            "POST",
            "/api/v1/auth/register",
            json={"username": "reg-recover", "password": "password-123"},
        )
        assert r.status_code == 201
        assert c1.cookies.get("oj_session") != old
        assert not await _session_row_exists(old)

    async with _fresh_client(app) as c2:
        await c2.get("/api/v1/auth/csrf")
        old = c2.cookies.get("oj_session")
        await _set_session_expiry(old, timedelta(seconds=-1))
        r = await login(c2, "reg-recover", "password-123")
        assert r.status_code == 200


async def test_revoked_record_cookie_becomes_anonymous_presession(client):
    """记录已撤销但 Cookie 仍在：换成新的匿名预会话。"""
    await register(client, "revoked-user")
    old = client.cookies.get("oj_session")
    await _delete_session_row(old)

    r = await client.get("/api/v1/auth/csrf")
    assert r.status_code == 200
    assert client.cookies.get("oj_session") != old
    r = await client.get("/api/v1/auth/me")
    assert r.status_code == 401 and r.json()["code"] == "AUTH_REQUIRED"


async def test_disabled_account_cookie_becomes_anonymous_presession(client):
    """正式会话关联账号被禁用（遗留 Cookie）：按失效会话换发匿名预会话。"""
    await register(client, "disabled-user")
    old = client.cookies.get("oj_session")
    await _set_user_status("disabled-user", "disabled")

    r = await client.get("/api/v1/auth/csrf")
    assert r.status_code == 200
    assert client.cookies.get("oj_session") != old
    assert not await _session_row_exists(old)
    r = await client.get("/api/v1/auth/me")
    assert r.status_code == 401 and r.json()["code"] == "AUTH_REQUIRED"


async def test_authenticated_csrf_stable_and_login_rotation_invalidates_old(client):
    """有效登录态多标签页 CSRF 稳定且不轮换；登录轮换后旧 CSRF/旧记录失效。"""
    await register(client, "dave", "password-123")
    formal_cookie = client.cookies.get("oj_session")

    r1 = await client.get("/api/v1/auth/csrf")
    r2 = await client.get("/api/v1/auth/csrf")
    assert r1.status_code == r2.status_code == 200
    assert r1.json()["csrf_token"] == r2.json()["csrf_token"]
    # 有效会话复用，不轮换 Cookie
    assert client.cookies.get("oj_session") == formal_cookie
    # 该会话可写
    assert (await write(client, "POST", "/api/v1/auth/logout")).status_code == 204

    # 登录轮换：先持预会话，登录后旧记录删除、旧 CSRF 对新会话无效
    r = await get_csrf(client)
    pre_cookie = client.cookies.get("oj_session")
    old_csrf = r["X-CSRF-Token"]
    r = await login(client, "dave", "password-123")
    assert r.status_code == 200
    new_cookie = client.cookies.get("oj_session")
    assert new_cookie and new_cookie != pre_cookie
    assert not await _session_row_exists(pre_cookie)
    r = await client.post(
        "/api/v1/auth/logout", headers={"X-CSRF-Token": old_csrf, "Origin": ORIGIN}
    )
    assert r.status_code == 403 and r.json()["code"] == "CSRF_TOKEN_INVALID"

    # 旧 Cookie 对应记录已删除：单独客户端携带旧 Cookie → 401 SESSION_EXPIRED
    async with _fresh_client(client._transport.app) as old_client:
        r = await old_client.get("/api/v1/auth/me", headers={"Cookie": f"oj_session={pre_cookie}"})
        assert r.status_code == 401 and r.json()["code"] == "SESSION_EXPIRED"


async def test_expired_pre_session_csrf_cleanup_committed(client):
    """过期记录的清理实际提交到数据库（换发响应后行已不存在）。"""
    await client.get("/api/v1/auth/csrf")
    old = client.cookies.get("oj_session")
    await _set_session_expiry(old, timedelta(seconds=-1))
    r = await client.get("/api/v1/auth/csrf")
    assert r.status_code == 200
    assert await _session_row_exists(old) is False  # 已提交的删除，而非仅会话内 flush


# ---------- R4：限流来源与配额 ----------


async def test_register_rotating_xff_still_rate_limited(client):
    """同一真实来源轮换自带 X-Forwarded-For：第 6 次注册 429（伪造头无效）。"""
    statuses = []
    for i in range(6):
        hdrs = await get_csrf(client)
        hdrs["X-Forwarded-For"] = f"203.0.113.{i}"
        r = await client.post(
            "/api/v1/auth/register",
            headers=hdrs,
            json={"username": f"xff-user-{i}", "password": "password-123"},
        )
        statuses.append(r.status_code)
        if r.status_code == 429:
            assert r.json()["code"] == "RATE_LIMITED"
            retry = r.headers.get("Retry-After")
            assert retry is not None and int(retry) >= 1
    assert statuses == [201, 201, 201, 201, 201, 429], statuses


async def test_login_account_quota_shared_across_sources(app):
    """同一账号从两个真实来源尝试登录：命中独立的账号限额（5 次/分钟）。"""
    async with _fresh_client(app, client=("203.0.113.10", 40000)) as a:
        assert (await register(a, "quota-user")).status_code == 201

        async with _fresh_client(app, client=("198.51.100.7", 40001)) as b:
            statuses = []
            for i in range(6):
                c = a if i % 2 == 0 else b  # 轮换真实来源
                r = await write(
                    c,
                    "POST",
                    "/api/v1/auth/login",
                    json={"username": "quota-user", "password": "wrong-password"},
                )
                statuses.append(r.status_code)
            # 前 5 次为凭据错误（401），第 6 次按账号配额拒绝，与来源无关
            assert statuses[:5] == [401] * 5, statuses
            assert statuses[5] == 429
            r = await write(
                b,
                "POST",
                "/api/v1/auth/login",
                json={"username": "quota-user", "password": "wrong-password"},
            )
            assert r.json()["code"] == "RATE_LIMITED"
            assert int(r.headers["Retry-After"]) >= 1


async def test_login_ip_quota_rotating_accounts(client):
    """同一来源轮换账号：命中 IP 限额（10 次/分钟）。"""
    statuses = []
    for i in range(11):
        r = await write(
            client,
            "POST",
            "/api/v1/auth/login",
            json={"username": f"ghost-user-{i}", "password": "password-123"},
        )
        statuses.append(r.status_code)
    assert statuses[:10] == [401] * 10, statuses
    assert statuses[10] == 429


def test_rate_limit_defaults_match_contract():
    """默认值与 API_CONTRACT §5.1（10/5/5）一致。"""
    from app.core.config import get_settings

    s = get_settings()
    assert s.rate_login_ip_per_minute == 10
    assert s.rate_login_account_per_minute == 5
    assert s.rate_register_per_hour == 5


def test_forwarded_headers_ignored_unless_proxy_trusted():
    """R4 代理信任：开发配置（forwarded_allow_ips=""）不信任任何 XFF；
    显式受信来源时才采用代理清洗后的地址。"""
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

    captured: list = []

    async def dummy_app(scope, receive, send):
        captured.append(scope.get("client"))

    scope = {
        "type": "http",
        "client": ("127.0.0.1", 5000),
        "headers": [
            (b"host", b"testserver"),
            (b"x-forwarded-for", b"203.0.113.77"),
            (b"x-forwarded-proto", b"https"),
        ],
    }
    receive = lambda: None  # noqa: E731
    send = lambda: None  # noqa: E731

    # 开发服务器：forwarded_allow_ips="" -> trusted_hosts [""]，伪造头被忽略
    mw = ProxyHeadersMiddleware(dummy_app, trusted_hosts=[""])
    asyncio.run(mw(scope, receive, send))
    assert captured[-1] == ("127.0.0.1", 5000)

    # 受信代理（生产 Nginx 地址）：采用清洗后的客户端地址
    mw2 = ProxyHeadersMiddleware(dummy_app, trusted_hosts=["127.0.0.1"])
    asyncio.run(mw2(scope, receive, send))
    assert captured[-1] == ("203.0.113.77", 0)


# ---------- 契约相邻：管理写 404 优先于 CSRF ----------


async def test_admin_write_404_takes_priority_over_csrf(client):
    """非管理员（含匿名）管理写一律 404，覆盖缺 CSRF 与错误 Origin；管理员继续强制 CSRF。"""
    from tests.test_admin_accounts import make_admin

    # 匿名 + 恶意 Origin、无 CSRF 头 -> 404（不是 403）
    r = await client.post("/api/v1/admin/users/1/disable", headers={"Origin": ORIGIN_EVIL})
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"

    # 普通用户 + 完全无 CSRF/Origin 头 -> 404
    r = await register(client, "plain-user")
    victim_id = r.json()["user"]["id"]
    r = await client.post(f"/api/v1/admin/users/{victim_id}/disable")
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"

    # 管理员：资格通过后 Origin 与 CSRF 继续强制
    await make_admin()
    async with _fresh_client(client._transport.app) as admin:
        assert (await login(admin, "root", "admin-password-1")).status_code == 200

        # 错误 Origin -> 403 ORIGIN_NOT_ALLOWED
        r = await admin.post(
            f"/api/v1/admin/users/{victim_id}/disable",
            headers={
                "Origin": ORIGIN_EVIL,
                "X-CSRF-Token": (await get_csrf(admin))["X-CSRF-Token"],
            },
        )
        assert r.status_code == 403 and r.json()["code"] == "ORIGIN_NOT_ALLOWED"

        # 缺少 CSRF 头 -> 403 CSRF_TOKEN_MISSING
        r = await admin.post(f"/api/v1/admin/users/{victim_id}/disable", headers={"Origin": ORIGIN})
        assert r.status_code == 403 and r.json()["code"] == "CSRF_TOKEN_MISSING"

        # 资格 + Origin + CSRF 齐备 -> 成功
        r = await write(admin, "POST", f"/api/v1/admin/users/{victim_id}/disable")
        assert r.status_code == 200 and r.json()["status"] == "disabled"
