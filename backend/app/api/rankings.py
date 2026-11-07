"""练习排行榜接口（API_CONTRACT §8）。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import DbSession
from app.schemas.rankings import PracticeRankingResponse
from app.services import rankings

router = APIRouter(prefix="/rankings", tags=["rankings"])


@router.get("/practice", response_model=PracticeRankingResponse)
async def practice_rankings(
    db: DbSession,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    include_zero: bool = True,
) -> PracticeRankingResponse:
    return await rankings.get_practice_rankings(
        db, page=page, page_size=page_size, include_zero=include_zero
    )
