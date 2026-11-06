"""健康检查：live（进程存活）与 ready（依赖就绪）。挂载于 /api/v1/health/* 与根路径别名。"""

from __future__ import annotations

from typing import TypedDict

from fastapi import Response
from sqlalchemy import text

from app.api.deps import DbSession
from app.core.errors import AppError
from app.core.logging import get_logger
from app.core.redis_client import get_redis

logger = get_logger("app.health")


class LiveResponse(TypedDict):
    status: str  # 固定 "ok"


class ReadyChecks(TypedDict):
    database: bool
    redis: bool


class ReadyResponse(TypedDict):
    status: str  # 固定 "ready"
    checks: ReadyChecks


async def live() -> LiveResponse:
    return {"status": "ok"}


async def ready(response: Response, db: DbSession) -> ReadyResponse:
    try:
        await db.run_sync(lambda session: session.execute(text("SELECT 1")))
        database = True
    except Exception as exc:
        logger.warning("ready_database_failed", error=str(exc))
        database = False
    try:
        await get_redis().ping()
        redis = True
    except Exception as exc:
        logger.warning("ready_redis_failed", error=str(exc))
        redis = False

    if not (database and redis):
        raise AppError(
            "SERVICE_UNAVAILABLE",
            "依赖未就绪",
            503,
            details={"checks": {"database": database, "redis": redis}},
        )
    return {"status": "ready", "checks": {"database": database, "redis": redis}}


def build_router():
    from fastapi import APIRouter

    router = APIRouter(prefix="/health", tags=["health"])
    router.add_api_route("/live", live, methods=["GET"])
    router.add_api_route("/ready", ready, methods=["GET"])
    return router
