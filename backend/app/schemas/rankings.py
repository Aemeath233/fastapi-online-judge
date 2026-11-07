"""练习排行榜 DTO（API_CONTRACT §8）。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from app.schemas.common import BigId, UTCDateTime


class RankingUser(BaseModel):
    id: BigId
    username: str
    nickname: str


class PracticeRankingEntry(BaseModel):
    rank: int
    user: RankingUser
    solved: int
    last_ac_at: UTCDateTime | None
    practice_submissions: int
    practice_accepted: int


class PracticeRankingResponse(BaseModel):
    items: list[PracticeRankingEntry]
    page: int
    page_size: int
    total: int
    generated_at: UTCDateTime
    rule_version: Literal["practice-v1"] = "practice-v1"
    cache_hit: bool
