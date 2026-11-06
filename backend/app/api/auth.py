"""认证路由：预会话/CSRF、注册、登录、退出、me、改密码、重置凭据完成（§3.2）。"""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status

from app.api.deps import CurrentUser, DbSession
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.ratelimit import enforce_rate_limit
from app.schemas.auth import (
    ChangePasswordRequest,
    CsrfResponse,
    LoginRequest,
    RegisterRequest,
    ResetPasswordCompleteRequest,
    UserEnvelope,
)
from app.schemas.user import User as UserSchema
from app.services import auth_service


def _envelope(user) -> UserEnvelope:
    return UserEnvelope(user=UserSchema.model_validate(user))


settings = get_settings()

router = APIRouter(prefix="/auth", tags=["auth"])


def _client_ip(request: Request) -> str:
    """限流来源取 ASGI 连接对端地址。

    应用不读取 X-Forwarded-For：受信代理地址解析由服务器代理配置完成
    （开发：uvicorn --forwarded-allow-ips 显式限定；生产：Nginx 清洗 XFF 并
    将 uvicorn 的受信来源限定为 Nginx 地址），直连客户端自带转发头无效。
    """
    return request.client.host if request.client else "unknown"


def set_session_cookie(response: Response, token: str, *, pre_session: bool = False) -> None:
    if pre_session:
        max_age = settings.pre_session_ttl_hours * 3600
    else:
        max_age = settings.session_ttl_days * 86400
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=max_age,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.session_cookie_secure,
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        settings.session_cookie_name,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.session_cookie_secure,
    )


async def _cookie_session(db: DbSession, request: Request):
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        return None
    return await auth_service.find_session(db, token)


@router.get("/csrf", response_model=CsrfResponse)
async def get_csrf(request: Request, response: Response, db: DbSession) -> CsrfResponse:
    """读取或换发 CSRF（R3 矩阵）：

    - 无 Cookie / 会话不存在：新建预会话并下发 Cookie；
    - 会话过期或所属用户已失效：持久化删除旧记录，新建预会话并轮换 Cookie；
    - 有效会话：复用（不轮换 Cookie），同一会话内令牌稳定。
    认证与写请求沿用同一有效性判定（auth_service.evaluate_session）。
    """
    token = request.cookies.get(settings.session_cookie_name)
    session = await auth_service.find_session(db, token) if token else None
    state, _ = await auth_service.evaluate_session(db, session)
    if state == auth_service.SESSION_OK and session is not None:
        return CsrfResponse(csrf_token=session.csrf_token, expires_at=session.expires_at)
    if session is not None:
        await db.delete(session)  # 过期/失效会话的持久化清理
    session, raw = await auth_service.create_session(db, pre_session=True)
    await db.commit()
    set_session_cookie(response, raw, pre_session=True)
    return CsrfResponse(csrf_token=session.csrf_token, expires_at=session.expires_at)


@router.post("/register", response_model=UserEnvelope, status_code=status.HTTP_201_CREATED)
async def register(
    request: Request, response: Response, body: RegisterRequest, db: DbSession
) -> UserEnvelope:
    await enforce_rate_limit(
        f"register:{_client_ip(request)}", settings.rate_register_per_hour, 3600
    )
    if await auth_service.username_taken(db, body.username):
        raise AppError("USERNAME_TAKEN", "用户名已被使用", 409)
    user = await auth_service.create_user(
        db, username=body.username, password=body.password, nickname=body.nickname
    )
    old_session = await _cookie_session(db, request)
    if old_session is not None:
        await auth_service.delete_session(db, old_session)
    _, token = await auth_service.create_session(db, user=user)
    await db.commit()
    set_session_cookie(response, token)
    return _envelope(user)


@router.post("/login", response_model=UserEnvelope)
async def login(
    request: Request, response: Response, body: LoginRequest, db: DbSession
) -> UserEnvelope:
    ip = _client_ip(request)
    await enforce_rate_limit(
        f"login-acct:{auth_service.normalize_username(body.username)}",
        settings.rate_login_account_per_minute,
        60,
    )
    await enforce_rate_limit(f"login-ip:{ip}", settings.rate_login_ip_per_minute, 60)
    user = await auth_service.authenticate(db, username=body.username, password=body.password)
    old_session = await _cookie_session(db, request)
    if old_session is not None:
        await auth_service.delete_session(db, old_session)
    _, token = await auth_service.create_session(db, user=user)
    await db.commit()
    set_session_cookie(response, token)
    return _envelope(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response, db: DbSession, user: CurrentUser) -> None:
    session = getattr(request.state, "session_row", None)
    if session is not None:
        await auth_service.delete_session(db, session)
        await db.commit()
    clear_session_cookie(response)


@router.get("/me", response_model=UserEnvelope)
async def auth_me(user: CurrentUser) -> UserEnvelope:
    return _envelope(user)


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    response: Response, body: ChangePasswordRequest, db: DbSession, user: CurrentUser
) -> None:
    await auth_service.change_password(
        db, user=user, current_password=body.current_password, new_password=body.new_password
    )
    await db.commit()
    clear_session_cookie(response)


@router.post("/reset-password/complete", status_code=status.HTTP_204_NO_CONTENT)
async def reset_password_complete(
    response: Response, body: ResetPasswordCompleteRequest, db: DbSession
) -> None:
    await auth_service.complete_reset(db, token=body.token, new_password=body.new_password)
    await db.commit()
    clear_session_cookie(response)
