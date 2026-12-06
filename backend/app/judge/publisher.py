"""Case writes, terminal publication, retries and cache invalidation."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import timedelta

from sqlalchemy import delete, func, select, text

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.logging import get_logger
from app.judge.errors import InfrastructureError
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
from app.models import JudgeCaseResult, OutboxEvent, TestCase
from app.services import contest_standings, rankings

settings = get_settings()
logger = get_logger("app.judge.worker")
LockHook = Callable[[], Awaitable[None]] | None


async def write_case_result(
    run_id: int,
    token: str,
    case: TestCase,
    verdict: str,
    cpu_ms: int,
    wall_ms: int,
    memory_bytes: int | None,
    exit_code: int | None,
    signal: int | None,
    *,
    pre_lock_hook: LockHook = None,
    post_lock_hook: LockHook = None,
) -> bool:
    async with session_scope() as db:
        submission_id = await _submission_id_for_run(db, run_id)
        if submission_id is None:
            return False
        if pre_lock_hook is not None:
            await pre_lock_hook()
        submission = await _lock_submission(db, submission_id)
        run = await _lock_run(db, run_id)
        if (
            submission is None
            or run is None
            or run.attempt_token != token
            or run.state not in ("COMPILING", "RUNNING")
            or submission.current_run_id != run.id
        ):
            logger.warning("judge_case_write_rejected", run_id=run_id, attempt=token[:12])
            await db.rollback()
            return False
        if post_lock_hook is not None:
            await post_lock_hook()
        inserted = (
            await db.execute(
                text(
                    """
                    INSERT INTO judge_case_results
                        (run_id, attempt_token, test_case_id, ordinal, verdict,
                         cpu_ms, wall_ms, memory_bytes, exit_code, signal)
                    VALUES
                        (CAST(:run_id AS bigint), CAST(:token AS varchar),
                         CAST(:case_id AS bigint), CAST(:ordinal AS integer),
                         CAST(:verdict AS varchar), CAST(:cpu_ms AS integer),
                         CAST(:wall_ms AS integer), CAST(:memory_bytes AS bigint),
                         CAST(:exit_code AS integer), CAST(:signal AS integer))
                    ON CONFLICT (run_id, test_case_id) DO UPDATE SET
                        attempt_token = EXCLUDED.attempt_token,
                        verdict = EXCLUDED.verdict,
                        cpu_ms = EXCLUDED.cpu_ms,
                        wall_ms = EXCLUDED.wall_ms,
                        memory_bytes = EXCLUDED.memory_bytes,
                        exit_code = EXCLUDED.exit_code,
                        signal = EXCLUDED.signal
                    RETURNING id
                    """
                ),
                {
                    "run_id": run_id,
                    "token": token,
                    "case_id": case.id,
                    "ordinal": case.ordinal,
                    "verdict": verdict,
                    "cpu_ms": cpu_ms,
                    "wall_ms": wall_ms,
                    "memory_bytes": memory_bytes,
                    "exit_code": exit_code,
                    "signal": signal,
                },
            )
        ).first()
        if inserted is None:
            await db.rollback()
            return False
        if run.state == "COMPILING":
            run.state = "RUNNING"
        return True


async def finish(
    run_id: int,
    token: str,
    verdict: str,
    *,
    compile_log: str | None = None,
    compile_log_truncated: bool = False,
    internal_error_code: str | None = None,
    pre_lock_hook: LockHook = None,
) -> bool:
    async with session_scope() as db:
        submission_id = await _submission_id_for_run(db, run_id)
        if submission_id is None:
            return False
        if pre_lock_hook is not None:
            await pre_lock_hook()
        # 统一锁顺序 submission → run；锁等待后必须以数据库当前值判断发布资格。
        submission = await _lock_submission(db, submission_id)
        run = await _lock_run(db, run_id)
        if (
            submission is None
            or run is None
            or run.attempt_token != token
            or run.state not in ("COMPILING", "RUNNING")
            or submission.current_run_id != run.id
        ):
            logger.warning(
                "judge_publish_rejected", run_id=run_id, state=None if run is None else run.state
            )
            await db.rollback()
            return False

        stats = (
            await db.execute(
                select(
                    func.max(JudgeCaseResult.cpu_ms),
                    func.max(JudgeCaseResult.memory_bytes),
                    func.sum(JudgeCaseResult.cpu_ms),
                ).where(JudgeCaseResult.run_id == run_id)
            )
        ).one()
        run.state = "FINISHED"
        run.verdict = verdict
        run.finished_at = func.clock_timestamp()
        run.lease_expires_at = None
        run.attempt_token = None
        run.max_cpu_ms = int(stats[0] or 0)
        run.max_memory_bytes = int(stats[1] or 0)
        run.total_cpu_ms = int(stats[2] or 0)
        if compile_log is not None:
            run.compile_log = compile_log
            run.compile_log_truncated = compile_log_truncated
        if internal_error_code:
            run.internal_error_code = internal_error_code
        if verdict != "SE":
            await db.execute(
                text(
                    "UPDATE submissions SET effective_run_id = :run_id "
                    "WHERE id = :submission_id AND current_run_id = :run_id "
                    "AND (effective_run_id IS NULL OR effective_run_id <> :run_id)"
                ),
                {"run_id": run_id, "submission_id": submission.id},
            )
        return True


async def _requeue_or_se(run_id: int, token: str, error: InfrastructureError) -> str:
    async with session_scope() as db:
        submission_id = await _submission_id_for_run(db, run_id)
        if submission_id is None:
            return "lost"
        submission = await _lock_submission(db, submission_id)
        run = await _lock_run(db, run_id)
        now = await _db_now(db)
        if (
            submission is None
            or run is None
            or run.attempt_token != token
            or run.state not in ("COMPILING", "RUNNING")
            or submission.current_run_id != run.id
        ):
            await db.rollback()
            return "lost"
        if run.attempt_count >= settings.judge_max_attempts:
            run.state = "FINISHED"
            run.verdict = "SE"
            run.finished_at = now
            run.lease_expires_at = None
            run.attempt_token = None
            run.internal_error_code = error.code[:64]
            logger.error(
                "judge_infrastructure_exhausted",
                run_id=run_id,
                code=error.code,
                attempts=run.attempt_count,
            )
            return "se"
        backoff = min(5 * run.attempt_count, 30)
        next_at = now + timedelta(seconds=backoff)
        run.state = "QUEUED"
        run.attempt_token = None
        run.lease_expires_at = None
        run.next_attempt_at = next_at
        run.verdict = None
        await db.execute(delete(JudgeCaseResult).where(JudgeCaseResult.run_id == run.id))
        seq = (
            await db.execute(
                select(func.coalesce(func.max(OutboxEvent.dispatch_seq), 0)).where(
                    OutboxEvent.run_id == run.id
                )
            )
        ).scalar_one() + 1
        db.add(
            OutboxEvent(
                run_id=run.id,
                dispatch_seq=seq,
                available_at=next_at,
            )
        )
        logger.info("judge_requeued", run_id=run_id, attempt=run.attempt_count, code=error.code)
        return "requeued"


async def _invalidate_after_commit(run_id: int) -> None:
    """仅在实际写入终态后推进榜单代次；Redis 故障不影响已落库事实。"""
    await rankings.invalidate_practice_cache()
    await contest_standings.invalidate_for_run(run_id)
