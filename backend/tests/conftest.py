"""测试夹具：专用测试实例（deploy/compose.test.yml，15432/16379），无替身。

R1 隔离：导入 app、建库、迁移、TRUNCATE、FLUSHDB 之前先校验 TEST_* 目标；
违规立即失败，拒绝不会触及任何连接或清理。
"""

from __future__ import annotations

import os
import sys

from tests.envcheck import TestEnvError, prepare_test_env

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEST_DB_NAME = "oj_test"
ORIGIN = "http://testserver"

# 必须在导入 app 之前：校验 + 显式覆盖（进程内业务 DATABASE_URL/REDIS_URL 被替换）
try:
    _test_overlay = prepare_test_env(os.environ, os.path.join(BACKEND_DIR, ".env.test"))
except TestEnvError as exc:
    raise SystemExit(f"测试环境配置无效（尚未执行任何连接或清理）：{exc}") from exc
os.environ.update(_test_overlay)

import asyncio  # noqa: E402

import httpx  # noqa: E402
import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from alembic import command as alembic_command  # noqa: E402
from alembic.config import Config as AlembicConfig  # noqa: E402
from sqlalchemy import text  # noqa: E402

# psycopg 异步模式在 Windows 上不支持 ProactorEventLoop
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


@pytest.fixture(scope="session", autouse=True)
def test_database():
    """在专用测试库上执行真实 Alembic 迁移；管理连接由 TEST_DATABASE_URL 派生。"""
    import sqlalchemy as sa

    # 二次断言：fixture 运行时环境仍指向测试目标
    # （DATABASE_URL 等已被覆盖为测试值，复检时按“未提供业务环境变量”处理）
    _check_env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("DATABASE_URL", "REDIS_URL", "CELERY_BROKER_URL", "CELERY_RESULT_BACKEND")
    }
    overlay = prepare_test_env(_check_env, os.path.join(BACKEND_DIR, ".env.test"))
    assert os.environ["DATABASE_URL"] == overlay["DATABASE_URL"]

    test_url = sa.make_url(os.environ["TEST_DATABASE_URL"])
    admin_url = test_url.set(database="postgres")
    with sa.create_engine(admin_url).connect() as conn:
        conn = conn.execution_options(isolation_level="AUTOCOMMIT")
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": TEST_DB_NAME}
        ).fetchone()
        if not exists:
            conn.execute(text(f"CREATE DATABASE {TEST_DB_NAME}"))
    cfg = AlembicConfig(os.path.join(BACKEND_DIR, "alembic.ini"))
    alembic_command.upgrade(cfg, "head")
    yield


@pytest_asyncio.fixture(autouse=True)
async def clean_state():
    """每个测试后清空表与限流键，并释放连接（跨事件循环安全）。"""
    yield

    from app.core.db import engine
    from app.core.redis_client import get_redis

    async with engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE TABLE password_reset_tokens, user_sessions, users, tags "
                "RESTART IDENTITY CASCADE"
            )
        )
    await engine.dispose()
    try:
        await get_redis().flushdb()
    except Exception:
        pass


@pytest_asyncio.fixture
async def app():
    from app.main import create_app

    return create_app()


@pytest_asyncio.fixture
async def client(app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        yield c


async def get_csrf(client: httpx.AsyncClient) -> dict[str, str]:
    resp = await client.get("/api/v1/auth/csrf")
    assert resp.status_code == 200, resp.text
    return {"X-CSRF-Token": resp.json()["csrf_token"], "Origin": ORIGIN}


async def write(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    **kwargs,
) -> httpx.Response:
    """带 CSRF 头的写请求（每次写前重新获取当前会话的令牌）。"""
    hdrs = headers if headers is not None else await get_csrf(client)
    return await client.request(method, url, headers=hdrs, **kwargs)


async def register(
    client: httpx.AsyncClient,
    username: str,
    password: str = "password-123",
    nickname: str | None = None,
) -> httpx.Response:
    payload = {"username": username, "password": password}
    if nickname:
        payload["nickname"] = nickname
    return await write(client, "POST", "/api/v1/auth/register", json=payload)


async def login(
    client: httpx.AsyncClient, username: str, password: str = "password-123"
) -> httpx.Response:
    return await write(
        client, "POST", "/api/v1/auth/login", json={"username": username, "password": password}
    )
