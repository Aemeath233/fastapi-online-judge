"""管理端比赛接口（API_CONTRACT §7.4，P5）。"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from sqlalchemy import func, select

from app.api.deps import AdminUser, DbSession
from app.models import Contest
from app.schemas.common import Page
from app.schemas.contest import (
    AdminContestDetail,
    AdminContestSummary,
    ContestCreateRequest,
    ContestUpdateRequest,
)
from app.services import contest_service, contest_standings, language_service

router = APIRouter(prefix="/admin", tags=["admin-contests"])


async def _now(db: DbSession):
    return (await db.execute(select(func.clock_timestamp()))).scalar_one()


async def _load(db: DbSession, contest_id: str) -> Contest:
    return await contest_service._get_contest(db, contest_id)


async def _detail(db: DbSession, contest: Contest) -> AdminContestDetail:
    return await contest_service.admin_contest_detail(db, contest, await _now(db))


@router.post("/contests", response_model=AdminContestDetail, status_code=201)
async def admin_create_contest(
    request: Request, body: ContestCreateRequest, db: DbSession, user: AdminUser
) -> AdminContestDetail:
    contest = await contest_service.create_contest(
        db,
        body=body,
        actor_id=user.id,
        request_id=getattr(request.state, "request_id", None),
    )
    await db.commit()
    return await _detail(db, contest)


@router.get("/contests", response_model=Page[AdminContestSummary])
async def admin_list_contests(
    db: DbSession,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    status_: Annotated[
        Literal["draft", "published", "cancelled"] | None, Query(alias="status")
    ] = None,
) -> Page[AdminContestSummary]:
    stmt = select(Contest)
    if status_ is not None:
        stmt = stmt.where(Contest.status == status_)
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (
        (
            await db.execute(
                stmt.order_by(Contest.id.desc()).offset((page - 1) * page_size).limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    now = await _now(db)
    enabled_languages = await language_service.enabled_keys(db)
    return Page(
        items=[
            await contest_service.admin_contest_summary(db, c, now, enabled_languages) for c in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/contests/{contest_id}", response_model=AdminContestDetail)
async def admin_get_contest(contest_id: str, db: DbSession) -> AdminContestDetail:
    return await _detail(db, await _load(db, contest_id))


@router.patch("/contests/{contest_id}", response_model=AdminContestDetail)
async def admin_update_contest(
    request: Request,
    contest_id: str,
    body: ContestUpdateRequest,
    db: DbSession,
    user: AdminUser,
) -> AdminContestDetail:
    contest = await _load(db, contest_id)
    contest = await contest_service.update_contest(
        db,
        contest=contest,
        body=body,
        actor_id=user.id,
        request_id=getattr(request.state, "request_id", None),
    )
    await db.commit()
    return await _detail(db, contest)


@router.post("/contests/{contest_id}/publish", response_model=AdminContestDetail)
async def admin_publish_contest(
    request: Request, contest_id: str, db: DbSession, user: AdminUser
) -> AdminContestDetail:
    contest = await _load(db, contest_id)
    contest = await contest_service.publish_contest(
        db,
        contest=contest,
        actor_id=user.id,
        request_id=getattr(request.state, "request_id", None),
    )
    await db.commit()
    return await _detail(db, contest)


@router.post("/contests/{contest_id}/cancel", response_model=AdminContestDetail)
async def admin_cancel_contest(
    request: Request, contest_id: str, db: DbSession, user: AdminUser
) -> AdminContestDetail:
    contest = await _load(db, contest_id)
    contest = await contest_service.cancel_contest(
        db,
        contest=contest,
        actor_id=user.id,
        request_id=getattr(request.state, "request_id", None),
    )
    await db.commit()
    await contest_standings.invalidate_contest_standings(contest.id)
    return await _detail(db, contest)


__all__ = ["router"]
