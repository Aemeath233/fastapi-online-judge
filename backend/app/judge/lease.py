"""Claim and renew a judge attempt, preserving submission-then-run lock order."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import delete, text

from app.core.config import get_settings
from app.core.db import session_factory, session_scope
from app.core.logging import get_logger
from app.judge.locks import (
    db_now as _db_now,
)
from app.judge.locks import (
    lock_run as _lock_run,
)
from app.judge.locks import (
    lock_submission as _lock_submission,
)
from app.judge.locks import (
    submission_id_for_run as _submission_id_for_run,
)
from app.models import JudgeCaseResult

settings = get_settings()
logger = get_logger("app.judge.worker")


async def claim_run(run_id: int) -> tuple[str, int] | None:
    """短事务领取：仅 QUEUED、当前目标、到达 next_attempt_at 且未超尝试上限的 run。

    锁顺序统一为 submission → run；等待锁后以数据库当前值重新判断资格。
    """
    async with session_scope() as db:
        submission_id = await _submission_id_for_run(db, run_id)
        if submission_id is None:
            return None
        submission = await _lock_submission(db, submission_id)
        run = await _lock_run(db, run_id)
        now = await _db_now(db)
        if (
            submission is None
            or run is None
            or submission.current_run_id != run.id
            or run.state != "QUEUED"
            or run.attempt_count >= settings.judge_max_attempts
        ):
            return None
        if run.next_attempt_at is not None and run.next_attempt_at > now:
            return None
        if run.lease_expires_at is not None and run.lease_expires_at > now:
            return None

        token = f"{run_id:x}-{uuid4().hex}"
        run.attempt_count += 1
        run.attempt_token = token
        run.state = "COMPILING"
        run.started_at = run.started_at or now
        run.heartbeat_at = now
        run.lease_expires_at = now + timedelta(seconds=settings.judge_lease_seconds)
        # 重新领取前清理该 run 属于旧 attempt 的逐点结果（§12.3 规则 5）
        await db.execute(delete(JudgeCaseResult).where(JudgeCaseResult.run_id == run.id))
        return token, run.attempt_count


async def _heartbeat_loop(
    run_id: int, token: str, stop: asyncio.Event, lost: asyncio.Event
) -> None:
    interval = settings.judge_heartbeat_seconds
    while True:
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
            return
        except TimeoutError:
            pass
        try:
            async with session_factory() as db:
                result = await db.execute(
                    text(
                        "UPDATE judge_runs SET "
                        "lease_expires_at = clock_timestamp() + make_interval(secs => :secs), "
                        "heartbeat_at = clock_timestamp() "
                        "WHERE id = :run_id AND attempt_token = :token "
                        "AND state IN ('COMPILING','RUNNING')"
                    ),
                    {"run_id": run_id, "token": token, "secs": settings.judge_lease_seconds},
                )
                updated = int(getattr(result, "rowcount", 0) or 0)
                if updated == 0:
                    await db.rollback()
                    lost.set()
                    return
                await db.commit()
        except Exception as exc:  # 心跳失败等同租约丢失：停止评测，禁止发布
            logger.warning("judge_heartbeat_failed", run_id=run_id, error=str(exc))
            lost.set()
            return
