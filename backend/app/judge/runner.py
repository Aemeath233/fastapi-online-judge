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
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import delete, func, select, text

from app.core.config import get_settings
from app.core.db import session_factory, session_scope
from app.core.errors import AppError
from app.core.logging import get_logger
from app.judge.client import (
    GoJudgeClient,
    JudgeProtocolError,
    JudgeResult,
    JudgeUnavailable,
    create_client,
)
from app.judge.compare import ns_to_ms, verdict_for
from app.judge.execution import ExecutionProfile, get_execution_profile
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
from app.judge.progress import signal_progress
from app.models import (
    JudgeCaseResult,
    JudgeRun,
    LanguageProfile,
    OutboxEvent,
    ProblemVersion,
    Submission,
    TestCase,
    TestSuite,
)
from app.services import contest_standings, rankings
from app.storage import read_test_file

logger = get_logger("app.judge.worker")
settings = get_settings()
execution_profile: ExecutionProfile = get_execution_profile()

#: 测试同步点（生产始终为 None）：在取得发布/逐点写锁之前触发，
#: 用于验证锁等待期间数据库当前值变化后资格校验仍然生效。
_pre_publish_lock_hook: Callable[[], Awaitable[None]] | None = None
_pre_case_write_lock_hook: Callable[[], Awaitable[None]] | None = None
_post_case_write_lock_hook: Callable[[], Awaitable[None]] | None = None


class InfrastructureError(RuntimeError):
    """可重试的基础设施/环境错误（沙箱不可达、租约丢失、缓存失效等）。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class DeterministicError(RuntimeError):
    """确定性数据/配置错误：直接 SE，不重试。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(slots=True)
class AttemptContext:
    run: JudgeRun
    submission: Submission
    version: ProblemVersion
    profile: LanguageProfile
    cases: list[TestCase]
    storage_key: str
    limits: dict[str, int]


def _merge_limits(
    version_limits: dict[str, Any] | None, defaults: dict[str, Any]
) -> dict[str, int]:
    source = version_limits or {}
    result: dict[str, int] = {}
    for key in ("cpu_ms", "wall_ms", "memory_bytes", "output_bytes"):
        value = source.get(key) if source.get(key) is not None else defaults.get(key)
        if value is None:
            raise DeterministicError("LIMITS_INVALID", "题目资源限制配置无效")
        result[key] = int(value)
    if any(result[k] <= 0 for k in result):
        raise DeterministicError("LIMITS_INVALID", "题目资源限制配置无效")
    return result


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


async def _load_context(run_id: int, token: str) -> AttemptContext:
    async with session_factory() as db:
        run = (await db.execute(select(JudgeRun).where(JudgeRun.id == run_id))).scalar_one_or_none()
        if run is None or run.attempt_token != token:
            raise InfrastructureError("LEASE_LOST", "run 已被重新领取")
        submission = await db.get(Submission, run.submission_id)
        if submission is None:
            raise DeterministicError("SUBMISSION_MISSING", "提交记录缺失")
        version = await db.get(ProblemVersion, submission.problem_version_id)
        if version is None:
            raise DeterministicError("VERSION_MISSING", "题目版本缺失")
        profile = await db.get(LanguageProfile, submission.language_profile_id)
        if profile is None:
            raise DeterministicError("LANGUAGE_MISSING", "语言 profile 缺失")
        if version.test_suite_id is None:
            raise DeterministicError("TEST_SUITE_MISSING", "题目版本未绑定测试数据")
        suite = await db.get(TestSuite, version.test_suite_id)
        if suite is None:
            raise DeterministicError("TEST_SUITE_MISSING", "测试数据缺失")
        cases = list(
            (
                await db.execute(
                    select(TestCase)
                    .where(TestCase.test_suite_id == suite.id)
                    .order_by(TestCase.ordinal)
                )
            )
            .scalars()
            .all()
        )
        if not cases:
            raise DeterministicError("TEST_SUITE_EMPTY", "测试数据为空")
        limits = _merge_limits(version.limits, profile.defaults)
        return AttemptContext(
            run=run,
            submission=submission,
            version=version,
            profile=profile,
            cases=cases,
            storage_key=suite.storage_key,
            limits=limits,
        )


def _shell_wrapper(blocks: int) -> str:
    # 固定、受信的包装脚本：以 ulimit 限制输出文件增长，并保留原始字节供 copyOutCached 下载。
    return f'ulimit -f {blocks}; exec "$0" "$@" >/w/.out 2>/w/.err'


