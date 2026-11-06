"""测试夹具：真实 PostgreSQL（oj_test）+ 真实 Redis（db 9），无替身。"""

from __future__ import annotations

import os
import sys

# 必须在导入 app 之前设置（Settings 在首次实例化时读取）
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://oj:oj@localhost:5432/oj_test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/9")
os.environ.setdefault("CELERY_BROKER_URL", "redis://localhost:6379/9")
os.environ.setdefault("CELERY_RESULT_BACKEND", "redis://localhost:6379/9")
os.environ.setdefault(
    "ALLOWED_ORIGINS", "http://testserver,http://localhost:5173,http://localhost:8000"
)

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

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEST_DB_NAME = "oj_test"
ORIGIN = "http://testserver"


@pytest.fixture(scope="session", autouse=True)
def test_database():
    """创建 oj_test 数据库并执行真实 Alembic 迁移。"""
    admin_url = "postgresql+psycopg://oj:oj@localhost:5432/postgres"
    import sqlalchemy as sa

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
                "TRUNCATE TABLE password_reset_tokens, user_sessions, users "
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
