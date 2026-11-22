"""平台执行配置：Linux/Windows 两套命令、路径、环境与输出收集。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.judge.execution import build_execution_profile, detect_platform


def _profile(language_key: str) -> SimpleNamespace:
    return SimpleNamespace(
        language_key=language_key,
        source_filename="fallback.txt",
        artifact_name=None,
        compile_argv=["fallback-compile"],
        run_argv=["fallback-run"],
    )


def test_linux_profile_keeps_copy_out_and_w_workdir() -> None:
    profile = build_execution_profile("linux")
    assert profile.output_mode == "copy_out"
    assert profile.output_paths == ("/w/.out", "/w/.err")
    assert profile.run_artifact_path == "/w/main"
    assert "HOME=/tmp" in profile.run_env

    cpp = profile.language_spec(_profile("cpp17"))
    assert cpp.artifact_name == "main"
    assert cpp.run_argv == ("/w/main",)
    assert cpp.compile_argv[-1] == "main"

    python = profile.language_spec(_profile("python3"))
    assert python.artifact_name is None
    assert python.run_argv == ("/usr/bin/python3", "main.py")


def test_windows_profile_uses_native_files_and_exe_artifact() -> None:
    profile = build_execution_profile("windows")
    assert profile.output_mode == "files"
    assert profile.output_paths == ("stdout", "stderr")
    assert profile.run_artifact_path == "main.exe"
    assert any(env.startswith("PATH=") and "Windows" in env for env in profile.run_env)
    assert any(env.startswith("SystemRoot=") for env in profile.run_env)

    cpp = profile.language_spec(_profile("cpp17"))
    assert cpp.artifact_name == "main.exe"
    assert cpp.compile_argv[-2:] == ("-o", "main.exe")
    assert cpp.run_argv == ("main.exe",)

    python = profile.language_spec(_profile("python3"))
    assert python.artifact_name is None
    assert python.source_filename == "main.py"


def test_unknown_language_falls_back_to_database_profile() -> None:
    profile = build_execution_profile("linux")
    spec = profile.language_spec(_profile("custom"))
    assert spec.source_filename == "fallback.txt"
    assert spec.compile_argv == ("fallback-compile",)
    assert spec.run_argv == ("fallback-run",)


def test_platform_detection_honors_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OJ_JUDGE_PLATFORM", "windows")
    assert detect_platform() == "windows"
    monkeypatch.setenv("OJ_JUDGE_PLATFORM", "linux")
    assert detect_platform() == "linux"
