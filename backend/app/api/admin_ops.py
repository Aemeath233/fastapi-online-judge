"""P6 管理运维接口：概览诊断、审计、批量重判与榜单重建。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Query, Request

from app.api.deps import AdminUser, DbSession
from app.core.errors import AppError
from app.schemas.common import Page, parse_positive_big_id
from app.schemas.ops import (
    AdminOverview,
    AuditLogItem,
    BatchRejudgeRequest,
    BatchRejudgeResponse,
    JudgeRunItem,
    RebuildResponse,
)
from app.services import ops
from app.services.submission_service import validate_idempotency_key

router = APIRouter(prefix="/admin", tags=["admin-ops"])


@router.get("/overview", response_model=AdminOverview)
async def get_overview(db: DbSession, _: AdminUser) -> AdminOverview:
    return await ops.overview(db)


@router.get("/audit-logs", response_model=Page[AuditLogItem])
async def list_audit_logs(
    db: DbSession,
    _: AdminUser,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    action: Annotated[str | None, Query(max_length=64)] = None,
    actor_id: Annotated[str | None, Query(max_length=20)] = None,
    object_type: Annotated[str | None, Query(max_length=32)] = None,
    object_id: Annotated[str | None, Query(max_length=64)] = None,
    since: Annotated[datetime | None, Query()] = None,
    until: Annotated[datetime | None, Query()] = None,
) -> Page[AuditLogItem]:
    actor = None
    if actor_id:
        try:
            actor = parse_positive_big_id(actor_id)
        except ValueError:
            raise AppError("VALIDATION_ERROR", "actor_id 格式无效", 422) from None
    items, total = await ops.list_audit_logs(
        db,
        page=page,
        page_size=page_size,
        action=action,
        actor_id=actor,
        object_type=object_type,
        object_id=object_id,
        since=since,
        until=until,
    )
    return Page(items=items, page=page, page_size=page_size, total=total)


@router.get("/judge-runs", response_model=Page[JudgeRunItem])
async def list_judge_runs(
    db: DbSession,
    _: AdminUser,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    state: Annotated[Literal["QUEUED", "COMPILING", "RUNNING", "FINISHED"] | None, Query()] = None,
    verdict: Annotated[
        Literal["AC", "WA", "CE", "TLE", "MLE", "OLE", "RE", "SE"] | None, Query()
    ] = None,
    submission_id: Annotated[str | None, Query(max_length=20)] = None,
    contest_id: Annotated[str | None, Query(max_length=20)] = None,
) -> Page[JudgeRunItem]:
    def _int(value: str | None, field: str) -> int | None:
        if not value:
            return None
        try:
            return parse_positive_big_id(value)
        except ValueError:
            raise AppError("VALIDATION_ERROR", f"{field} 格式无效", 422) from None

    items, total = await ops.list_judge_runs(
        db,
        page=page,
        page_size=page_size,
        state=state,
        verdict=verdict,
        submission_id=_int(submission_id, "submission_id"),
        contest_id=_int(contest_id, "contest_id"),
    )
    return Page(items=items, page=page, page_size=page_size, total=total)


@router.post("/rejudge-batches", response_model=BatchRejudgeResponse)
async def create_rejudge_batch(
    body: BatchRejudgeRequest,
    request: Request,
    db: DbSession,
    admin: AdminUser,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> BatchRejudgeResponse:
    key = validate_idempotency_key(idempotency_key)
    return await ops.batch_rejudge(
        db,
        admin,
        submission_ids=body.submission_ids,
        reason=body.reason,
        idempotency_key=key,
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/rejudge-batches/{batch_id}", response_model=BatchRejudgeResponse)
async def get_rejudge_batch(batch_id: str, db: DbSession, _: AdminUser) -> BatchRejudgeResponse:
    try:
        bid = parse_positive_big_id(batch_id)
    except ValueError:
        raise AppError("NOT_FOUND", "批量重判任务不存在", 404) from None
    return await ops.get_batch(db, bid)


@router.post("/rankings/practice/rebuild", response_model=RebuildResponse)
async def rebuild_practice(request: Request, db: DbSession, admin: AdminUser) -> RebuildResponse:
    return await ops.rebuild_practice(
        db, actor_id=admin.id, request_id=getattr(request.state, "request_id", None)
    )


@router.post("/contests/{contest_id}/standings/rebuild", response_model=RebuildResponse)
async def rebuild_contest_standings(
    contest_id: str, request: Request, db: DbSession, admin: AdminUser
) -> RebuildResponse:
    try:
        cid = parse_positive_big_id(contest_id)
    except ValueError:
        raise AppError("NOT_FOUND", "比赛不存在", 404) from None
    return await ops.rebuild_contest(
        db, contest_id=cid, actor_id=admin.id, request_id=getattr(request.state, "request_id", None)
    )


__all__ = ["router"]
