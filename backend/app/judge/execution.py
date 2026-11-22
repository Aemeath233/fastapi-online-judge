"""平台执行配置：把编译/运行命令、工作路径、环境、产物与输出收集集中到两套配置。

Linux 走 go-judge 的 `/w` 沙箱工作目录、POSIX shell 输出重定向与 ulimit；
Windows 走 go-judge 的临时工作目录、相对文件名、原生进程环境与 `files` 收集。
语言 profile 的数据库字段仍保留为未知语言的兼容回退。
"""

from __future__ import annotations

import os
import shutil
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from app.models import LanguageProfile


@dataclass(frozen=True, slots=True)
class LanguageSpec:
    source_filename: str
    artifact_name: str | None
    compile_argv: tuple[str, ...]
    run_argv: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ExecutionProfile:
    name: Literal["linux", "windows"]
    compile_env: tuple[str, ...]
    run_env: tuple[str, ...]
    output_mode: Literal["copy_out", "files"]
    output_paths: tuple[str, str]
    run_artifact_path: str | None
    languages: Mapping[str, LanguageSpec]

    def language_spec(self, profile: LanguageProfile) -> LanguageSpec:
        spec = self.languages.get(profile.language_key)
        if spec is not None:
            return spec
        # 兼容未知/自定义语言：沿用数据库中的 Linux 命令（与旧行为一致）。
        return LanguageSpec(
            source_filename=profile.source_filename,
            artifact_name=profile.artifact_name,
            compile_argv=tuple(profile.compile_argv),
            run_argv=tuple(profile.run_argv),
        )


def _windows_tool_path(compiler: str) -> str:
    compiler_dir = os.path.dirname(compiler)
    candidates = [p for p in (compiler_dir, r"C:\Windows\System32", r"C:\Windows") if p]
    return ";".join(candidates)


def build_execution_profile(platform: str) -> ExecutionProfile:
    if platform == "windows":
        compiler = os.environ.get("OJ_WINDOWS_GPP") or shutil.which("g++") or "g++.exe"
        python = os.environ.get("OJ_WINDOWS_PYTHON") or sys.executable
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
            output_mode="files",
            output_paths=("stdout", "stderr"),
            run_artifact_path="main.exe",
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
        output_mode="copy_out",
        output_paths=("/w/.out", "/w/.err"),
        run_artifact_path="/w/main",
        languages={
            "cpp17": LanguageSpec(
                source_filename="main.cpp",
                artifact_name="main",
                compile_argv=(
                    "/usr/bin/g++",
                    "main.cpp",
                    "-std=c++17",
                    "-O2",
                    "-pipe",
                    "-o",
                    "main",
                ),
                run_argv=("/w/main",),
            ),
            "python3": LanguageSpec(
                source_filename="main.py",
                artifact_name=None,
                compile_argv=("/usr/bin/python3", "-m", "py_compile", "main.py"),
                run_argv=("/usr/bin/python3", "main.py"),
            ),
        },
    )


def detect_platform() -> str:
    override = os.environ.get("OJ_JUDGE_PLATFORM")
    if override in ("linux", "windows"):
        return override
    return "windows" if sys.platform == "win32" else "linux"


def get_execution_profile() -> ExecutionProfile:
    return build_execution_profile(detect_platform())
