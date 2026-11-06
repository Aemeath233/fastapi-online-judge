"""事务发件箱 Dispatcher 与恢复扫描（API_CONTRACT §12.5、方案 §7.2–7.4）。

- 领取：FOR UPDATE SKIP LOCKED 写入有期限 claim_token；
- 投递：仅发送 {run_id}，成功后按 claim_token 标记 published_at；
- 恢复：过期租约回到 QUEUED 并追加发件箱；长期 QUEUED 且无待投递事件时低频重投。
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import delete, func, or_, select, text

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.logging import get_logger
from app.models import JudgeCaseResult, JudgeRun, OutboxEvent, Submission

logger = get_logger("app.judge.dispatcher")
settings = get_settings()


def _celery_send(run_id: int) -> None:
    from app.tasks.celery_app import celery_app

    celery_app.send_task("oj.judge_run", args=[run_id])


async def dispatch_once(limit: int = 20, sender: Callable[[int], None] | None = None) -> int:
    """领取到期事件并投递。返回成功投递数量。"""
    send = sender or _celery_send
    claimed: list[tuple[int, int, str]] = []
    async with session_scope() as db:
        now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
        claim_until = now + timedelta(seconds=settings.dispatcher_claim_seconds)
        rows = (
            (
                await db.execute(
                    select(OutboxEvent)
                    .where(
                        OutboxEvent.published_at.is_(None),
                        OutboxEvent.available_at <= now,
                        or_(
                            OutboxEvent.claimed_until.is_(None),
                            OutboxEvent.claimed_until < now,
                        ),
                    )
                    .order_by(OutboxEvent.id)
                    .limit(limit)
                    .with_for_update(skip_locked=True)
                )
            )
            .scalars()
            .all()
        )
        for row in rows:
            token = uuid4().hex
            row.claim_token = token
            row.claimed_until = claim_until
            row.attempt_count += 1
            claimed.append((row.id, row.run_id, token))

    delivered = 0
    for event_id, run_id, token in claimed:
        try:
            await asyncio.to_thread(send, run_id)
        except Exception as exc:
            logger.warning("outbox_dispatch_failed", run_id=run_id, error=str(exc))
            async with session_scope() as db:
                now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
                event = await db.get(OutboxEvent, event_id)
                if event is not None and event.claim_token == token:
                    event.claim_token = None
                    event.claimed_until = None
                    event.last_error = str(exc)[:200]
                    event.available_at = now
            continue
        async with session_scope() as db:
            result = await db.execute(
                text(
                    "UPDATE outbox_events SET published_at = clock_timestamp(), "
                    "claim_token = NULL, claimed_until = NULL "
                    "WHERE id = :id AND claim_token = :token AND published_at IS NULL"
                ),
                {"id": event_id, "token": token},
            )
            updated = int(getattr(result, "rowcount", 0) or 0)
            if updated:
                delivered += 1
    return delivered


async def recover_once() -> dict[str, int]:
    """恢复扫描：过期租约回队、尝试上限终止、长期 QUEUED 重投。"""
    requeued = 0
    exhausted = 0
    redelivered = 0

    async with session_scope() as db:
        now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
        rows = (
            (
                await db.execute(
                    select(JudgeRun)
                    .join(Submission, Submission.id == JudgeRun.submission_id)
                    .where(
                        JudgeRun.state.in_(["COMPILING", "RUNNING"]),
                        JudgeRun.lease_expires_at.is_not(None),
                        JudgeRun.lease_expires_at < now,
                        Submission.current_run_id == JudgeRun.id,
                    )
                    .order_by(JudgeRun.id)
                    .limit(50)
                    .with_for_update(skip_locked=True)
                )
            )
            .scalars()
            .all()
        )
        for run in rows:
            await db.execute(delete(JudgeCaseResult).where(JudgeCaseResult.run_id == run.id))
            if run.attempt_count >= settings.judge_max_attempts:
                run.state = "FINISHED"
                run.verdict = "SE"
                run.finished_at = func.clock_timestamp()
                run.attempt_token = None
                run.lease_expires_at = None
                run.internal_error_code = "LEASE_EXHAUSTED"
                exhausted += 1
                logger.error("judge_lease_exhausted", run_id=run.id)
                continue
            backoff = min(5 * run.attempt_count, 30)
            next_at = (
                await db.execute(
                    select(func.clock_timestamp() + func.make_interval(0, 0, 0, 0, 0, 0, backoff))
                )
            ).scalar_one()
            run.state = "QUEUED"
            run.attempt_token = None
            run.lease_expires_at = None
            run.heartbeat_at = None
            run.next_attempt_at = next_at
            seq = (
                await db.execute(
                    select(func.coalesce(func.max(OutboxEvent.dispatch_seq), 0)).where(
                        OutboxEvent.run_id == run.id
                    )
                )
            ).scalar_one() + 1
            db.add(OutboxEvent(run_id=run.id, dispatch_seq=seq, available_at=next_at))
            requeued += 1
            logger.info("judge_lease_reclaimed", run_id=run.id, attempt=run.attempt_count)

    # 长期 QUEUED 且没有待投递事件（模拟消息丢失/Redis 丢失）→ 低频追加事件
    async with session_scope() as db:
        now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
        rows = (
            (
                await db.execute(
                    select(JudgeRun)
                    .join(Submission, Submission.id == JudgeRun.submission_id)
                    .where(
                        JudgeRun.state == "QUEUED",
                        JudgeRun.attempt_count < settings.judge_max_attempts,
                        Submission.current_run_id == JudgeRun.id,
                        or_(
                            JudgeRun.next_attempt_at.is_(None),
                            JudgeRun.next_attempt_at <= now,
                        ),
                    )
                    .order_by(JudgeRun.id)
                    .limit(50)
                    .with_for_update(skip_locked=True)
                )
            )
            .scalars()
            .all()
        )
        for run in rows:
            pending = (
                await db.execute(
                    select(func.count())
                    .select_from(OutboxEvent)
                    .where(OutboxEvent.run_id == run.id, OutboxEvent.published_at.is_(None))
                )
            ).scalar_one()
            if pending:
                continue
            last = (
                await db.execute(
                    select(func.max(OutboxEvent.created_at)).where(OutboxEvent.run_id == run.id)
                )
            ).scalar_one()
            if last is not None:
                age = (now - last).total_seconds()
                if age < settings.outbox_redeliver_seconds:
                    continue
            seq = (
                await db.execute(
                    select(func.coalesce(func.max(OutboxEvent.dispatch_seq), 0)).where(
                        OutboxEvent.run_id == run.id
                    )
                )
            ).scalar_one() + 1
            db.add(OutboxEvent(run_id=run.id, dispatch_seq=seq))
            redelivered += 1
            logger.info("judge_redelivered", run_id=run.id, sequence=seq)

    return {"requeued": requeued, "exhausted": exhausted, "redelivered": redelivered}


async def run_forever() -> None:  # pragma: no cover - 部署循环
    logger.info("dispatcher_started")
    last_recovery = 0.0
    while True:
        try:
            delivered = await dispatch_once()
            if delivered:
                logger.info("dispatcher_delivered", count=delivered)
        except Exception as exc:
            logger.warning("dispatcher_cycle_failed", error=str(exc))
        now = time.monotonic()
        if now - last_recovery >= settings.dispatcher_recovery_seconds:
            last_recovery = now
            try:
                result = await recover_once()
                if any(result.values()):
                    logger.info("dispatcher_recovered", **result)
            except Exception as exc:
                logger.warning("dispatcher_recovery_failed", error=str(exc))
        await asyncio.sleep(settings.dispatcher_poll_seconds)


__all__ = ["dispatch_once", "recover_once", "run_forever"]
