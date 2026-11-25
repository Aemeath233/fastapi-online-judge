"""Resolve SMTP configuration shared by all API processes."""

from __future__ import annotations

import base64
import hmac
import json
from dataclasses import dataclass

from cryptography.fernet import Fernet, InvalidToken
from pydantic import SecretStr, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.models.settings import SmtpSettings
from app.schemas.settings import SmtpSecurity, SmtpSettingsRequest, SmtpSettingsResponse

_SETTINGS_ID = 1


@dataclass(frozen=True)
class SmtpConfig:
    host: str
    port: int
    security: SmtpSecurity
    username: str
    sender: str
    password: SecretStr
    managed: bool = False

    @property
    def configured(self) -> bool:
        password_set = bool(self.password.get_secret_value())
        return (
            bool(self.host and self.sender)
            and bool(self.username) == password_set
            and (self.security != "plain" or not (get_settings().is_prod or password_set))
        )


def _environment_config() -> SmtpConfig:
    settings = get_settings()
    return SmtpConfig(
        settings.smtp_host,
        settings.smtp_port,
        settings.smtp_security,
        settings.smtp_username,
        settings.smtp_from,
        settings.smtp_password,
    )


def _cipher() -> Fernet | None:
    secret = get_settings().email_code_secret.get_secret_value()
    if len(secret) < 32:
        return None
    key = hmac.digest(secret.encode(), b"fastapi-oj:smtp-settings:v1", "sha256")
    return Fernet(base64.urlsafe_b64encode(key))


def _decode(row: SmtpSettings, cipher: Fernet | None) -> SmtpConfig | None:
    if cipher is None:
        return None
    try:
        value = SmtpSettingsRequest.model_validate_json(cipher.decrypt(row.encrypted_config))
    except (InvalidToken, ValidationError):
        return None
    return SmtpConfig(
        value.host,
        value.port,
        value.security,
        value.username,
        value.sender,
        value.password or SecretStr(""),
        managed=True,
    )


async def effective_config(db: AsyncSession) -> SmtpConfig | None:
    row = await db.get(SmtpSettings, _SETTINGS_ID)
    return _decode(row, _cipher()) if row is not None else _environment_config()


async def mail_available(db: AsyncSession) -> bool:
    settings = get_settings()
    if not settings.email_verification_required or not settings.email_key_ready:
        return False
    value = await effective_config(db)
    return value is not None and value.configured


async def read_settings(db: AsyncSession) -> SmtpSettingsResponse:
    row = await db.get(SmtpSettings, _SETTINGS_ID)
    value = _decode(row, _cipher()) if row is not None else _environment_config()
    settings = get_settings()
    return SmtpSettingsResponse(
        source="database" if row is not None else "environment",
        host=value.host if value else "",
        port=value.port if value else 587,
        security=value.security if value else "starttls",
        username=value.username if value else "",
        sender=value.sender if value else "",
        password_set=bool(value and value.password.get_secret_value()),
        key_ready=settings.email_key_ready,
        verification_required=settings.email_verification_required,
        configured=bool(value and value.configured),
    )


async def save_settings(db: AsyncSession, body: SmtpSettingsRequest) -> None:
    cipher = _cipher()
    if cipher is None:
        raise AppError("SERVICE_UNAVAILABLE", "请先在部署环境配置验证码密钥", 503)
    # Serialize the first insert as well as edits that keep an existing password.
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended("smtp-settings", 1))))
    row = await db.get(SmtpSettings, _SETTINGS_ID, populate_existing=True)
    old = _decode(row, cipher) if row is not None else _environment_config()
    password = body.password
    if (
        body.username
        and password is None
        and old
        and (body.host, body.port, body.security, body.username)
        == (old.host, old.port, old.security, old.username)
    ):
        password = old.password if old.password.get_secret_value() else None
    if bool(body.username) != bool(password):
        raise AppError("VALIDATION_ERROR", "请同时填写 SMTP 用户名和授权码", 422)
    payload = body.model_dump(exclude={"password"})
    payload["password"] = password.get_secret_value() if password else None
    encoded = cipher.encrypt(json.dumps(payload).encode())
    if row is None:
        db.add(SmtpSettings(id=_SETTINGS_ID, encrypted_config=encoded))
    else:
        row.encrypted_config = encoded
