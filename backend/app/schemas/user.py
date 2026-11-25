"""用户相关 DTO（API_CONTRACT §3.1）。"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import BigId, UTCDateTime


class User(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: BigId
    username: str
    nickname: str
    role: Literal["user", "admin"]
    status: Literal["active", "disabled"]
    created_at: UTCDateTime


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
    nickname: str | None = Field(default=None, min_length=1, max_length=32)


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
