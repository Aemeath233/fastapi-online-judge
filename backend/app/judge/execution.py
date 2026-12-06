"""平台执行配置：把编译/运行命令、工作路径、环境、产物与输出收集集中到两套配置。

Linux 使用提交绑定的 language_profile 命令与 /w，并支持可选的原生文件描述符收集；
Windows 原生模式使用平台专用 C++17/Python 命令，
通过 cmd 重定向到文件后以 copyOutCached 取回原始字节。
"""

from __future__ import annotations

import ntpath
import shutil
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from app.core.config import Settings, get_settings
from app.models import LanguageProfile


@dataclass(frozen=True, slots=True)
class LanguageSpec:
    source_filename: str
    artifact_name: str | None
    compile_argv: tuple[str, ...]
    run_argv: tuple[str, ...]

    @classmethod
    def from_profile(cls, profile: LanguageProfile) -> LanguageSpec:
        return cls(
            source_filename=profile.source_filename,
            artifact_name=profile.artifact_name,
            compile_argv=tuple(profile.compile_argv),
            run_argv=tuple(profile.run_argv),
        )


@dataclass(frozen=True, slots=True)
class ExecutionProfile:
    name: Literal["linux", "windows"]
    compile_env: tuple[str, ...]
    run_env: tuple[str, ...]
    shell: tuple[str, ...]
    output_paths: tuple[str, str]
    languages: Mapping[str, LanguageSpec]

    def language_spec(self, profile: LanguageProfile) -> LanguageSpec:
        if self.name == "linux":
            # Linux 始终执行提交绑定的语言版本，避免按 language_key 覆盖历史命令。
            return LanguageSpec.from_profile(profile)
        spec = self.languages.get(profile.language_key)
        if spec is not None:
            return spec
        # Windows 未内置的语言仍沿用数据库配置，便于本机扩展。
        return LanguageSpec.from_profile(profile)

    def artifact_destination(self, spec: LanguageSpec) -> str | None:
        """运行阶段产物在沙箱中的落位。"""
        artifact = spec.artifact_name
        if not artifact:
            return None
        if self.name == "linux":
            return artifact if artifact.startswith("/") else f"/w/{artifact}"
        return artifact


def _windows_tool_path(compiler: str) -> str:
    compiler_dir = ntpath.dirname(compiler)
    candidates = [p for p in (compiler_dir, r"C:\Windows\System32", r"C:\Windows") if p]
    return ";".join(candidates)


def build_execution_profile(
    platform: Literal["linux", "windows"], settings: Settings | None = None
) -> ExecutionProfile:
    settings = settings or get_settings()
    if platform == "windows":
        compiler = settings.oj_windows_gpp or shutil.which("g++") or "g++.exe"
        python = settings.oj_windows_python or sys.executable
        env = (
            f"PATH={_windows_tool_path(compiler)}",
            r"SystemRoot=C:\Windows",
            "PYTHONIOENCODING=utf-8",
            "PYTHONUNBUFFERED=1",
        )
        return ExecutionProfile(
            name="windows",
            compile_env=env,
            run_env=env,
            # 不用 /S：/S 会剥掉命令首尾引号，导致含空格的解释器路径被拆开。
            shell=(r"C:\Windows\System32\cmd.exe", "/d", "/c"),
            output_paths=("__oj_stdout.bin", "__oj_stderr.bin"),
            languages={
                "cpp17": LanguageSpec(
                    source_filename="main.cpp",
                    artifact_name="main.exe",
                    compile_argv=(
                        compiler,
                        "main.cpp",
                        "-std=c++17",
                        "-O2",
                        "-pipe",
                        "-o",
                        "main.exe",
                    ),
                    run_argv=("main.exe",),
                ),
                "python3": LanguageSpec(
                    source_filename="main.py",
                    artifact_name=None,
                    compile_argv=(python, "-m", "py_compile", "main.py"),
                    run_argv=(python, "main.py"),
                ),
            },
        )

    return ExecutionProfile(
        name="linux",
        compile_env=("PATH=/usr/bin:/bin", "HOME=/tmp"),
        run_env=("PATH=/usr/bin:/bin", "HOME=/tmp"),
        shell=("/bin/sh", "-c"),
        output_paths=("/w/.out", "/w/.err"),
        # Linux 不在平台配置中内置语言命令，全部来自提交绑定的 language_profile。
        languages={},
    )


@dataclass(slots=True)
class LinuxStdio:
    args: list[str]
    files: list[dict[str, int | str]]
    stdout_names: tuple[str, ...]
    stderr_names: tuple[str, ...]


def build_linux_stdio(
    execution: ExecutionProfile,
    spec: LanguageSpec,
    input_id: str,
    output_limit: int,
    stderr_limit: int,
    *,
    native: bool,
) -> LinuxStdio:
    """v1.14.0 named fd collectors can be returned as cached binary files."""
    if native:
        return LinuxStdio(
            list(spec.run_argv),
            [
                {"fileId": input_id},
                {"name": "stdout", "max": output_limit + 1},
                {"name": "stderr", "max": max(stderr_limit, output_limit * 3)},
            ],
            ("stdout",),
            ("stderr",),
        )
    out, err = execution.output_paths
    blocks = max(2, output_limit * 3 // 1024)
    wrapper = f'ulimit -f {blocks}; exec "$0" "$@" >/w/.out 2>/w/.err'
    return LinuxStdio(
        [*execution.shell, wrapper, *spec.run_argv],
        [{"fileId": input_id}],
        (out, ".out", "w/.out"),
        (err, ".err", "w/.err"),
    )


def detect_platform(settings: Settings | None = None) -> Literal["linux", "windows"]:
    return (settings or get_settings()).oj_judge_platform


def supports_language(key: str) -> bool:
    return key != "java21" or detect_platform() == "linux"


def get_execution_profile(settings: Settings | None = None) -> ExecutionProfile:
    return build_execution_profile(detect_platform(settings), settings)
