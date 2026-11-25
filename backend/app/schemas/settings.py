"""Administrator SMTP settings. Credentials appear only on the write request."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from app.schemas.auth import EmailAddress

SmtpSecurity = Literal["starttls", "tls", "plain"]


class SmtpSettingsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    host: str = Field(min_length=1, max_length=253, pattern=r"^[A-Za-z0-9.-]+$")
    port: Literal[465, 587, 2525]
    security: Literal["starttls", "tls"]
    username: str = Field(default="", max_length=254, pattern=r"^[^\x00-\x1f\x7f]*$")
    sender: EmailAddress
    password: SecretStr | None = Field(default=None, min_length=1, max_length=512)

    @field_validator("host")
    @classmethod
    def normalize_host(cls, value: str) -> str:
        value = value.lower().removesuffix(".")
        if "." not in value or any(
            not label or len(label) > 63 or label.startswith("-") or label.endswith("-")
            for label in value.split(".")
        ):
            raise ValueError("请填写 SMTP 服务器的公网域名")
        return value


class SmtpSettingsResponse(BaseModel):
    source: Literal["environment", "database"]
    host: str
    port: int
    security: SmtpSecurity
    username: str
    sender: str
    password_set: bool
    key_ready: bool
    verification_required: bool
    configured: bool


class SmtpTestRequest(BaseModel):
    recipient: EmailAddress
