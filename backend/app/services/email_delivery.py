"""Deliver queued mail outside the request and across API process restarts."""

from __future__ import annotations

import asyncio
import hmac
import ipaddress
import smtplib
import socket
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
from app.services.smtp_settings import SmtpConfig, effective_config

logger = get_logger("app.email")
_MAX_SEND_ATTEMPTS = 3
_RETRY_SECONDS = 45
_SUBJECTS = {
    "register": "FastAPI OJ 注册验证码",
    "bind": "FastAPI OJ 邮箱绑定验证码",
    "reset": "FastAPI OJ 密码找回验证码",
}


def _is_public(value: str) -> bool:
    address = ipaddress.ip_address(value)
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return address.is_global and not address.is_multicast and not address.is_reserved


def _open_public_socket(host: str, port: int, timeout: float) -> socket.socket:
    # Dial the byte-for-byte DNS answers we checked. The original hostname is
    # still used by TLS for SNI and certificate validation.
    addresses = socket.getaddrinfo(host + ".", port, type=socket.SOCK_STREAM)
    if not addresses or any(not _is_public(str(addr[0])) for *_, addr in addresses):
        raise ValueError("SMTP host must resolve to public addresses")
    deadline = time.monotonic() + timeout
    for index, (family, kind, proto, _, address) in enumerate(addresses):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        conn = socket.socket(family, kind, proto)
        try:
            conn.settimeout(remaining / (len(addresses) - index))
            conn.connect(address)
            conn.settimeout(timeout)
        except OSError:
            conn.close()
        else:
            return conn
    raise OSError("Could not connect to the SMTP server")


class _PublicSmtp(smtplib.SMTP):
    def _get_socket(self, host: str, port: int, timeout: float) -> socket.socket:
        return _open_public_socket(host, port, timeout)


class _PublicSmtpSsl(smtplib.SMTP_SSL):
    def _get_socket(self, host: str, port: int, timeout: float) -> socket.socket:
        raw = _open_public_socket(host, port, timeout)
        try:
            return self.context.wrap_socket(raw, server_hostname=host)
        except BaseException:
            raw.close()
            raise


def send_mail(config: SmtpConfig, recipient: str, subject: str, body: str) -> None:
    message = EmailMessage()
    message["From"] = config.sender
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    tls = ssl.create_default_context()
    connection: smtplib.SMTP
    if config.security == "tls":
        ssl_client = _PublicSmtpSsl if config.managed else smtplib.SMTP_SSL
        connection = ssl_client(config.host, config.port, context=tls, timeout=6)
    else:
        client = _PublicSmtp if config.managed else smtplib.SMTP
        connection = client(config.host, config.port, timeout=6)
    try:
        if config.security == "starttls":
            connection.starttls(context=tls)
        if config.username:
            connection.login(config.username, config.password.get_secret_value())
        connection.send_message(message)
    finally:
        connection.close()


def send_code(config: SmtpConfig, email: str, purpose: str, code: str) -> None:
    send_mail(
        config,
        email,
        _SUBJECTS[purpose],
        f"你的验证码是 {code}。\n请回到发起请求的页面输入，10 分钟内有效。\n"
        "如果不是你发起的请求，请忽略本邮件。",
    )


async def deliver_one() -> bool:
    # The next eligible timestamp doubles as a short lease. No transaction or
    # database lock is held while waiting for the SMTP server.
    async with session_scope() as db:
        config = await effective_config(db)
        if config is None or not config.configured or not get_settings().email_key_ready:
            return False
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
        await asyncio.to_thread(send_code, config, email, purpose, code)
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
