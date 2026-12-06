"""测试夹具：专用测试实例（deploy/compose.test.yml，15432/16379），无替身。

R1 隔离：导入 app、建库、迁移、TRUNCATE、FLUSHDB 之前先校验 TEST_* 目标；
违规立即失败，拒绝不会触及任何连接或清理。
"""

from __future__ import annotations

import os
import shutil
import sys

from tests.envcheck import (
    TestEnvError,
    cleanup_test_storage,
    prepare_test_env,
    prepare_test_storage,
)

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEST_DB_NAME = "oj_test"
ORIGIN = "http://testserver"

# 必须在导入 app 之前：先建立本轮独立文件空间并校验归属，再覆盖数据库/Redis/存储配置
try:
    _test_storage = prepare_test_storage(os.environ, os.path.join(BACKEND_DIR, ".env"), BACKEND_DIR)
except TestEnvError as exc:
    raise SystemExit(f"测试文件存储隔离无效（尚未执行任何连接或清理）：{exc}") from exc

TEST_DATA_PARENT = _test_storage["parent"]
TEST_DATA_DIR = _test_storage["test_data_dir"]
TEST_RUN_ID = _test_storage["run_id"]
BUSINESS_DATA_DIR = _test_storage["business_dir"]

os.environ.update(
    {
        "TEST_DATA_DIR": TEST_DATA_DIR,
        "OJ_TEST_RUN_ID": TEST_RUN_ID,
        "STORAGE_LOCK_NAMESPACE": f"oj-test-{TEST_RUN_ID}",
    }
)

# 覆盖数据库/Redis 目标（进程内业务 DATABASE_URL/REDIS_URL 被替换）
try:
    _test_overlay = prepare_test_env(os.environ, os.path.join(BACKEND_DIR, ".env.test"))
except TestEnvError as exc:
    cleanup_test_storage(TEST_DATA_PARENT, TEST_RUN_ID)
    raise SystemExit(f"测试环境配置无效（尚未执行任何连接或清理）：{exc}") from exc
os.environ.update(_test_overlay)
os.environ.update(
    EMAIL_ACCOUNTS_ENABLED="false",
    EMAIL_CODE_SECRET="",
    SMTP_HOST="",
    SMTP_USERNAME="",
    SMTP_PASSWORD="",
    SMTP_FROM="",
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


@pytest.fixture(scope="session", autouse=True)
def test_storage_space():
    """本轮独立文件空间：测试结束后按运行标记清理；失败留下可定位路径。"""
    yield
    ok, reason = cleanup_test_storage(TEST_DATA_PARENT, TEST_RUN_ID, BUSINESS_DATA_DIR)
    if not ok:
        print(f"\n[test-storage] 清理失败：{reason}", file=sys.stderr)


@pytest_asyncio.fixture(autouse=True)
async def clean_state():
    """每个测试后清空表与限流键，并释放连接（跨事件循环安全）。"""
    yield

    from app.core.db import engine
    from app.core.redis_client import get_redis

    async with engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE TABLE featured_lists, attachment_blobs, smtp_settings, email_challenges, "
                "password_reset_tokens, user_sessions, users, tags "
                "RESTART IDENTITY CASCADE"
            )
        )
    await engine.dispose()
    try:
        await get_redis().flushdb()
    except Exception:
        pass

    # 每个测试后清空本轮文件空间的内容/临时目录，避免跨测试污染 GC 计数
    from app import storage

    for sub in ("content", "tmp"):
        base = storage.root_dir() / sub
        if not base.is_dir():
            continue
        for child in base.iterdir():
            try:
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink(missing_ok=True)
            except OSError:
                continue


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
