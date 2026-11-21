"""P6 运维服务：概览诊断、审计查询、批量重判与榜单重建。"""

from __future__ import annotations

import asyncio
import hashlib
import time
from datetime import UTC, datetime

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.ratelimit import enforce_rate_limit
from app.judge.client import create_client
from app.models import (
    AuditLog,
    IdempotencyRecord,
    JudgeRun,
    RejudgeBatch,
    RejudgeBatchItem,
    Submission,
    User,
)
from app.schemas.ops import (
    AdminOverview,
    AuditLogItem,
    BatchRejudgeItem,
    BatchRejudgeResponse,
    JudgeProbe,
    JudgeRunItem,
    OverviewQueue,
    RebuildResponse,
    RecentSystemError,
)
from app.services import audit, contest_standings, rankings, submission_service
from app.services.submission_service import (
    _find_record,
    _lock_user,
    _record_conflict,
)

settings = get_settings()
SCOPE_REJUDGE_BATCH = "rejudge.batch"
#: PostgreSQL bigint 正数范围上限（API_CONTRACT §10.6）
MAX_SUBMISSION_ID = 2**63 - 1


def batch_rejudge_request_hash(submission_ids: list[int], reason: str | None) -> str:
    canonical = "|".join(
        [
            SCOPE_REJUDGE_BATCH,
            "/admin/rejudge-batches",
            "submission_ids=" + ",".join(str(sid) for sid in submission_ids),
            f"reason={reason or ''}",
        ]
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _field_error(field: str, message: str) -> AppError:
    return AppError(
        "VALIDATION_ERROR",
        "字段校验失败",
        422,
        {"fields": [{"field": field, "message": message}]},
    )


def _parse_submission_ids(values: list[str]) -> list[int]:
    """结构规范化 + 正 bigint 范围校验（契约 §10.6）。

    必须在任何业务查询、批次写入与限流计数之前完成：越界编号若进入 SQL 会
    触发驱动层溢出（500），也不应消耗管理员配额。
    """
    if not values:
        raise _field_error("submission_ids", "至少选择一条提交")
    ids: list[int] = []
    for value in values:
        try:
            sid = int(value)
        except (TypeError, ValueError):
            raise _field_error("submission_ids", f"提交编号格式无效：{value[:32]}") from None
        if sid <= 0 or sid > MAX_SUBMISSION_ID:
            raise _field_error("submission_ids", f"提交编号超出有效范围：{value[:32]}")
        ids.append(sid)
    if len(set(ids)) != len(ids):
        raise _field_error("submission_ids", "提交编号不能重复")
    return ids


def _check_batch_size(count: int) -> None:
    """运行时批量上限：只对需要新建批次的请求执行（重放不受当前配置影响）。"""
    if count > settings.batch_rejudge_max_items:
        raise _field_error("submission_ids", f"单次最多 {settings.batch_rejudge_max_items} 条提交")


async def _judge_probe() -> JudgeProbe:
    started = time.perf_counter()
    try:
        async with create_client() as client:
            version = await asyncio.wait_for(client.version(), timeout=2.5)
    except Exception as exc:
        return JudgeProbe(
            status="unavailable",
            version=None,
            latency_ms=int((time.perf_counter() - started) * 1000),
            error=str(exc)[:200],
        )
    return JudgeProbe(
        status="ok",
        version=version,
        latency_ms=int((time.perf_counter() - started) * 1000),
        error=None,
    )


async def overview(db: AsyncSession) -> AdminOverview:
    now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
    row = (
        await db.execute(
            text(
                """
                SELECT
                  (SELECT count(*) FROM submissions s
                     JOIN judge_runs r ON r.id = s.current_run_id
                    WHERE r.state <> 'FINISHED') AS pending_runs,
                  (SELECT count(*) FROM submissions s
                     JOIN judge_runs r ON r.id = s.current_run_id
                    WHERE r.state = 'QUEUED') AS queued_runs,
                  (SELECT count(*) FROM submissions s
                     JOIN judge_runs r ON r.id = s.current_run_id
                    WHERE r.state IN ('COMPILING', 'RUNNING')) AS running_runs,
                  (SELECT count(*) FROM submissions s
                     JOIN judge_runs r ON r.id = s.current_run_id
                    WHERE r.state = 'QUEUED' AND r.attempt_count > 0) AS retrying_runs,
                  (SELECT count(*) FROM outbox_events WHERE published_at IS NULL)
                    AS unpublished_outbox,
                  (SELECT count(*) FROM submissions s
                     JOIN judge_runs r ON r.id = s.current_run_id
                    WHERE r.verdict = 'SE' AND r.se_acknowledged_at IS NULL)
                    AS unacknowledged_system_errors,
                  (SELECT min(r.queued_at) FROM submissions s
                     JOIN judge_runs r ON r.id = s.current_run_id
                    WHERE r.state = 'QUEUED') AS oldest_queued
                """
            )
        )
    ).one()
    oldest = row.oldest_queued
    oldest_seconds = int((now - oldest).total_seconds()) if oldest is not None else None

    recent_rows = (
        await db.execute(
            select(
                JudgeRun.id,
                JudgeRun.submission_id,
                JudgeRun.internal_error_code,
                JudgeRun.finished_at,
            )
            .where(JudgeRun.verdict == "SE")
            .order_by(JudgeRun.finished_at.desc().nullslast(), JudgeRun.id.desc())
            .limit(5)
        )
    ).all()
    return AdminOverview(
        generated_at=now,
        queue=OverviewQueue(
            pending_runs=int(row.pending_runs),
            queued_runs=int(row.queued_runs),
            running_runs=int(row.running_runs),
            retrying_runs=int(row.retrying_runs),
            unpublished_outbox=int(row.unpublished_outbox),
            oldest_queued_seconds=oldest_seconds,
            unacknowledged_system_errors=int(row.unacknowledged_system_errors),
        ),
        recent_system_errors=[
            RecentSystemError(
                run_id=run_id,
                submission_id=submission_id,
                internal_error_code=code,
                finished_at=finished_at,
            )
            for run_id, submission_id, code, finished_at in recent_rows
        ],
        judge=await _judge_probe(),
    )


async def list_audit_logs(
    db: AsyncSession,
    *,
    page: int,
    page_size: int,
    action: str | None = None,
    actor_id: int | None = None,
    object_type: str | None = None,
    object_id: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> tuple[list[AuditLogItem], int]:
    filters = []
    if action:
        filters.append(AuditLog.action == action)
    if actor_id is not None:
        filters.append(AuditLog.actor_id == actor_id)
    if object_type:
        filters.append(AuditLog.object_type == object_type)
    if object_id:
        filters.append(AuditLog.object_id == object_id)
    if since is not None:
        filters.append(AuditLog.created_at >= since)
    if until is not None:
        filters.append(AuditLog.created_at <= until)

    total = (
        await db.execute(select(func.count()).select_from(AuditLog).where(*filters))
    ).scalar_one()
    rows = (
        await db.execute(
            select(AuditLog, User.username)
            .outerjoin(User, User.id == AuditLog.actor_id)
            .where(*filters)
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    return [
        AuditLogItem(
            id=log.id,
            actor_id=log.actor_id,
            actor_username=username,
            action=log.action,
            object_type=log.object_type,
            object_id=log.object_id,
            reason=log.reason,
            request_id=log.request_id,
            summary=log.summary,
            created_at=log.created_at,
        )
        for log, username in rows
    ], int(total)


async def list_judge_runs(
    db: AsyncSession,
    *,
    page: int,
    page_size: int,
    state: str | None = None,
    verdict: str | None = None,
    submission_id: int | None = None,
    contest_id: int | None = None,
) -> tuple[list[JudgeRunItem], int]:
    filters = []
    if state:
        filters.append(JudgeRun.state == state)
    if verdict:
        filters.append(JudgeRun.verdict == verdict)
    if submission_id is not None:
        filters.append(JudgeRun.submission_id == submission_id)
    if contest_id is not None:
        filters.append(Submission.contest_id == contest_id)

    count_stmt = (
        select(func.count())
        .select_from(JudgeRun)
        .join(Submission, Submission.id == JudgeRun.submission_id)
        .where(*filters)
    )
    total = (await db.execute(count_stmt)).scalar_one()
    rows = (
        await db.execute(
            select(JudgeRun, Submission)
            .join(Submission, Submission.id == JudgeRun.submission_id)
            .where(*filters)
            .order_by(JudgeRun.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    return [
        JudgeRunItem(
            id=run.id,
            submission_id=run.submission_id,
            contest_id=submission.contest_id,
            user_id=submission.user_id,
            problem_id=submission.problem_id,
            generation=run.generation,
            state=run.state,
            verdict=run.verdict,
            attempt_count=run.attempt_count,
            internal_error_code=run.internal_error_code,
            queued_at=run.queued_at,
            started_at=run.started_at,
            finished_at=run.finished_at,
            heartbeat_at=run.heartbeat_at,
            lease_expires_at=run.lease_expires_at,
            se_acknowledged_at=run.se_acknowledged_at,
        )
        for run, submission in rows
    ], int(total)


async def batch_rejudge(
    db: AsyncSession,
    admin: User,
    *,
    submission_ids: list[str],
    reason: str | None,
    idempotency_key: str,
    request_id: str | None,
) -> BatchRejudgeResponse:
    actor_id = admin.id
    ids = _parse_submission_ids(submission_ids)
    if reason is not None and not 1 <= len(reason) <= 200:
        raise _field_error("reason", "重判原因长度必须为 1–200 字符")

    # 顺序（契约 §10.6）：先把已受理请求的重放挡在限流之前，否则客户端网络
    # 重试会因配额已用尽而拿到 429。运行时上限与限流只作用于真正的新批次。
    request_hash = batch_rejudge_request_hash(ids, reason)
    replay = await _find_record(db, actor_id, SCOPE_REJUDGE_BATCH, idempotency_key)
    if replay is not None:
        _record_conflict(replay, request_hash)
        return BatchRejudgeResponse.model_validate(replay.response)

    await _lock_user(db, actor_id, SCOPE_REJUDGE_BATCH)
    replay = await _find_record(db, actor_id, SCOPE_REJUDGE_BATCH, idempotency_key)
    if replay is not None:
        _record_conflict(replay, request_hash)
        return BatchRejudgeResponse.model_validate(replay.response)

    _check_batch_size(len(ids))
    await enforce_rate_limit(
        f"admin:batch-rejudge:{actor_id}", settings.batch_rejudge_per_minute, 60
    )

    now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
    batch = RejudgeBatch(
        actor_id=actor_id,
        reason=reason,
        total=len(ids),
        succeeded=0,
        failed=0,
        status="running",
        created_at=now,
    )
    db.add(batch)
    await db.flush()

    results: dict[int, BatchRejudgeItem] = {}
    affected_contests: set[int] = set()
    # 按提交 ID 升序加锁，避免并发批次以相反顺序造成死锁。
    for sid in sorted(ids):
        try:
            async with db.begin_nested():
                submission, _current, new_run = await submission_service.create_rejudge_run(
                    db,
                    submission_id=sid,
                    actor_id=actor_id,
                    reason=reason,
                    request_id=request_id,
                    audit_action="submission.rejudge.batch",
                )
                results[sid] = BatchRejudgeItem(
                    submission_id=sid,
                    status="accepted",
                    run_id=new_run.id,
                    generation=new_run.generation,
                )
                if submission.contest_id is not None:
                    affected_contests.add(int(submission.contest_id))
        except AppError as exc:
            results[sid] = BatchRejudgeItem(
                submission_id=sid,
                status="failed",
                error_code=exc.code,
                error_message=exc.message[:200],
            )
        except IntegrityError:
            results[sid] = BatchRejudgeItem(
                submission_id=sid,
                status="failed",
                error_code="REJUDGE_CONFLICT",
                error_message="并发重判冲突",
            )

    succeeded = sum(1 for item in results.values() if item.status == "accepted")
    failed = len(results) - succeeded
    for sid in ids:
        item = results[sid]
        db.add(
            RejudgeBatchItem(
                batch_id=batch.id,
                submission_id=sid,
                status=item.status,
                run_id=item.run_id,
                generation=item.generation,
                error_code=item.error_code,
                error_message=item.error_message,
            )
        )
    batch.succeeded = succeeded
    batch.failed = failed
    batch.status = "completed"
    batch.finished_at = (await db.execute(select(func.clock_timestamp()))).scalar_one()
    payload = BatchRejudgeResponse(
        batch_id=batch.id,
        status="completed",
        total=len(ids),
        succeeded=succeeded,
        failed=failed,
        items=[results[sid] for sid in ids],
        created_at=batch.created_at,
        finished_at=batch.finished_at,
    ).model_dump(mode="json")
    db.add(
        IdempotencyRecord(
            user_id=actor_id,
            scope=SCOPE_REJUDGE_BATCH,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            response=payload,
        )
    )
    await audit.record(
        db,
        actor_id=actor_id,
        action="rejudge.batch",
        object_type="rejudge_batch",
        object_id=batch.id,
        summary=f"批量重判 {len(ids)} 条：成功 {succeeded}，失败 {failed}",
        reason=reason,
        request_id=request_id,
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        existing = await _find_record(db, actor_id, SCOPE_REJUDGE_BATCH, idempotency_key)
        if existing is not None:
            _record_conflict(existing, request_hash)
            return BatchRejudgeResponse.model_validate(existing.response)
        raise exc

    for contest_id in sorted(affected_contests):
        await contest_standings.invalidate_contest_standings(contest_id)
    return BatchRejudgeResponse.model_validate(payload)


async def get_batch(db: AsyncSession, batch_id: int) -> BatchRejudgeResponse:
    batch = await db.get(RejudgeBatch, batch_id)
    if batch is None:
        raise AppError("NOT_FOUND", "批量重判任务不存在", 404)
    items = (
        (
            await db.execute(
                select(RejudgeBatchItem)
                .where(RejudgeBatchItem.batch_id == batch_id)
                .order_by(RejudgeBatchItem.id)
            )
        )
        .scalars()
        .all()
    )
    return BatchRejudgeResponse(
        batch_id=batch.id,
        status="completed",
        total=batch.total,
        succeeded=batch.succeeded,
        failed=batch.failed,
        items=[
            BatchRejudgeItem(
                submission_id=item.submission_id,
                status="accepted" if item.status == "accepted" else "failed",  # type: ignore[arg-type]
                run_id=item.run_id,
                generation=item.generation,
                error_code=item.error_code,
                error_message=item.error_message,
            )
            for item in items
        ],
        created_at=batch.created_at,
        finished_at=batch.finished_at,
    )


async def rebuild_practice(
    db: AsyncSession, *, actor_id: int, request_id: str | None
) -> RebuildResponse:
    entries = await rankings.rebuild_practice_cache(db)
    rebuilt_at = datetime.now(UTC)
    await audit.record(
        db,
        actor_id=actor_id,
        action="rankings.rebuild",
        object_type="ranking",
        object_id="practice",
        summary=f"重建练习榜：{entries} 条",
        request_id=request_id,
    )
    await db.commit()
    return RebuildResponse(
        scope="practice", contest_id=None, entries=entries, rebuilt_at=rebuilt_at
    )


async def rebuild_contest(
    db: AsyncSession, *, contest_id: int, actor_id: int, request_id: str | None
) -> RebuildResponse:
    entries = await contest_standings.rebuild_contest_standings(db, contest_id)
    rebuilt_at = datetime.now(UTC)
    await audit.record(
        db,
        actor_id=actor_id,
        action="rankings.rebuild",
        object_type="contest",
        object_id=contest_id,
        summary=f"重建比赛榜：{entries} 条",
        request_id=request_id,
    )
    await db.commit()
    return RebuildResponse(
        scope="contest", contest_id=contest_id, entries=entries, rebuilt_at=rebuilt_at
    )


__all__ = [
    "SCOPE_REJUDGE_BATCH",
    "batch_rejudge",
    "batch_rejudge_request_hash",
    "get_batch",
    "list_audit_logs",
    "list_judge_runs",
    "overview",
    "rebuild_contest",
    "rebuild_practice",
]
