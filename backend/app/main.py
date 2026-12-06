"""FastAPI 应用工厂：日志、请求上下文、统一错误、路由与 CSRF 全局校验。"""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import Depends, FastAPI, Request

from app.api import admin as admin_routes
from app.api import admin_contests as admin_contest_routes
from app.api import admin_judge as admin_judge_routes
from app.api import admin_ops as admin_ops_routes
from app.api import admin_problems as admin_problem_routes
from app.api import admin_settings as admin_settings_routes
from app.api import auth as auth_routes
from app.api import contests as contest_routes
from app.api import featured_lists as featured_list_routes
from app.api import health as health_routes
from app.api import problems as problem_routes
from app.api import rankings as ranking_routes
from app.api import study_lists as study_list_routes
from app.api import submissions as submission_routes
from app.api import trial_runs as trial_run_routes
from app.api import users as users_routes
from app.api.deps import admin_write_guard, csrf_protect
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.services.email_delivery import run_delivery

_ULID_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def new_request_id() -> str:
    """ULID 风格请求 ID（26 位 Crockford Base32）。"""
    n = (int(time.time() * 1000) << 80) | int.from_bytes(os.urandom(10), "big")
    chars = []
    for _ in range(26):
        chars.append(_ULID_ALPHABET[n & 31])
        n >>= 5
    return "".join(reversed(chars))


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings)
    logger = get_logger("app.http")

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        delivery = (
            asyncio.create_task(run_delivery())
            if settings.email_verification_required and settings.email_key_ready
            else None
        )
        try:
            yield
        finally:
            if delivery is not None:
                delivery.cancel()
                with suppress(asyncio.CancelledError):
                    await delivery

    app = FastAPI(
        title="FastAPI OJ",
        version="0.1.0",
        docs_url="/api/docs" if not settings.is_prod else None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    register_exception_handlers(app)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.request_id = new_request_id()
        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        response.headers["X-Request-Id"] = request.state.request_id
        logger.info(
            "request",
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            duration_ms=duration_ms,
            request_id=request.state.request_id,
        )
        return response

    # API 路由统一挂 CSRF/Origin 校验（安全方法在依赖内直接放行）
    app.include_router(auth_routes.router, prefix="/api/v1", dependencies=[Depends(csrf_protect)])
    app.include_router(users_routes.router, prefix="/api/v1", dependencies=[Depends(csrf_protect)])
    app.include_router(
        study_list_routes.router, prefix="/api/v1", dependencies=[Depends(csrf_protect)]
    )
    app.include_router(
        featured_list_routes.router, prefix="/api/v1", dependencies=[Depends(csrf_protect)]
    )
    # 公开题库（仅 GET；安全方法在依赖内放行）
    app.include_router(
        problem_routes.tags_router, prefix="/api/v1", dependencies=[Depends(csrf_protect)]
    )
    app.include_router(
        problem_routes.problems_router, prefix="/api/v1", dependencies=[Depends(csrf_protect)]
    )
    # 练习排行榜（P4）
    app.include_router(
        ranking_routes.router, prefix="/api/v1", dependencies=[Depends(csrf_protect)]
    )
    # 比赛（P5）
    app.include_router(
        contest_routes.router, prefix="/api/v1", dependencies=[Depends(csrf_protect)]
    )
    # 提交与评测读取（P3）
    app.include_router(
        submission_routes.router, prefix="/api/v1", dependencies=[Depends(csrf_protect)]
    )
    app.include_router(
        trial_run_routes.router, prefix="/api/v1", dependencies=[Depends(csrf_protect)]
    )
    app.include_router(
        submission_routes.meta_router, prefix="/api/v1", dependencies=[Depends(csrf_protect)]
    )
    # 管理路由：先管理员资格（非管理员一律 404），再 Origin/CSRF（§1.8 / A1R）
    app.include_router(
        admin_routes.router, prefix="/api/v1", dependencies=[Depends(admin_write_guard)]
    )
    app.include_router(
        admin_problem_routes.router, prefix="/api/v1", dependencies=[Depends(admin_write_guard)]
    )
    app.include_router(
        featured_list_routes.admin_router,
        prefix="/api/v1",
        dependencies=[Depends(admin_write_guard)],
    )
    app.include_router(
        admin_judge_routes.router, prefix="/api/v1", dependencies=[Depends(admin_write_guard)]
    )
    app.include_router(
        admin_contest_routes.router, prefix="/api/v1", dependencies=[Depends(admin_write_guard)]
    )
    app.include_router(
        admin_ops_routes.router, prefix="/api/v1", dependencies=[Depends(admin_write_guard)]
    )
    app.include_router(
        admin_settings_routes.router, prefix="/api/v1", dependencies=[Depends(admin_write_guard)]
    )
    health_router = health_routes.build_router()
    app.include_router(health_router, prefix="/api/v1")
    # 根路径别名，便于探活（[可逆] §15.2）
    app.add_api_route("/health/live", health_routes.live, methods=["GET"], tags=["health"])
    app.add_api_route("/health/ready", health_routes.ready, methods=["GET"], tags=["health"])

    return app


app = create_app()
