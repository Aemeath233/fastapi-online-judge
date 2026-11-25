"""异步数据库引擎与会话。"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

# Windows 开发环境：psycopg 异步依赖 add_reader，ProactorEventLoop 不支持
# （生产与 CI 均为 Linux，不受影响）；必须在事件循环创建前设置。
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from app.core.config import get_settings  # noqa: E402

_settings = get_settings()

engine = create_async_engine(
    _settings.database_url,
    hide_parameters=True,
    pool_pre_ping=True,
    pool_recycle=1800,
    pool_size=_settings.db_pool_size,
    max_overflow=_settings.db_max_overflow,
    pool_timeout=_settings.db_pool_timeout_seconds,
)
session_factory = async_sessionmaker(engine, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI 依赖：请求级数据库会话。"""
    async with session_factory() as session:
        yield session


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """脚本/后台任务用：结束时提交或回滚。"""
    async with session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
