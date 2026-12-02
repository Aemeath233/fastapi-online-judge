"""事务发件箱 Dispatcher 与恢复扫描（API_CONTRACT §12.5、方案 §7.2–7.4）。

- 领取：FOR UPDATE SKIP LOCKED 写入有期限 claim_token；
- 投递：仅发送 {run_id}，成功后按 claim_token 标记 published_at；
- 恢复：过期租约回到 QUEUED 并追加发件箱；长期 QUEUED 且无待投递事件时低频重投。
"""

from __future__ import annotations

import asyncio
import math
import random
import time
from collections.abc import Callable
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import delete, func, or_, select, text

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.logging import get_logger
from app.judge.locks import db_now, lock_run, lock_submission
from app.models import JudgeCaseResult, JudgeRun, OutboxEvent, Submission
from app.services import contest_standings

logger = get_logger("app.judge.dispatcher")
settings = get_settings()


def _celery_send(run_id: int) -> None:
    from app.tasks.celery_app import celery_app

    celery_app.send_task("oj.judge_run", args=[run_id])


def _dispatch_backoff_seconds(attempt_count: int) -> float:
    """投递失败退避：指数增长 + 抖动，上限由配置约束。

    attempt_count 可能因长期故障持续增大；先计算封顶所需指数再取 min，
    避免 `2 ** (attempt_count - 1)` 在 1025 次及以上时溢出。
    """
    attempt = max(1, int(attempt_count))
    base = max(0.0, float(settings.outbox_backoff_base_seconds))
    cap = max(0.0, float(settings.outbox_backoff_max_seconds))
    jitter = max(0.0, float(settings.outbox_backoff_jitter_seconds))

    if base <= 0.0 or cap <= 0.0:
        capped = 0.0
    elif base >= cap:
        capped = cap
    else:
        try:
            max_exponent = max(0, math.ceil(math.log2(cap / base)))
        except (OverflowError, ValueError):
            max_exponent = 1023
        exponent = min(attempt - 1, max_exponent)
        capped = min(cap, base * (2.0**exponent))

    if jitter <= 0.0:
        return capped
    return capped + random.uniform(0.0, jitter)


async def _release_claim(event_id: int, token: str, error: str, attempt_count: int) -> bool:
    """原子释放本次 claim；若已被新 claim 取代则绝不覆盖（R3）。"""
    delay = _dispatch_backoff_seconds(attempt_count)
    async with session_scope() as db:
        result = await db.execute(
            text(
                "UPDATE outbox_events SET "
                "claim_token = NULL, claimed_until = NULL, last_error = :error, "
                "available_at = clock_timestamp() + make_interval(secs => :delay) "
                "WHERE id = :id AND claim_token = :token AND published_at IS NULL"
            ),
            {"id": event_id, "token": token, "error": error[:200], "delay": delay},
        )
        released = int(getattr(result, "rowcount", 0) or 0)
        if not released:
            logger.warning("outbox_claim_superseded", event_id=event_id, delay=delay)
        return bool(released)


async def dispatch_once(limit: int = 20, sender: Callable[[int], None] | None = None) -> int:
    """领取到期事件并投递。返回成功投递数量。"""
    send = sender or _celery_send
    claimed: list[tuple[int, int, str, int]] = []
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
            claimed.append((row.id, row.run_id, token, row.attempt_count))

    delivered = 0
    for event_id, run_id, token, attempt_count in claimed:
        try:
            await asyncio.to_thread(send, run_id)
        except Exception as exc:
            logger.warning("outbox_dispatch_failed", run_id=run_id, error=str(exc))
            await _release_claim(event_id, token, str(exc), attempt_count)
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
    """恢复扫描：过期租约回队、尝试上限终止、长期 QUEUED 重投。

    候选先无锁选取，再按 submission → run 统一顺序加锁并刷新；锁后状态不满足
    条件则跳过（另一恢复者已处理或 run 已更换目标）。
    """
    requeued = 0
    exhausted = 0
    redelivered = 0
    affected_contests: set[int] = set()

    async with session_scope() as db:
        initial_now = await db_now(db)
        candidates = (
            await db.execute(
                select(JudgeRun.id, JudgeRun.submission_id)
                .join(Submission, Submission.id == JudgeRun.submission_id)
                .where(
                    JudgeRun.state.in_(["COMPILING", "RUNNING"]),
                    JudgeRun.lease_expires_at.is_not(None),
                    JudgeRun.lease_expires_at < initial_now,
                    Submission.current_run_id == JudgeRun.id,
                )
                .order_by(JudgeRun.id)
                .limit(50)
            )
        ).all()
        for run_id, submission_id in candidates:
            submission = await lock_submission(db, submission_id)
            run = await lock_run(db, run_id)
            now = await db_now(db)
            if (
                submission is None
                or run is None
                or submission.current_run_id != run.id
                or run.state not in ("COMPILING", "RUNNING")
                or run.lease_expires_at is None
                or run.lease_expires_at >= now
            ):
                continue
            await db.execute(delete(JudgeCaseResult).where(JudgeCaseResult.run_id == run.id))
            if run.attempt_count >= settings.judge_max_attempts:
                run.state = "FINISHED"
                run.verdict = "SE"
                run.finished_at = now
                run.attempt_token = None
                run.lease_expires_at = None
                run.internal_error_code = "LEASE_EXHAUSTED"
                exhausted += 1
                if submission.contest_id is not None:
                    affected_contests.add(int(submission.contest_id))
                logger.error("judge_lease_exhausted", run_id=run.id)
                continue
            backoff = min(5 * run.attempt_count, 30)
            next_at = now + timedelta(seconds=backoff)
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

    # 仅在终态 SE 的事务提交成功后失效；普通回队不改变待判/SE 统计。
    for contest_id in sorted(affected_contests):
        await contest_standings.invalidate_contest_standings(contest_id)
    if affected_contests:
        logger.info("judge_lease_exhausted_invalidated", contests=sorted(affected_contests))

    # 长期 QUEUED 且没有待投递事件（模拟消息丢失/Redis 丢失）→ 低频追加事件
    async with session_scope() as db:
        initial_now = await db_now(db)
        redelivery_delay = timedelta(seconds=settings.outbox_redeliver_seconds)
        blocking_event = (
            select(OutboxEvent.id)
            .where(
                OutboxEvent.run_id == JudgeRun.id,
                or_(
                    OutboxEvent.published_at.is_(None),
                    OutboxEvent.created_at > initial_now - redelivery_delay,
                ),
            )
            .exists()
        )
        candidates = (
            await db.execute(
                select(JudgeRun.id, JudgeRun.submission_id)
                .join(Submission, Submission.id == JudgeRun.submission_id)
                .where(
                    JudgeRun.state == "QUEUED",
                    JudgeRun.attempt_count < settings.judge_max_attempts,
                    Submission.current_run_id == JudgeRun.id,
                    ~blocking_event,
                    or_(
                        JudgeRun.next_attempt_at.is_(None),
                        JudgeRun.next_attempt_at <= initial_now,
                    ),
                )
                .order_by(JudgeRun.id)
                .limit(50)
            )
        ).all()
        for run_id, submission_id in candidates:
            submission = await lock_submission(db, submission_id)
            run = await lock_run(db, run_id)
            now = await db_now(db)
            if (
                submission is None
                or run is None
                or submission.current_run_id != run.id
                or run.state != "QUEUED"
                or run.attempt_count >= settings.judge_max_attempts
                or (run.next_attempt_at is not None and run.next_attempt_at > now)
            ):
                continue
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
                if now - last < redelivery_delay:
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
