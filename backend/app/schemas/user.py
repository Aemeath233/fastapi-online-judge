"""用户相关 DTO（API_CONTRACT §3.1）。"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.schemas.common import BigId, UTCDateTime

AvatarColor = Literal["sky", "indigo", "emerald", "amber", "rose", "violet", "slate"]


def _clean_optional_text(value: str | None, *, max_length: int, label: str) -> str | None:
    if value is None:
        return None
    if "\x00" in value:
        raise ValueError(f"{label}不能包含空字符")
    trimmed = value.strip()
    if not trimmed:
        return None
    if len(trimmed) > max_length:
        raise ValueError(f"{label}最多 {max_length} 个字符")
    return trimmed


def _validate_nickname(value: str | None) -> str | None:
    if value is None:
        return None
    if "\x00" in value:
        raise ValueError("昵称不能包含空字符")
    trimmed = value.strip()
    if not trimmed:
        raise ValueError("昵称不能为空")
    if len(trimmed) > 32:
        raise ValueError("昵称最多 32 个字符")
    return trimmed


def _validate_bio(value: str | None) -> str | None:
    return _clean_optional_text(value, max_length=160, label="个人简介")


def _validate_organization(value: str | None) -> str | None:
    return _clean_optional_text(value, max_length=64, label="学校/组织")


def _validate_default_language(value: str | None) -> str | None:
    return _clean_optional_text(value, max_length=32, label="默认语言")


def _validate_website(value: str | None) -> str | None:
    trimmed = _clean_optional_text(value, max_length=200, label="个人主页")
    if trimmed is None:
        return None
    if any(ch.isspace() or ord(ch) < 32 for ch in trimmed):
        raise ValueError("个人主页链接不能包含空白或控制字符")
    parsed = urlsplit(trimmed)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError("个人主页仅支持 http:// 或 https:// 链接")
    return trimmed


class User(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: BigId
    username: str
    nickname: str
    role: Literal["user", "admin"]
    status: Literal["active", "disabled"]
    created_at: UTCDateTime
    bio: str | None = None
    organization: str | None = None
    website: str | None = None
    default_language: str | None = None
    avatar_color: AvatarColor | None = None


class PublicPracticeStats(BaseModel):
    """公开练习统计（P1 先返回零值口径，真实计算随提交/榜单落地）。"""

    practice_solved: int
    practice_submissions: int
    practice_accepted: int
    last_ac_at: UTCDateTime | None


class PublicProfile(BaseModel):
    user: User
    stats: PublicPracticeStats


class MeResponse(BaseModel):
    user: User
    own_stats: PublicPracticeStats


class UpdateMeRequest(BaseModel):
    nickname: Annotated[str | None, Field(default=None), AfterValidator(_validate_nickname)] = None
    bio: Annotated[str | None, Field(default=None), AfterValidator(_validate_bio)] = None
    organization: Annotated[
        str | None, Field(default=None), AfterValidator(_validate_organization)
    ] = None
    website: Annotated[str | None, Field(default=None), AfterValidator(_validate_website)] = None
    default_language: Annotated[
        str | None, Field(default=None), AfterValidator(_validate_default_language)
    ] = None
    avatar_color: AvatarColor | None = None


class SolvedProblemItem(BaseModel):
    id: BigId
    slug: str
    title: str
    first_ac_at: UTCDateTime


class SolvedProblemsResponse(BaseModel):
    items: list[SolvedProblemItem]
    total: int


class SubmissionActivityDay(BaseModel):
    date: date
    submissions: int


class SubmissionActivityResponse(BaseModel):
    start_date: date
    end_date: date
    days: list[SubmissionActivityDay]
