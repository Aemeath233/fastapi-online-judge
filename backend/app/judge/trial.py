"""Run only public sample inputs or the caller's input in the normal sandbox."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.core.config import get_settings
from app.judge.client import GoJudgeClient, create_client
from app.judge.compare import ns_to_ms
from app.judge.execution import build_linux_stdio, get_execution_profile
from app.judge.runner import (
    InfrastructureError,
    _has_size_error,
    _map_run_result,
    _merge_limits,
    _pick_file_id,
    compile_source,
)
from app.models import LanguageProfile, ProblemVersion
from app.schemas.trial_run import TrialCase, TrialMode, TrialRunResult
from app.services.problem_service import load_samples

_PREVIEW_BYTES = 8192


def _preview(source: bytes) -> str:
    return source[:_PREVIEW_BYTES].decode("utf-8", errors="replace")


async def _run_trial_case(
    client: GoJudgeClient,
    profile: LanguageProfile,
    source: str,
    artifact_id: str | None,
    limits: dict[str, int],
    ordinal: int,
    input_: str,
    expected: str | None,
    checker: str,
) -> TrialCase:
    settings = get_settings()
    execution = get_execution_profile()
    spec = execution.language_spec(profile)
    input_bytes = input_.encode()
    input_id = await client.upload_file("trial.in", input_bytes)
    cached_ids = {input_id}
    output_limit = limits["output_bytes"]
    try:
        output_path, error_path = execution.output_paths
        output_names: tuple[str, ...]
        error_names: tuple[str, ...]
        files: list[Any]
        if execution.name == "windows":
            args = [*execution.shell, *spec.run_argv, ">", output_path, "2>", error_path]
            files = [
                {"fileId": input_id},
                {"name": "stdout", "max": 65536},
                {"name": "stderr", "max": 65536},
            ]
            output_names, error_names = (output_path,), (error_path,)
        else:
            stdio = build_linux_stdio(
                execution, spec, input_id, output_limit, settings.judge_stderr_bytes,
                native=settings.judge_linux_native_stdio,
            )
            args, files = stdio.args, stdio.files
            output_names, error_names = stdio.stdout_names, stdio.stderr_names

        destination = execution.artifact_destination(spec)
        copy_in = (
            {destination: {"fileId": artifact_id}}
            if artifact_id and destination
            else {spec.source_filename: {"content": source}}
        )
        result = await client.run(
            {
                "cmd": [
                    {
                        "args": args,
                        "env": list(execution.run_env),
                        "files": files,
                        "copyIn": copy_in,
                        "copyOutCached": [output_names[0], error_names[0]],
                        "copyOutMax": output_limit * 2 + 65536,
                        "cpuLimit": limits["cpu_ms"] * 1_000_000,
                        "clockLimit": limits["wall_ms"] * 1_000_000,
                        "memoryLimit": limits["memory_bytes"],
                        "procLimit": settings.judge_run_proc_limit,
                    }
                ]
            }
        )
        cached_ids.update(result.file_ids.values())
        stdout_id = _pick_file_id(result, output_names)
        stderr_id = _pick_file_id(result, error_names)
        stdout = await client.download_file(stdout_id) if stdout_id else b""
        stderr = await client.download_file(stderr_id) if stderr_id else b""
        if result.accepted and stdout_id is None and not _has_size_error(result):
            raise InfrastructureError("JUDGE_OUTPUT_MISSING", "沙箱未返回输出")
        answer = expected.encode() if expected is not None else stdout
        verdict = (
            "OLE"
            if _has_size_error(result)
            else _map_run_result(result, stdout, answer, checker, output_limit)[0]
        )
        status = {
            "AC": "MATCH" if expected is not None else "OK",
            "WA": "MISMATCH",
            "RE": "RE",
            "TLE": "TLE",
            "MLE": "MLE",
            "OLE": "OLE",
        }[verdict]
        return TrialCase.model_validate(
            {
                "ordinal": ordinal,
                "input": _preview(input_bytes),
                "expected": _preview(answer) if expected is not None else None,
                "stdout": _preview(stdout),
                "stderr": _preview(stderr),
                "status": status,
                "time_ms": ns_to_ms(result.time_ns),
                "truncated": any(
                    len(value) > _PREVIEW_BYTES for value in (input_bytes, answer, stdout, stderr)
                ),
            }
        )
    finally:
        for file_id in cached_ids:
            await client.delete_file(file_id)


async def execute_trial(
    trial_id: UUID,
    mode: TrialMode,
    profile: LanguageProfile,
    version: ProblemVersion,
    source: str,
    custom_input: str,
    *,
    sample_ordinal: int | None = None,
) -> TrialRunResult:
    limits = _merge_limits(version.limits, profile.defaults)
    limits["wall_ms"] = min(3000, limits["wall_ms"])
    limits["cpu_ms"] = min(limits["cpu_ms"], limits["wall_ms"])
    limits["output_bytes"] = min(65536, limits["output_bytes"])
    cases: list[tuple[int, str, str | None]] = (
        [
            (sample.ordinal, sample.input, sample.output)
            for sample in load_samples(version.samples)
            if sample_ordinal is None or sample.ordinal == sample_ordinal
        ]
        if mode == "samples"
        else [(1, custom_input, None)]
    )
    async with create_client() as client:
        compiled = await compile_source(client, profile, source)
        if not compiled.ok:
            return TrialRunResult(
                id=trial_id,
                mode=mode,
                state="COMPILE_ERROR",
                compile_output=_preview(compiled.log.encode(errors="replace")),
            )
        try:
            results = [
                await _run_trial_case(
                    client,
                    profile,
                    source,
                    compiled.artifact_id,
                    limits,
                    ordinal,
                    input_,
                    expected,
                    version.checker,
                )
                for ordinal, input_, expected in cases
            ]
        finally:
            if compiled.artifact_id:
                await client.delete_file(compiled.artifact_id)
    return TrialRunResult(id=trial_id, mode=mode, state="FINISHED", cases=results)