def _pick_file_id(result: JudgeResult, names: tuple[str, ...]) -> str | None:
    for name in names:
        if name in result.file_ids:
            return result.file_ids[name]
    return None


def _compile_log(result: JudgeResult) -> tuple[str, bool]:
    limit = settings.judge_compile_log_bytes
    parts = []
    for name in ("stdout", "stderr"):
        value = result.files.get(name) or ""
        if value:
            parts.append(value)
    log = "\n".join(parts)
    if len(log.encode("utf-8", errors="replace")) > limit:
        return log[:limit], True
    return log, False


@dataclass(slots=True)
class CompileOutcome:
    ok: bool
    artifact_id: str | None
    log: str
    truncated: bool


async def _compile(client: GoJudgeClient, ctx: AttemptContext, source: str) -> CompileOutcome:
    return await compile_source(client, ctx.profile, source)


async def compile_source(
    client: GoJudgeClient,
    profile: LanguageProfile,
    source: str,
) -> CompileOutcome:
    spec = execution_profile.language_spec(profile)
    artifact = spec.artifact_name
    request: dict[str, Any] = {
        "cmd": [
            {
                "args": list(spec.compile_argv),
                "env": list(execution_profile.compile_env),
                "files": [
                    {"content": ""},
                    {"name": "stdout", "max": settings.judge_compile_log_bytes},
                    {"name": "stderr", "max": settings.judge_compile_log_bytes},
                ],
                "cpuLimit": settings.judge_compile_cpu_ms * 1_000_000,
                "clockLimit": settings.judge_compile_wall_ms * 1_000_000,
                "memoryLimit": settings.judge_compile_memory_bytes,
                "procLimit": settings.judge_compile_proc_limit,
                "copyIn": {spec.source_filename: {"content": source}},
            }
        ]
    }
    if artifact:
        request["cmd"][0]["copyOutCached"] = [artifact]
    result = await client.run(request)
    log, truncated = _compile_log(result)
    if result.status in ("Internal Error", "File Error"):
        raise DeterministicError(
            "COMPILE_ENVIRONMENT_ERROR",
            f"编译器/沙箱环境错误: {result.status} {result.error or ''}".strip(),
        )
    if result.accepted:
        artifact_id = _pick_file_id(result, (artifact,)) if artifact else None
        if artifact and not artifact_id:
            # 编译成功但缺少产物：按用户编译失败处理（A3.1）
            return CompileOutcome(False, None, log, truncated)
        return CompileOutcome(True, artifact_id, log, truncated)
    # 用户源码编译失败（语法错误、超时、内存/输出超限、非零退出、信号）
    return CompileOutcome(False, None, log, truncated)


def _map_run_result(
    result: JudgeResult, actual: bytes, expected: bytes, checker: str, output_bytes: int
) -> tuple[str, int | None, int | None, int | None]:
    """返回 (verdict, exit_code, signal, memory_bytes)。"""
    status = result.status
    if len(actual) > output_bytes:
        return "OLE", None, None, result.memory_bytes
    if status == "Accepted":
        if result.exit_status != 0:
            return "RE", result.exit_status, None, result.memory_bytes
        return verdict_for(actual, expected, checker), 0, None, result.memory_bytes
    if status == "Time Limit Exceeded":
        return "TLE", None, None, result.memory_bytes
    if status == "Memory Limit Exceeded":
        return "MLE", None, None, result.memory_bytes
    if status == "Output Limit Exceeded":
        return "OLE", None, None, result.memory_bytes
    if status == "Nonzero Exit Status":
        return "RE", result.exit_status, None, result.memory_bytes
    if status == "Signalled":
        signal = result.exit_status if result.exit_status > 0 else None
        if signal == 25 and len(actual) > output_bytes:  # SIGXFSZ：输出文件触顶
            return "OLE", None, signal, result.memory_bytes
        return "RE", None, signal, result.memory_bytes
    if status == "Dangerous Syscall":
        return "RE", None, None, result.memory_bytes
    if status == "File Error":
        raise InfrastructureError(
            "JUDGE_FILE_ERROR",
            f"沙箱文件错误: {[e.type for e in result.file_errors]}",
        )
    if status == "Internal Error":
        raise InfrastructureError("JUDGE_INTERNAL_ERROR", "沙箱内部错误")
    raise InfrastructureError("JUDGE_UNKNOWN_STATUS", f"未知沙箱状态: {status}")


