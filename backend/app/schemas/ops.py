"""P6 运维 DTO：概览、审计、评测运行、批量重判与榜单重建。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import BigId, UTCDateTime


class OverviewQueue(BaseModel):
    pending_runs: int
    queued_runs: int
    running_runs: int
    retrying_runs: int
    unpublished_outbox: int
    oldest_queued_seconds: int | None
    unacknowledged_system_errors: int


class RecentSystemError(BaseModel):
    run_id: BigId
    submission_id: BigId
    internal_error_code: str | None
    finished_at: UTCDateTime | None


class JudgeProbe(BaseModel):
    status: Literal["ok", "unavailable"]
    version: str | None
    latency_ms: int | None
    error: str | None


class AdminOverview(BaseModel):
    generated_at: UTCDateTime
    queue: OverviewQueue
    recent_system_errors: list[RecentSystemError]
    judge: JudgeProbe


class AuditLogItem(BaseModel):
    id: BigId
    actor_id: BigId | None
    actor_username: str | None
    action: str
    object_type: str
    object_id: str
    reason: str | None
    request_id: str | None
    summary: str
    created_at: UTCDateTime


class JudgeRunItem(BaseModel):
    id: BigId
    submission_id: BigId
    contest_id: BigId | None
    user_id: BigId
    problem_id: BigId
    generation: int
    state: str
    verdict: str | None
    attempt_count: int
    internal_error_code: str | None
    queued_at: UTCDateTime | None
    started_at: UTCDateTime | None
    finished_at: UTCDateTime | None
    heartbeat_at: UTCDateTime | None
    lease_expires_at: UTCDateTime | None
    se_acknowledged_at: UTCDateTime | None


class BatchRejudgeRequest(BaseModel):
    submission_ids: list[str] = Field(min_length=1, max_length=200)
    reason: str | None = Field(default=None, max_length=200)


class BatchRejudgeItem(BaseModel):
    submission_id: BigId
    status: Literal["accepted", "failed"]
    run_id: BigId | None = None
    generation: int | None = None
    error_code: str | None = None
    error_message: str | None = None


class BatchRejudgeResponse(BaseModel):
    batch_id: BigId
    status: Literal["completed"]
    total: int
    succeeded: int
    failed: int
    items: list[BatchRejudgeItem]
    created_at: UTCDateTime
    finished_at: UTCDateTime | None


class RebuildResponse(BaseModel):
    scope: Literal["practice", "contest"]
    contest_id: BigId | None
    entries: int
    rebuilt_at: UTCDateTime
