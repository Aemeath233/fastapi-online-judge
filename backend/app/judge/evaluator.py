"""Map the sandbox response and original output bytes to a judge verdict."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.core.config import get_settings
from app.core.errors import AppError
from app.judge.attempt import AttemptContext
from app.judge.client import GoJudgeClient, JudgeResult
from app.judge.compare import ns_to_ms, verdict_for
from app.judge.compiler import _pick_file_id
from app.judge.errors import DeterministicError, InfrastructureError
from app.judge.execution import ExecutionProfile, build_linux_stdio
from app.models import TestCase
from app.storage import read_test_file

CaseResult = tuple[str, int, int, int | None, int | None, int | None]
CaseReader = Callable[[str, str], bytes]
settings = get_settings()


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


def _has_size_error(result: JudgeResult) -> bool:
    return any(err.type == "CopyOutSizeExceeded" for err in result.file_errors)


async def run_case(
    execution_profile: ExecutionProfile,
    _read_case_file: CaseReader,
    client: GoJudgeClient, ctx: AttemptContext, artifact_id: str | None, source: str, case: TestCase
) -> CaseResult:
    if execution_profile.name == "windows":
        return await _run_case_windows(
        execution_profile, _read_case_file, client, ctx, artifact_id, source, case,
    )
    return await _run_case_copy_out(
        execution_profile, _read_case_file, client, ctx, artifact_id, source, case,
    )


async def _run_case_copy_out(
    execution_profile: ExecutionProfile,
    _read_case_file: CaseReader,
    client: GoJudgeClient, ctx: AttemptContext, artifact_id: str | None, source: str, case: TestCase
) -> CaseResult:
    """Linux: retain binary stdout; the configurable collectors replace wrapper redirection."""
    spec = execution_profile.language_spec(ctx.profile)
    limits = ctx.limits
    input_bytes = _read_case_file(ctx.storage_key, case.input_key)
    expected = _read_case_file(ctx.storage_key, case.answer_key)
    input_file_id = await client.upload_file(f"case-{case.id}.in", input_bytes)
    output_bytes = limits["output_bytes"]
    stderr_limit = settings.judge_stderr_bytes
    copy_out_max = max(output_bytes * 2 + 65536, stderr_limit + 65536)
    stdio = build_linux_stdio(
        execution_profile, spec, input_file_id, output_bytes, stderr_limit,
        native=settings.judge_linux_native_stdio,
    )

    copy_in: dict[str, Any] = {}
    destination = execution_profile.artifact_destination(spec)
    if artifact_id and destination:
        copy_in[destination] = {"fileId": artifact_id}
    else:
        copy_in[spec.source_filename] = {"content": source}
    request: dict[str, Any] = {
        "cmd": [
            {
                "args": stdio.args,
                "env": list(execution_profile.run_env),
                "files": stdio.files,
                "copyIn": copy_in,
                "copyOutCached": [stdio.stdout_names[0], stdio.stderr_names[0]],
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
        out_id = _pick_file_id(result, stdio.stdout_names)
        err_id = _pick_file_id(result, stdio.stderr_names)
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
    execution_profile: ExecutionProfile,
    _read_case_file: CaseReader,
    client: GoJudgeClient, ctx: AttemptContext, artifact_id: str | None, source: str, case: TestCase
) -> CaseResult:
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


def read_case_file(storage_key: str, rel_path: str) -> bytes:
    try:
        return read_test_file(storage_key, rel_path)
    except AppError as exc:
        raise DeterministicError(
            "TEST_DATA_MISSING", f"测试数据缺失: {rel_path} ({exc.code})"
        ) from exc
