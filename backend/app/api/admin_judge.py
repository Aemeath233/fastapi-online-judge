"""管理端判题接口：单次重判与沙箱健康（API_CONTRACT §10.3/§11；P3 追加）。"""

from __future__ import annotations

import time
from typing import Annotated

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel

from app.api.deps import AdminUser, DbSession
from app.core.errors import AppError
from app.judge.client import create_client
from app.schemas.common import parse_positive_big_id
from app.schemas.contest import SystemErrorAckRequest, SystemErrorAckResponse
from app.schemas.submission import JudgeHealth, RejudgeAccepted
from app.services import submission_service
from app.services.submission_service import validate_idempotency_key

router = APIRouter(prefix="/admin", tags=["admin-judge"])


class RejudgeRequest(BaseModel):
    reason: str | None = None


@router.post(
    "/submissions/{submission_id}/rejudge", response_model=RejudgeAccepted, status_code=202
)
async def rejudge_submission(
    submission_id: str,
    request: Request,
    db: DbSession,
    admin: AdminUser,
    body: RejudgeRequest | None = None,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> RejudgeAccepted:
    key = validate_idempotency_key(idempotency_key)
    reason = body.reason if body else None
    if reason is not None and not 1 <= len(reason) <= 200:
        raise AppError("VALIDATION_ERROR", "重判原因长度必须为 1–200 字符", 422)
    try:
        sid = parse_positive_big_id(submission_id)
    except ValueError:
        raise AppError("NOT_FOUND", "提交不存在", 404) from None
    return await submission_service.rejudge(
        db,
        admin,
        submission_id=sid,
        idempotency_key=key,
        reason=reason,
        request_id=getattr(request.state, "request_id", None),
    )


@router.post(
    "/judge-runs/{run_id}/acknowledge-system-error",
    response_model=SystemErrorAckResponse,
)
async def acknowledge_system_error(
    run_id: str,
    body: SystemErrorAckRequest,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> SystemErrorAckResponse:
    try:
        rid = parse_positive_big_id(run_id)
    except ValueError:
        raise AppError("NOT_FOUND", "评测运行不存在", 404) from None
    return await submission_service.acknowledge_system_error(
        db,
        admin,
        run_id=rid,
        reason=body.reason,
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/judge-health", response_model=JudgeHealth)
async def judge_health() -> JudgeHealth:
    from datetime import UTC, datetime

    started = time.perf_counter()
    checked_at = datetime.now(UTC)
    try:
        async with create_client() as client:
            version = await client.version()
    except Exception as exc:
        return JudgeHealth(
            status="unavailable",
            version=None,
            latency_ms=int((time.perf_counter() - started) * 1000),
            checked_at=checked_at,
            error=str(exc)[:200],
        )
    return JudgeHealth(
        status="ok",
        version=version,
        latency_ms=int((time.perf_counter() - started) * 1000),
        checked_at=checked_at,
        error=None,
    )
