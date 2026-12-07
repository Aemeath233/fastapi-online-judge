"""认证相关请求/响应 DTO（API_CONTRACT §3.2）。"""

from __future__ import annotations

import re
from typing import Annotated, Literal
from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from pydantic import AfterValidator, BaseModel, Field

from app.schemas.common import BigId, UTCDateTime
from app.schemas.user import User

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


def normalize_email(value: str) -> str:
    try:
        email = validate_email(value.strip(), check_deliverability=False, allow_smtputf8=False)
    except EmailNotValidError:
        raise ValueError("邮箱格式无效") from None
    assert email.ascii_email is not None
    return email.ascii_email.lower()


EmailAddress = Annotated[
    str,
    Field(max_length=254, json_schema_extra={"format": "email"}),
    AfterValidator(normalize_email),
]
EmailPurpose = Literal["register", "bind", "reset"]
EmailCode = Annotated[str, Field(pattern=r"^[0-9]{8}$")]


class CsrfResponse(BaseModel):
    csrf_token: str
    expires_at: UTCDateTime
    user_id: BigId | None
    session_binding: str


class RegisterRequest(BaseModel):
    username: str = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    password: str = Field(min_length=8, max_length=128)
    nickname: str | None = Field(default=None, min_length=1, max_length=32)
    email: EmailAddress | None = None
    challenge_id: UUID | None = None
    code: EmailCode | None = None


class EmailStatusResponse(BaseModel):
    verification_required: bool
    available: bool


class EmailCodeRequest(BaseModel):
    email: EmailAddress
    purpose: EmailPurpose


class EmailCodeResponse(BaseModel):
    challenge_id: UUID
    resend_after_seconds: int
    expires_at: UTCDateTime


class EmailVerification(BaseModel):
    email: EmailAddress
    challenge_id: UUID
    code: EmailCode


class EmailBindRequest(EmailVerification):
    current_password: str = Field(min_length=1, max_length=128)


class EmailResetRequest(EmailVerification):
    new_password: str = Field(min_length=8, max_length=128)


class VerifiedEmailResponse(BaseModel):
    email: str | None
    verified_at: UTCDateTime | None


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=128)


class UserEnvelope(BaseModel):
    user: User
    session_binding: str


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class ResetPasswordCompleteRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)


class AdminResetCredentialsResponse(BaseModel):
    """管理员发放的一次性重置令牌（原样展示一次）。"""

    token: str
    expires_at: UTCDateTime


class AdminUserActionResponse(BaseModel):
    user_id: str
    status: Literal["active", "disabled"]


class ActiveSessionItem(BaseModel):
    id: BigId
    created_at: UTCDateTime
    last_seen_at: UTCDateTime
    expires_at: UTCDateTime
    is_current: bool


class ActiveSessionsResponse(BaseModel):
    items: list[ActiveSessionItem]
    total: int


class RevokeOtherSessionsResponse(BaseModel):
    revoked: int
