"""Worker 执行单个 judge_run：领取、心跳、编译、逐点运行、原子发布与恢复重试。

状态机与发布规则见 API_CONTRACT §12.3/§12.4：
- 领取在短事务内生成 attempt_token 与 60s 租约；
- 心跳使用独立数据库会话，失效即停止并放弃发布；
- 每个测试点写入校验 attempt_token 与 current_run_id；
- FINISHED + effective 切换在同一事务完成，只有当前代当前 attempt 可发布。
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable

from app.core.config import get_settings
from app.core.logging import get_logger
from app.judge.attempt import AttemptContext, _load_context
from app.judge.attempt import _merge_limits as _merge_limits
from app.judge.client import (
    GoJudgeClient,
    JudgeProtocolError,
    JudgeUnavailable,
    create_client,
)
from app.judge.compiler import CompileOutcome, compile_with_profile
from app.judge.compiler import _pick_file_id as _pick_file_id
from app.judge.errors import DeterministicError, InfrastructureError
from app.judge.evaluator import CaseResult, run_case
from app.judge.evaluator import _has_size_error as _has_size_error
from app.judge.evaluator import _map_run_result as _map_run_result
from app.judge.evaluator import read_case_file as _read_case_file
from app.judge.execution import ExecutionProfile, get_execution_profile
from app.judge.lease import _heartbeat_loop, claim_run
from app.judge.progress import signal_progress
from app.judge.publisher import _invalidate_after_commit, _requeue_or_se, finish, write_case_result
from app.models import (
    LanguageProfile,
    TestCase,
)

logger = get_logger("app.judge.worker")
settings = get_settings()
execution_profile: ExecutionProfile = get_execution_profile()

#: 测试同步点（生产始终为 None）：在取得发布/逐点写锁之前触发，
#: 用于验证锁等待期间数据库当前值变化后资格校验仍然生效。
_pre_publish_lock_hook: Callable[[], Awaitable[None]] | None = None
_pre_case_write_lock_hook: Callable[[], Awaitable[None]] | None = None
_post_case_write_lock_hook: Callable[[], Awaitable[None]] | None = None


async def _compile(client: GoJudgeClient, ctx: AttemptContext, source: str) -> CompileOutcome:
    return await compile_source(client, ctx.profile, source)


async def compile_source(
    client: GoJudgeClient, profile: LanguageProfile, source: str,
) -> CompileOutcome:
    return await compile_with_profile(client, execution_profile, profile, source)


async def _run_case(
    client: GoJudgeClient, ctx: AttemptContext, artifact_id: str | None,
    source: str, case: TestCase,
) -> CaseResult:
    return await run_case(
        execution_profile, _read_case_file, client, ctx, artifact_id, source, case,
    )


async def _write_case_result(
    run_id: int, token: str, case: TestCase, verdict: str, cpu_ms: int, wall_ms: int,
    memory_bytes: int | None, exit_code: int | None, signal: int | None,
) -> bool:
    return await write_case_result(
        run_id, token, case, verdict, cpu_ms, wall_ms, memory_bytes, exit_code, signal,
        pre_lock_hook=_pre_case_write_lock_hook, post_lock_hook=_post_case_write_lock_hook,
    )


async def _write_skipped(run_id: int, token: str, cases: list[TestCase]) -> bool:
    for case in cases:
        if not await _write_case_result(run_id, token, case, "SKIPPED", 0, 0, 0, None, None):
            return False
    return True


async def _finish(
    run_id: int, token: str, verdict: str, *, compile_log: str | None = None,
    compile_log_truncated: bool = False, internal_error_code: str | None = None,
) -> bool:
    return await finish(
        run_id, token, verdict, compile_log=compile_log,
        compile_log_truncated=compile_log_truncated,
        internal_error_code=internal_error_code, pre_lock_hook=_pre_publish_lock_hook,
    )


async def execute_run(run_id: int) -> str:
    """Celery 任务入口：返回 published / skipped / requeued / se / lost。"""
    claimed = await claim_run(run_id)
    if claimed is None:
        return "skipped"
    token, _attempt = claimed
    stop = asyncio.Event()
    lost = asyncio.Event()
    heartbeat = asyncio.create_task(_heartbeat_loop(run_id, token, stop, lost))
    started = time.monotonic()
    try:
        await signal_progress(run_id)
        outcome = await _execute_attempt(run_id, token, lost, started)
        if outcome == "published":
            await _invalidate_after_commit(run_id)
        return outcome
    except InfrastructureError as exc:
        if lost.is_set():
            return "lost"
        outcome = await _requeue_or_se(run_id, token, exc)
        if outcome == "se":
            await _invalidate_after_commit(run_id)
        return outcome
    except (JudgeUnavailable, JudgeProtocolError) as exc:
        if lost.is_set():
            return "lost"
        outcome = await _requeue_or_se(
            run_id, token, InfrastructureError("JUDGE_UNAVAILABLE", str(exc))
        )
        if outcome == "se":
            await _invalidate_after_commit(run_id)
        return outcome
    except DeterministicError as exc:
        published = await _finish(
            run_id, token, "SE", internal_error_code=exc.code, compile_log=None
        )
        if published:
            await _invalidate_after_commit(run_id)
            return "se"
        return "lost"
    except Exception as exc:  # 未预期错误按基础设施有限重试处理
        logger.exception("judge_unexpected_error", run_id=run_id)
        if lost.is_set():
            return "lost"
        outcome = await _requeue_or_se(run_id, token, InfrastructureError("UNEXPECTED", str(exc)))
        if outcome == "se":
            await _invalidate_after_commit(run_id)
        return outcome
    finally:
        stop.set()
        await heartbeat
        await signal_progress(run_id)


async def _execute_attempt(run_id: int, token: str, lost: asyncio.Event, started: float) -> str:
    ctx = await _load_context(run_id, token)
    if lost.is_set():
        return "lost"
    deadline = started + settings.judge_total_budget_seconds
    async with create_client() as client:
        outcome = await _compile(client, ctx, ctx.submission.source_code)
        try:
            if lost.is_set():
                return "lost"
            if not outcome.ok:
                if lost.is_set():
                    return "lost"
                published = await _finish(
                    run_id,
                    token,
                    "CE",
                    compile_log=outcome.log,
                    compile_log_truncated=outcome.truncated,
                )
                # 已失去发布资格的旧 run 不记为本次成功落库，也不触发失效。
                return "published" if published else "lost"

            final_verdict = "AC"
            for index, case in enumerate(ctx.cases):
                if lost.is_set():
                    return "lost"
                if time.monotonic() > deadline:
                    raise DeterministicError("BUDGET_EXCEEDED", "判题总预算超限")
                verdict, cpu_ms, wall_ms, memory, exit_code, signal = await _run_case(
                    client, ctx, outcome.artifact_id, ctx.submission.source_code, case
                )
                if not await _write_case_result(
                    run_id,
                    token,
                    case,
                    verdict,
                    cpu_ms,
                    wall_ms,
                    memory,
                    exit_code,
                    signal,
                ):
                    raise InfrastructureError("LEASE_LOST", "测试点写入被拒绝")
                await signal_progress(run_id)
                if verdict != "AC":
                    final_verdict = verdict
                    remaining = ctx.cases[index + 1 :]
                    if remaining and not await _write_skipped(run_id, token, remaining):
                        raise InfrastructureError("LEASE_LOST", "跳过标记写入被拒绝")
                    break
            if lost.is_set():
                return "lost"
            published = await _finish(run_id, token, final_verdict)
            return "published" if published else "lost"
        finally:
            if outcome.artifact_id:
                await client.delete_file(outcome.artifact_id)