async def _run_case(
    client: GoJudgeClient, ctx: AttemptContext, artifact_id: str | None, source: str, case: TestCase
) -> tuple[str, int, int, int | None, int | None, int | None]:
    if execution_profile.name == "windows":
        return await _run_case_windows(client, ctx, artifact_id, source, case)
    return await _run_case_copy_out(client, ctx, artifact_id, source, case)


async def _run_case_copy_out(
    client: GoJudgeClient, ctx: AttemptContext, artifact_id: str | None, source: str, case: TestCase
) -> tuple[str, int, int, int | None, int | None, int | None]:
    """Linux：shell 重定向 + ulimit + copyOutCached 下载原始字节。"""
    spec = execution_profile.language_spec(ctx.profile)
    limits = ctx.limits
    input_bytes = _read_case_file(ctx.storage_key, case.input_key)
    expected = _read_case_file(ctx.storage_key, case.answer_key)
    input_file_id = await client.upload_file(f"case-{case.id}.in", input_bytes)
    output_bytes = limits["output_bytes"]
    stderr_limit = settings.judge_stderr_bytes
    copy_out_max = max(output_bytes * 2 + 65536, stderr_limit + 65536)
    # ulimit -f 以 512/1024 字节块计；取 3 倍输出上限的块数，随后按实际文件长度判定 OLE。
    blocks = max(2, (output_bytes * 3) // 1024)

    copy_in: dict[str, Any] = {}
    destination = execution_profile.artifact_destination(spec)
    if artifact_id and destination:
        copy_in[destination] = {"fileId": artifact_id}
    else:
        copy_in[spec.source_filename] = {"content": source}
    request: dict[str, Any] = {
        "cmd": [
            {
                "args": [
                    "/bin/sh",
                    "-c",
                    _shell_wrapper(blocks),
                    *list(spec.run_argv),
                ],
                "env": list(execution_profile.run_env),
                "files": [{"fileId": input_file_id}],
                "copyIn": copy_in,
                "copyOutCached": list(execution_profile.output_paths),
                "copyOutMax": copy_out_max,
                "cpuLimit": limits["cpu_ms"] * 1_000_000,
                "clockLimit": limits["wall_ms"] * 1_000_000,
                "memoryLimit": limits["memory_bytes"],
                "procLimit": settings.judge_run_proc_limit,
            }
        ]
    }
    out_id: str | None = None
    err_id: str | None = None
    try:
        result = await client.run(request)
        out_id = _pick_file_id(result, (execution_profile.output_paths[0], ".out", "w/.out"))
        err_id = _pick_file_id(result, (execution_profile.output_paths[1], ".err", "w/.err"))
        if out_id is None and _has_size_error(result):
            if result.status == "Accepted" and result.exit_status == 0:
                return "OLE", 0, ns_to_ms(result.run_time_ns), result.memory_bytes, None, None
        actual = b""
        if out_id is not None:
            actual = await client.download_file(out_id)
        if err_id is not None:
            await client.download_file(err_id)  # 仅用于触发缓存清理，stderr 不落库
        if out_id is None and result.status == "Accepted" and result.exit_status == 0:
            raise InfrastructureError("JUDGE_OUTPUT_MISSING", "沙箱未返回 stdout 文件")
        if len(actual) > output_bytes:
            return (
                "OLE",
                ns_to_ms(result.time_ns),
                ns_to_ms(result.run_time_ns),
                result.memory_bytes,
                None,
                None,
            )
        verdict, exit_code, signal, memory = _map_run_result(
            result, actual, expected, ctx.version.checker, output_bytes
        )
        return (
            verdict,
            ns_to_ms(result.time_ns),
            ns_to_ms(result.run_time_ns),
            memory,
            exit_code,
            signal,
        )
    finally:
        for file_id in (out_id, err_id, input_file_id):
            if file_id:
                await client.delete_file(file_id)


async def _run_case_windows(
    client: GoJudgeClient, ctx: AttemptContext, artifact_id: str | None, source: str, case: TestCase
) -> tuple[str, int, int, int | None, int | None, int | None]:
    """Windows：cmd 重定向到文件，copyOutCached 取回 stdout/stderr 原始字节。"""
    spec = execution_profile.language_spec(ctx.profile)
    limits = ctx.limits
    input_bytes = _read_case_file(ctx.storage_key, case.input_key)
    expected = _read_case_file(ctx.storage_key, case.answer_key)
    input_file_id = await client.upload_file(f"case-{case.id}.in", input_bytes)
    output_bytes = limits["output_bytes"]
    stderr_max = max(settings.judge_stderr_bytes, output_bytes + 65536)
    copy_out_max = max(output_bytes, stderr_max) + 65536
    output_paths = execution_profile.output_paths

    copy_in: dict[str, Any] = {}
    destination = execution_profile.artifact_destination(spec)
    if artifact_id and destination:
        copy_in[destination] = {"fileId": artifact_id}
    else:
        copy_in[spec.source_filename] = {"content": source}
    request: dict[str, Any] = {
        "cmd": [
            {
                "args": [
                    *execution_profile.shell,
                    *spec.run_argv,
                    ">",
                    output_paths[0],
                    "2>",
                    output_paths[1],
                ],
                "env": list(execution_profile.run_env),
                # Windows 沙箱要求恰好三个标准句柄；实际输出由 cmd 重定向到文件。
                "files": [
                    {"fileId": input_file_id},
                    {"name": "stdout", "max": stderr_max},
                    {"name": "stderr", "max": stderr_max},
                ],
                "copyIn": copy_in,
                "copyOutCached": list(output_paths),
                "copyOutMax": copy_out_max,
                "cpuLimit": limits["cpu_ms"] * 1_000_000,
                "clockLimit": limits["wall_ms"] * 1_000_000,
                "memoryLimit": limits["memory_bytes"],
                "procLimit": settings.judge_run_proc_limit,
            }
        ]
    }
    out_id: str | None = None
    err_id: str | None = None
    try:
        result = await client.run(request)
        out_id = _pick_file_id(result, (output_paths[0],))
        err_id = _pick_file_id(result, (output_paths[1],))
        if out_id is None:
            if _has_size_error(result) or result.status == "Output Limit Exceeded":
                return (
                    "OLE",
                    ns_to_ms(result.time_ns),
                    ns_to_ms(result.run_time_ns),
                    result.memory_bytes,
                    None,
                    None,
                )
            if result.status == "Accepted" and result.exit_status == 0:
                raise InfrastructureError("JUDGE_OUTPUT_MISSING", "沙箱未返回 stdout 文件")
            actual = b""
        else:
            actual = await client.download_file(out_id)
        # stderr 不参与判定，不下载；finally 仍按缓存 ID 清理。
        if result.status == "Output Limit Exceeded" or len(actual) > output_bytes:
            return (
                "OLE",
                ns_to_ms(result.time_ns),
                ns_to_ms(result.run_time_ns),
                result.memory_bytes,
                None,
                None,
            )
        verdict, exit_code, signal, memory = _map_run_result(
            result, actual, expected, ctx.version.checker, output_bytes
        )
        return (
            verdict,
            ns_to_ms(result.time_ns),
            ns_to_ms(result.run_time_ns),
            memory,
            exit_code,
            signal,
        )
    finally:
        for file_id in (out_id, err_id, input_file_id):
            if file_id:
                await client.delete_file(file_id)


def _has_size_error(result: JudgeResult) -> bool:
    return any(err.type == "CopyOutSizeExceeded" for err in result.file_errors)


def _read_case_file(storage_key: str, rel_path: str) -> bytes:
    try:
        return read_test_file(storage_key, rel_path)
    except AppError as exc:
        raise DeterministicError(
            "TEST_DATA_MISSING", f"测试数据缺失: {rel_path} ({exc.code})"
        ) from exc


async def _write_case_result(
    run_id: int,
    token: str,
    case: TestCase,
    verdict: str,
    cpu_ms: int,
    wall_ms: int,
    memory_bytes: int | None,
    exit_code: int | None,
    signal: int | None,
) -> bool:
    async with session_scope() as db:
        submission_id = await _submission_id_for_run(db, run_id)
        if submission_id is None:
            return False
        if _pre_case_write_lock_hook is not None:
            await _pre_case_write_lock_hook()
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
        if _post_case_write_lock_hook is not None:
            await _post_case_write_lock_hook()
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


async def _write_skipped(run_id: int, token: str, cases: list[TestCase]) -> bool:
    for case in cases:
        if not await _write_case_result(run_id, token, case, "SKIPPED", 0, 0, 0, None, None):
            return False
    return True


async def _finish(
    run_id: int,
    token: str,
    verdict: str,
    *,
    compile_log: str | None = None,
    compile_log_truncated: bool = False,
    internal_error_code: str | None = None,
) -> bool:
    async with session_scope() as db:
        submission_id = await _submission_id_for_run(db, run_id)
        if submission_id is None:
            return False
        if _pre_publish_lock_hook is not None:
            await _pre_publish_lock_hook()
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
