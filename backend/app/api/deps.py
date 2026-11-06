"""路由依赖：数据库、会话解析、当前用户、管理员、CSRF/Origin 校验。"""

from __future__ import annotations

from typing import Annotated
from urllib.parse import urlparse

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import AppError
from app.core.security import token_digest
from app.models.user import User, UserSession
from app.services import auth_service

settings = get_settings()

DbSession = Annotated[AsyncSession, Depends(get_db)]

_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


async def resolve_session(request: Request, db: AsyncSession) -> UserSession | None:
    """按 Cookie 解析会话，结果缓存在 request.state（供用户与 CSRF 依赖共用）。

    有效性判定与 /auth/csrf 共用 auth_service.evaluate_session（R3 统一规则）；
    过期或用户失效的会话在本请求内持久化删除。
    """
    if getattr(request.state, "session_resolved", False):
        return request.state.session_row
    request.state.session_resolved = True
    request.state.session_row = None
    request.state.session_user = None
    request.state.session_error = None

    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        return None
    from sqlalchemy import select

    row = (
        await db.execute(select(UserSession).where(UserSession.token_hash == token_digest(token)))
    ).scalar_one_or_none()
    state, user = await auth_service.evaluate_session(db, row)
    if state == auth_service.SESSION_OK and row is not None:
        request.state.session_row = row
        request.state.session_user = user
        return row
    if row is not None:
        await db.delete(row)
        await db.flush()
    if token:
        # Cookie 指向不存在/过期/已失效的会话 -> SESSION_EXPIRED
        request.state.session_error = "expired"
    return None


async def get_optional_user(request: Request, db: DbSession) -> User | None:
    await resolve_session(request, db)
    return request.state.session_user


async def get_current_user(
    request: Request,
    user: Annotated[User | None, Depends(get_optional_user)],
) -> User:
    if user is None:
        if getattr(request.state, "session_error", None) == "expired":
            raise AppError("SESSION_EXPIRED", "会话已过期或已撤销，请重新登录", 401)
        raise AppError("AUTH_REQUIRED", "请先登录", 401)
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_admin_user(
    request: Request, user: Annotated[User | None, Depends(get_optional_user)]
) -> User:
    """管理路由：非管理员（含匿名）一律 404，不暴露管理接口存在性（§1.8）。"""
    if user is None or user.role != "admin":
        raise AppError("NOT_FOUND", "资源不存在", 404)
    return user


AdminUser = Annotated[User, Depends(get_admin_user)]


async def admin_write_guard(
    request: Request, db: DbSession, _admin: Annotated[User, Depends(get_admin_user)]
) -> None:
    """管理路由守卫（§1.8 / A1R）：先管理员资格（非管理员含匿名一律 404），
    具备资格后继续强制 Origin 与 CSRF 校验（顺序不可颠倒）。"""
    await csrf_protect(request, db)


def _request_origin(request: Request) -> str | None:
    origin = request.headers.get("origin")
    if origin:
        return origin.rstrip("/")
    referer = request.headers.get("referer")
    if referer:
        parts = urlparse(referer)
        if parts.scheme and parts.netloc:
            return f"{parts.scheme}://{parts.netloc}"
    return None


async def csrf_protect(request: Request, db: DbSession) -> None:
    """非安全方法：Origin/Referer 校验 + X-CSRF-Token 与会话令牌匹配（§1.2）。"""
    if request.method not in _UNSAFE_METHODS:
        return

    origin = _request_origin(request)
    if origin is None or origin not in settings.origin_set:
        raise AppError("ORIGIN_NOT_ALLOWED", "请求来源不被允许", 403)

    header_token = request.headers.get("x-csrf-token")
    if not header_token:
        raise AppError("CSRF_TOKEN_MISSING", "缺少 X-CSRF-Token 请求头", 403)

    import hmac

    session = await resolve_session(request, db)
    if session is None or not hmac.compare_digest(session.csrf_token, header_token):
        raise AppError(
            "CSRF_TOKEN_INVALID",
            "CSRF 令牌无效，请重新获取 /auth/csrf",
            403,
        )
