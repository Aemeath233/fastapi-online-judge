"""认证相关请求/响应 DTO（API_CONTRACT §3.2）。"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import UTCDateTime
from app.schemas.user import User

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


class CsrfResponse(BaseModel):
    csrf_token: str
    expires_at: UTCDateTime


class RegisterRequest(BaseModel):
    username: str = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    password: str = Field(min_length=8, max_length=128)
    nickname: str | None = Field(default=None, min_length=1, max_length=32)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=128)


class UserEnvelope(BaseModel):
    user: User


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
