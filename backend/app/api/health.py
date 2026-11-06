"""健康检查：live（进程存活）与 ready（依赖就绪）。挂载于 /api/v1/health/* 与根路径别名。"""

from __future__ import annotations

from fastapi import Response
from sqlalchemy import text

from app.api.deps import DbSession
from app.core.errors import AppError
from app.core.logging import get_logger
from app.core.redis_client import get_redis

logger = get_logger("app.health")


async def live() -> dict[str, str]:
    return {"status": "ok"}


async def ready(response: Response, db: DbSession) -> dict[str, object]:
    checks: dict[str, bool] = {}
    try:
        await db.run_sync(lambda session: session.execute(text("SELECT 1")))
        checks["database"] = True
    except Exception as exc:
        logger.warning("ready_database_failed", error=str(exc))
        checks["database"] = False
    try:
        await get_redis().ping()
        checks["redis"] = True
    except Exception as exc:
        logger.warning("ready_redis_failed", error=str(exc))
        checks["redis"] = False

    if not all(checks.values()):
        raise AppError("SERVICE_UNAVAILABLE", "依赖未就绪", 503, details={"checks": checks})
    return {"status": "ready", "checks": checks}


def build_router():
    from fastapi import APIRouter

    router = APIRouter(prefix="/health", tags=["health"])
    router.add_api_route("/live", live, methods=["GET"])
    router.add_api_route("/ready", ready, methods=["GET"])
    return router
