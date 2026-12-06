"""Compile a bound language version and retain a bounded diagnostic/artefact."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.core.config import get_settings
from app.judge.client import GoJudgeClient, JudgeResult
from app.judge.errors import DeterministicError
from app.judge.execution import ExecutionProfile
from app.models import LanguageProfile

settings = get_settings()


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
    raw = log.encode("utf-8", errors="replace")
    if len(raw) > limit:
        return raw[:limit].decode("utf-8", errors="ignore"), True
    return log, False


@dataclass(slots=True)
class CompileOutcome:
    ok: bool
    artifact_id: str | None
    log: str
    truncated: bool


async def compile_with_profile(
    client: GoJudgeClient,
    execution_profile: ExecutionProfile,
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
