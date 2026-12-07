"""认证路由：预会话/CSRF、注册、登录、退出、me、改密码、重置凭据完成（§3.2）。"""

from __future__ import annotations

import hashlib

from fastapi import APIRouter, Request, Response, status
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, DbSession
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.ratelimit import enforce_rate_limit
from app.models import UserSession
from app.schemas.auth import (
    ActiveSessionItem,
    ActiveSessionsResponse,
    ChangePasswordRequest,
    CsrfResponse,
    EmailBindRequest,
    EmailCodeRequest,
    EmailCodeResponse,
    EmailResetRequest,
    EmailStatusResponse,
    EmailVerification,
    LoginRequest,
    RegisterRequest,
    ResetPasswordCompleteRequest,
    RevokeOtherSessionsResponse,
    UserEnvelope,
    VerifiedEmailResponse,
)
from app.schemas.user import User as UserSchema
from app.services import auth_service, email_accounts, smtp_settings


def _session_binding(session: UserSession) -> str:
    return hashlib.sha256(f"oj-session-binding:{session.token_hash}".encode()).hexdigest()


def _envelope(user, session: UserSession) -> UserEnvelope:
    return UserEnvelope(
        user=UserSchema.model_validate(user), session_binding=_session_binding(session)
    )


def _csrf_response(session: UserSession) -> CsrfResponse:
    return CsrfResponse(
        csrf_token=session.csrf_token,
        expires_at=session.expires_at,
        user_id=session.user_id,
        session_binding=_session_binding(session),
    )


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
    response.headers["Cache-Control"] = "private, no-store"
    token = request.cookies.get(settings.session_cookie_name)
    session = await auth_service.find_session(db, token) if token else None
    state, _ = await auth_service.evaluate_session(db, session)
    if state == auth_service.SESSION_OK and session is not None:
        return _csrf_response(session)
    if session is not None:
        await db.delete(session)  # 过期/失效会话的持久化清理
    session, raw = await auth_service.create_session(db, pre_session=True)
    await db.commit()
    set_session_cookie(response, raw, pre_session=True)
    return _csrf_response(session)


@router.post("/register", response_model=UserEnvelope, status_code=status.HTTP_201_CREATED)
async def register(
    request: Request, response: Response, body: RegisterRequest, db: DbSession
) -> UserEnvelope:
    proof = None
    verified_at = None
    if settings.email_verification_required or any(
        value is not None for value in (body.email, body.challenge_id, body.code)
    ):
        if body.email is None or body.challenge_id is None or body.code is None:
            await email_accounts.require_mail(db)
            raise AppError("VALIDATION_ERROR", "请先验证邮箱", 422)
        response.headers["Cache-Control"] = "private, no-store"
        proof = await email_accounts.verify_code(
            db,
            EmailVerification(email=body.email, challenge_id=body.challenge_id, code=body.code),
            session_id=request.state.session_row.id,
            purpose="register",
            ip=_client_ip(request),
        )
        verified_at = await email_accounts.clock_time(db)
    await enforce_rate_limit(
        f"register:{_client_ip(request)}", settings.rate_register_per_hour, 3600
    )
    if await auth_service.username_taken(db, body.username):
        raise AppError("USERNAME_TAKEN", "用户名已被使用", 409)
    user = await auth_service.create_user(
        db,
        username=body.username,
        password=body.password,
        nickname=body.nickname,
        email=proof.email if proof else None,
        email_verified_at=verified_at,
    )
    if proof is not None:
        proof.used_at = verified_at
    old_session = await _cookie_session(db, request)
    if old_session is not None:
        await auth_service.delete_session(db, old_session)
    session, token = await auth_service.create_session(db, user=user)
    await db.commit()
    set_session_cookie(response, token)
    return _envelope(user, session)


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
    session, token = await auth_service.create_session(db, user=user)
    await db.commit()
    set_session_cookie(response, token)
    return _envelope(user, session)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response, db: DbSession, user: CurrentUser) -> None:
    session = getattr(request.state, "session_row", None)
    if session is not None:
        await auth_service.delete_session(db, session)
        await db.commit()
    clear_session_cookie(response)


