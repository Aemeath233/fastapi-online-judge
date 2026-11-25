"""Mailbox proof bound to the browser session, address, and intended operation."""

from __future__ import annotations

import hmac
import math
from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.ratelimit import enforce_rate_limit
from app.core.security import token_digest, verify_password
from app.models.user import EmailChallenge, User, UserSession
from app.schemas.auth import EmailPurpose, EmailVerification
from app.services import auth_service, smtp_settings

CODE_TTL = timedelta(minutes=10)
RESEND_SECONDS = 60
MAX_FAILURES = 5


async def require_mail(db: AsyncSession) -> None:
    if not await smtp_settings.mail_available(db):
        raise AppError("SERVICE_UNAVAILABLE", "邮件服务暂不可用，请稍后再试", 503)


def _mac(label: str, value: str) -> bytes:
    key = get_settings().email_code_secret.get_secret_value().encode()
    return hmac.digest(key, f"{label}:{value}".encode(), "sha256")


def delivery_code(challenge_id: str) -> str:
    # A random UUID gives each message an independent code that can be
    # rederived for delivery retries without persisting the plaintext.
    number = int.from_bytes(_mac("email-code", challenge_id), "big") % 100_000_000
    return f"{number:08d}"


def code_mac(challenge_id: str, code: str) -> str:
    return _mac("email-proof", f"{challenge_id}:{code}").hex()


async def clock_time(db: AsyncSession) -> datetime:
    return (await db.execute(select(func.clock_timestamp()))).scalar_one()


def _password_stamp(user: User) -> str:
    return token_digest(f"{user.id}:{user.password_hash}")


async def recovery_user(db: AsyncSession, email: str, *, lock: bool = False) -> User | None:
    stmt = select(User).where(
        User.email == email, User.email_verified_at.is_not(None), User.status == "active"
    )
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return (await db.execute(stmt)).scalar_one_or_none()


def recovery_matches(row: EmailChallenge, user: User | None) -> bool:
    return user is not None and row.reset_stamp == _password_stamp(user)


def _rate_error(seconds: int) -> AppError:
    return AppError(
        "RATE_LIMITED",
        "验证码请求过于频繁，请稍后再试",
        429,
        details={"retry_after": seconds},
        headers={"Retry-After": str(seconds)},
    )


async def request_code(
    db: AsyncSession, *, email: str, purpose: EmailPurpose, session_id: int, ip: str
) -> EmailChallenge:
    await require_mail(db)
    await enforce_rate_limit(f"email-send-ip:{ip}", 15, 3600, fail_closed=True)
    await enforce_rate_limit("email-send-site", 300, 3600, fail_closed=True)
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended("mail:" + email, 1))))
    now = await clock_time(db)
    recent = (
        await db.scalars(
            select(EmailChallenge.created_at)
            .where(
                EmailChallenge.email == email,
                EmailChallenge.created_at > now - timedelta(hours=1),
            )
            .order_by(EmailChallenge.created_at.desc())
            .limit(5)
        )
    ).all()
    if recent:
        cooldown = RESEND_SECONDS - (now - recent[0]).total_seconds()
        if cooldown > 0:
            raise _rate_error(math.ceil(cooldown))
    if len(recent) == 5:
        raise _rate_error(max(1, math.ceil(3600 - (now - recent[-1]).total_seconds())))

    owner = await recovery_user(db, email) if purpose == "reset" else None
    challenge_id = str(uuid4())
    await db.execute(
        update(EmailChallenge)
        .where(
            EmailChallenge.email == email,
            EmailChallenge.purpose == purpose,
            EmailChallenge.session_id == session_id,
            EmailChallenge.used_at.is_(None),
            EmailChallenge.expires_at > now,
        )
        .values(used_at=now, send_after=None)
    )
    row = EmailChallenge(
        id=challenge_id,
        email=email,
        purpose=purpose,
        session_id=session_id,
        code_mac=code_mac(challenge_id, delivery_code(challenge_id)),
        reset_stamp=_password_stamp(owner) if owner is not None else None,
        created_at=now,
        expires_at=now + CODE_TTL,
        send_after=now,
    )
    db.add(row)
    await db.flush()
    return row


def invalid_code() -> AppError:
    return AppError(
        "VALIDATION_ERROR",
        "验证码无效或已过期，请检查后重试",
        422,
        details={"fields": [{"field": "body.code", "message": "无效或已过期"}]},
    )


async def verify_code(
    db: AsyncSession, proof: EmailVerification, *, session_id: int, purpose: EmailPurpose, ip: str
) -> EmailChallenge:
    await require_mail(db)
    await enforce_rate_limit(f"email-verify-ip:{ip}", 30, 60, fail_closed=True)
    row = await db.get(
        EmailChallenge, str(proof.challenge_id), with_for_update=True, populate_existing=True
    )
    now = await clock_time(db)
    if (
        row is None
        or row.email != proof.email
        or row.session_id != session_id
        or row.purpose != purpose
        or row.used_at is not None
        or row.expires_at <= now
        or row.failures >= MAX_FAILURES
    ):
        raise invalid_code()
    if not hmac.compare_digest(row.code_mac, code_mac(row.id, proof.code)):
        row.failures += 1
        await db.commit()
        raise invalid_code()
    return row


async def bind_email(
    db: AsyncSession, *, actor_id: int, row: EmailChallenge, current_password: str
) -> User:
    user = await db.get(User, actor_id, with_for_update=True, populate_existing=True)
    session = await db.scalar(
        select(UserSession.id)
        .where(
            UserSession.id == row.session_id,
            UserSession.user_id == actor_id,
            UserSession.expires_at > func.clock_timestamp(),
        )
        .with_for_update()
    )
    if user is None or user.status != "active" or session is None:
        raise AppError("SESSION_EXPIRED", "会话已过期或已撤销，请重新登录", 401)
    if not verify_password(user.password_hash, current_password):
        row.failures += 1
        await db.commit()
        raise AppError("INVALID_CREDENTIALS", "当前密码不正确", 401)
    if user.email is not None:
        raise AppError("CONFLICT", "当前账号已绑定邮箱", 409)
    now = await clock_time(db)
    if row.expires_at <= now:
        raise invalid_code()
    user.email = row.email
    user.email_verified_at = now
    row.used_at = now
    return user


async def reset_password(db: AsyncSession, *, row: EmailChallenge, new_password: str) -> None:
    user = await recovery_user(db, row.email, lock=True)
    now = await clock_time(db)
    if user is None or not recovery_matches(row, user) or row.expires_at <= now:
        raise invalid_code()
    row.used_at = now
    await auth_service.set_password(db, user, new_password)
    await auth_service.revoke_all_sessions(db, user.id)


def email_conflict() -> AppError:
    return AppError("CONFLICT", "此邮箱已绑定账号，可使用邮箱找回密码", 409)
