"""密码哈希与高熵令牌工具。

- 密码：Argon2id，参数取 OWASP 基线（m=19456 KiB, t=2, p=1），
  按服务器负载标定见 docs/IMPLEMENTATION_STATUS.md。
- 会话/重置令牌：256 bit 随机值，Cookie 存原文，数据库只存 SHA-256 摘要。
"""

from __future__ import annotations

import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import (
    InvalidHashError,
    VerificationError,
    VerifyMismatchError,
)

_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
# 启动时生成一次假哈希，用于平滑“用户不存在”分支的登录时序
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def dummy_hash() -> str:
    return _DUMMY_HASH


PASSWORD_MIN_LENGTH = 8


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(password_hash)
    except (InvalidHashError, VerificationError):
        return True


def generate_token() -> str:
    """256 bit 随机令牌（URL 安全）。"""
    return secrets.token_urlsafe(32)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