@router.get("/me", response_model=UserEnvelope)
async def auth_me(request: Request, response: Response, user: CurrentUser) -> UserEnvelope:
    response.headers["Cache-Control"] = "private, no-store"
    return _envelope(user, request.state.session_row)


@router.get("/sessions", response_model=ActiveSessionsResponse)
async def list_sessions(
    request: Request, response: Response, db: DbSession, user: CurrentUser
) -> ActiveSessionsResponse:
    response.headers["Cache-Control"] = "private, no-store"
    current_id = request.state.session_row.id
    rows = await auth_service.list_active_sessions(db, user.id)
    rows.sort(key=lambda row: (row.id != current_id,))
    items = [
        ActiveSessionItem(
            id=row.id,
            created_at=row.created_at,
            last_seen_at=row.last_seen_at,
            expires_at=row.expires_at,
            is_current=row.id == current_id,
        )
        for row in rows
    ]
    return ActiveSessionsResponse(items=items, total=len(items))


@router.delete("/sessions/others", response_model=RevokeOtherSessionsResponse)
async def delete_other_sessions(
    request: Request, db: DbSession, user: CurrentUser
) -> RevokeOtherSessionsResponse:
    revoked = await auth_service.revoke_other_sessions(
        db, user.id, request.state.session_row.id
    )
    await db.commit()
    return RevokeOtherSessionsResponse(revoked=revoked)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(
    session_id: int, request: Request, db: DbSession, user: CurrentUser
) -> None:
    await auth_service.revoke_session_by_id(
        db, user.id, session_id, request.state.session_row.id
    )
    await db.commit()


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


@router.get("/email/status", response_model=EmailStatusResponse)
async def email_status(response: Response, db: DbSession) -> EmailStatusResponse:
    response.headers["Cache-Control"] = "private, no-store"
    return EmailStatusResponse(
        verification_required=settings.email_verification_required,
        available=await smtp_settings.mail_available(db),
    )


@router.post("/email/code", response_model=EmailCodeResponse, status_code=202)
async def request_email_code(
    request: Request, response: Response, body: EmailCodeRequest, db: DbSession
) -> EmailCodeResponse:
    if body.purpose == "bind" and request.state.session_user is None:
        raise AppError("AUTH_REQUIRED", "请先登录", 401)
    row = await email_accounts.request_code(
        db,
        email=body.email,
        purpose=body.purpose,
        session_id=request.state.session_row.id,
        ip=_client_ip(request),
    )
    result = EmailCodeResponse.model_validate(
        {
            "challenge_id": row.id,
            "resend_after_seconds": email_accounts.RESEND_SECONDS,
            "expires_at": row.expires_at,
        }
    )
    await db.commit()
    response.headers["Cache-Control"] = "private, no-store"
    return result


@router.get("/email", response_model=VerifiedEmailResponse)
async def verified_email(response: Response, user: CurrentUser) -> VerifiedEmailResponse:
    response.headers["Cache-Control"] = "private, no-store"
    return VerifiedEmailResponse(email=user.email, verified_at=user.email_verified_at)


@router.post("/email/bind", response_model=VerifiedEmailResponse)
async def bind_email(
    request: Request, response: Response, body: EmailBindRequest, db: DbSession, user: CurrentUser
) -> VerifiedEmailResponse:
    row = await email_accounts.verify_code(
        db, body, session_id=request.state.session_row.id, purpose="bind", ip=_client_ip(request)
    )
    user = await email_accounts.bind_email(
        db, actor_id=user.id, row=row, current_password=body.current_password
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        if getattr(getattr(exc.orig, "diag", None), "constraint_name", None) == "users_email_key":
            raise email_accounts.email_conflict() from None
        raise
    return await verified_email(response, user)


@router.post("/email/reset-password", status_code=204)
async def reset_email_password(
    request: Request, response: Response, body: EmailResetRequest, db: DbSession
) -> None:
    row = await email_accounts.verify_code(
        db, body, session_id=request.state.session_row.id, purpose="reset", ip=_client_ip(request)
    )
    await email_accounts.reset_password(db, row=row, new_password=body.new_password)
    await db.commit()
    response.headers["Cache-Control"] = "private, no-store"
    clear_session_cookie(response)
