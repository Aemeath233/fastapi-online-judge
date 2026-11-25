"""Deliver queued mail outside the request and across API process restarts."""

from __future__ import annotations

import asyncio
import hmac
import smtplib
import ssl
import time
from datetime import timedelta
from email.message import EmailMessage

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.logging import get_logger
from app.models.user import EmailChallenge
from app.services.email_accounts import (
    MAX_FAILURES,
    clock_time,
    code_mac,
    delivery_code,
    recovery_matches,
    recovery_user,
)

logger = get_logger("app.email")
_MAX_SEND_ATTEMPTS = 3
_RETRY_SECONDS = 45
_SUBJECTS = {
    "register": "FastAPI OJ 注册验证码",
    "bind": "FastAPI OJ 邮箱绑定验证码",
    "reset": "FastAPI OJ 密码找回验证码",
}


def send_code(email: str, purpose: str, code: str) -> None:
    settings = get_settings()
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = email
    message["Subject"] = _SUBJECTS[purpose]
    message.set_content(
        f"你的验证码是 {code}。\n请回到发起请求的页面输入，10 分钟内有效。\n"
        "如果不是你发起的请求，请忽略本邮件。"
    )
    tls = ssl.create_default_context()
    connection: smtplib.SMTP
    if settings.smtp_security == "tls":
        connection = smtplib.SMTP_SSL(
            settings.smtp_host, settings.smtp_port, context=tls, timeout=6
        )
    else:
        connection = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=6)
    with connection as smtp:
        if settings.smtp_security == "starttls":
            smtp.starttls(context=tls)
        if settings.smtp_username:
            smtp.login(settings.smtp_username, settings.smtp_password.get_secret_value())
        smtp.send_message(message)


async def deliver_one() -> bool:
    # The next eligible timestamp doubles as a short lease. No transaction or
    # database lock is held while waiting for the SMTP server.
    async with session_scope() as db:
        row = await db.scalar(
            select(EmailChallenge)
            .where(
                EmailChallenge.send_after <= func.clock_timestamp(),
                EmailChallenge.expires_at > func.clock_timestamp(),
                EmailChallenge.used_at.is_(None),
                EmailChallenge.failures < MAX_FAILURES,
                EmailChallenge.send_attempts < _MAX_SEND_ATTEMPTS,
            )
            .order_by(EmailChallenge.send_after, EmailChallenge.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if row is None:
            return False
        code = delivery_code(row.id)
        if not hmac.compare_digest(row.code_mac, code_mac(row.id, code)) or (
            row.purpose == "reset" and not recovery_matches(row, await recovery_user(db, row.email))
        ):
            row.send_after = None
            return True
        row.send_attempts += 1
        attempt = row.send_attempts
        row.send_after = await clock_time(db) + timedelta(seconds=_RETRY_SECONDS)
        challenge_id, email, purpose = row.id, row.email, row.purpose

    try:
        await asyncio.to_thread(send_code, email, purpose, code)
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        # SMTP errors can contain both the address and message body.
        logger.warning(
            "email_delivery_failed", purpose=purpose, attempt=attempt, error_type=type(exc).__name__
        )
    else:
        async with session_scope() as db:
            await db.execute(
                update(EmailChallenge)
                .where(EmailChallenge.id == challenge_id, EmailChallenge.send_attempts == attempt)
                .values(send_after=None)
            )
    return True


async def run_delivery() -> None:
    next_cleanup = time.monotonic()
    while True:
        try:
            if time.monotonic() >= next_cleanup:
                async with session_scope() as db:
                    await db.execute(
                        delete(EmailChallenge).where(
                            EmailChallenge.expires_at < func.clock_timestamp() - timedelta(days=1)
                        )
                    )
                next_cleanup = time.monotonic() + 3600
            if await deliver_one():
                continue
        except SQLAlchemyError as exc:
            logger.warning("email_queue_unavailable", error_type=type(exc).__name__)
        await asyncio.sleep(1)
