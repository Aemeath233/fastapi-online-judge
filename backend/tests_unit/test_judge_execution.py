"""平台执行配置：Settings 选择、两套命令与 Linux 历史语言配置。"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.core.config import Settings
from app.judge import runner
from app.judge.client import JudgeProtocolError, JudgeResult
from app.judge.execution import build_execution_profile, detect_platform

WINDOWS_GPP = r"C:\Tools\mingw64\bin\g++.exe"
WINDOWS_PYTHON = r"C:\Python312\python.exe"


@pytest.fixture(autouse=True)
def _clear_platform_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("OJ_JUDGE_PLATFORM", "OJ_WINDOWS_GPP", "OJ_WINDOWS_PYTHON"):
        monkeypatch.delenv(key, raising=False)


def _profile(language_key: str, **overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        "language_key": language_key,
        "source_filename": "fallback.txt",
        "artifact_name": None,
        "compile_argv": ["fallback-compile"],
        "run_argv": ["fallback-run"],
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_settings_default_to_linux_without_env_file() -> None:
    settings = Settings(_env_file=None)
    assert settings.oj_judge_platform == "linux"
    assert detect_platform(settings) == "linux"

    profile = build_execution_profile("linux", settings)
    assert profile.name == "linux"
    assert profile.shell == ("/bin/sh", "-c")
    assert profile.output_paths == ("/w/.out", "/w/.err")
    # Linux 的语言命令必须来自提交绑定的 language_profile。
    assert profile.languages == {}


def test_env_file_sets_windows_platform_and_tool_paths(tmp_path) -> None:
    env_file = tmp_path / "judge.env"
    env_file.write_text(
        f"OJ_JUDGE_PLATFORM=windows\n"
        f"OJ_WINDOWS_GPP={WINDOWS_GPP}\n"
        f"OJ_WINDOWS_PYTHON={WINDOWS_PYTHON}\n",
        encoding="utf-8",
    )
    settings = Settings(_env_file=env_file)
    assert settings.oj_judge_platform == "windows"
    assert detect_platform(settings) == "windows"

    profile = build_execution_profile("windows", settings)
    cpp = profile.language_spec(_profile("cpp17"))
    python = profile.language_spec(_profile("python3"))
    assert cpp.compile_argv[0] == WINDOWS_GPP
    assert cpp.artifact_name == "main.exe"
    assert python.compile_argv[0] == WINDOWS_PYTHON
    assert python.run_argv == (WINDOWS_PYTHON, "main.py")
    compiler_dir = WINDOWS_GPP.rsplit("\\", 1)[0]
    assert f"PATH={compiler_dir};C:\\Windows\\System32;C:\\Windows" in profile.run_env
    assert r"SystemRoot=C:\Windows" in profile.run_env
    assert profile.shell[-1] == "/c"


def test_process_env_overrides_env_file(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / "judge.env"
    env_file.write_text("OJ_JUDGE_PLATFORM=windows\n", encoding="utf-8")
    monkeypatch.setenv("OJ_JUDGE_PLATFORM", "linux")
    assert Settings(_env_file=env_file).oj_judge_platform == "linux"


def test_empty_platform_value_falls_back_to_linux(tmp_path) -> None:
    env_file = tmp_path / "judge.env"
    env_file.write_text("OJ_JUDGE_PLATFORM=\n", encoding="utf-8")
    assert Settings(_env_file=env_file).oj_judge_platform == "linux"


def test_linux_uses_bound_language_profile_not_key_defaults() -> None:
    profile = build_execution_profile("linux", Settings(_env_file=None))
    legacy = _profile(
        "cpp17",
        source_filename="legacy.cpp",
        artifact_name="legacy.bin",
        compile_argv=["/usr/bin/g++", "legacy.cpp", "-O1", "-o", "legacy.bin"],
        run_argv=["/w/legacy.bin", "--legacy"],
    )
    spec = profile.language_spec(legacy)
    assert spec.source_filename == "legacy.cpp"
    assert spec.artifact_name == "legacy.bin"
    assert spec.compile_argv == ("/usr/bin/g++", "legacy.cpp", "-O1", "-o", "legacy.bin")
    assert spec.run_argv == ("/w/legacy.bin", "--legacy")
    assert profile.artifact_destination(spec) == "/w/legacy.bin"


def test_windows_keeps_platform_commands_and_falls_back_for_unknown() -> None:
    profile = build_execution_profile("windows", Settings(_env_file=None))
    cpp = profile.language_spec(_profile("cpp17"))
    assert cpp.compile_argv[0] != "fallback-compile"
    assert cpp.artifact_name == "main.exe"
    assert profile.artifact_destination(cpp) == "main.exe"

    custom = profile.language_spec(_profile("custom"))
    assert custom.compile_argv == ("fallback-compile",)
    assert custom.run_argv == ("fallback-run",)


class _RecordingClient:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.deleted: list[str] = []

    async def run(self, request: dict[str, Any]) -> JudgeResult:
        self.requests.append(request)
        cmd = request["cmd"][0]
        if cmd["args"][0] == "/usr/bin/g++":
            artifact = cmd["copyOutCached"][0]
            return JudgeResult(status="Accepted", file_ids={artifact: "artifact-1"})
        return JudgeResult(
            status="Accepted",
            file_ids={"/w/.out": "out-1", "/w/.err": "err-1"},
        )

    async def upload_file(self, name: str, content: bytes) -> str:
        return "input-1"

    async def download_file(self, file_id: str) -> bytes:
        return b"ok\n" if file_id == "out-1" else b""

    async def delete_file(self, file_id: str) -> None:
        self.deleted.append(file_id)


async def test_linux_worker_requests_use_each_bound_profile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        runner, "execution_profile", build_execution_profile("linux", Settings(_env_file=None))
    )
    monkeypatch.setattr(runner, "_read_case_file", lambda storage_key, rel_path: b"ok\n")
    client = _RecordingClient()
    case = SimpleNamespace(id=1, input_key="001.in", answer_key="001.out", ordinal=1)
    profiles = [
        ("legacy-a.cpp", "legacy-a.bin", "-O1", "/w/legacy-a.bin"),
        ("legacy-b.cpp", "legacy-b.bin", "-O0", "/w/legacy-b.bin"),
    ]
    for index, (source_name, artifact, opt, run_path) in enumerate(profiles):
        profile = _profile(
            "cpp17",
            source_filename=source_name,
            artifact_name=artifact,
            compile_argv=["/usr/bin/g++", source_name, opt, "-o", artifact],
            run_argv=[run_path, f"--variant={index}"],
        )
        ctx = SimpleNamespace(
            profile=profile,
            submission=SimpleNamespace(source_code="int main(){}"),
            version=SimpleNamespace(checker="tokens"),
            limits={"cpu_ms": 1000, "wall_ms": 2000, "memory_bytes": 65536, "output_bytes": 1024},
            storage_key="suite",
        )
        compiled = await runner._compile(client, ctx, ctx.submission.source_code)
        assert compiled.ok and compiled.artifact_id == "artifact-1"
        compile_request = client.requests[-1]["cmd"][0]
        assert compile_request["args"] == ["/usr/bin/g++", source_name, opt, "-o", artifact]
        assert compile_request["copyIn"] == {source_name: {"content": "int main(){}"}}
        assert compile_request["copyOutCached"] == [artifact]

        verdict, *_ = await runner._run_case(
            client, ctx, compiled.artifact_id, "int main(){}", case
        )
        assert verdict == "AC"
        run_request = client.requests[-1]["cmd"][0]
        assert run_request["copyIn"] == {run_path: {"fileId": "artifact-1"}}
        assert run_request["args"][3:] == [run_path, f"--variant={index}"]
        assert run_request["copyOutCached"] == ["/w/.out", "/w/.err"]


class _WindowsStderrClient:
    def __init__(self) -> None:
        self.downloaded: list[str] = []
        self.deleted: list[str] = []
        self.requests: list[dict[str, Any]] = []

    async def run(self, request: dict[str, Any]) -> JudgeResult:
        self.requests.append(request)
        return JudgeResult(
            status="Accepted",
            exit_status=0,
            file_ids={"__oj_stdout.bin": "out-1", "__oj_stderr.bin": "err-1"},
        )

    async def upload_file(self, name: str, content: bytes) -> str:
        return "input-1"

    async def download_file(self, file_id: str) -> bytes:
        if file_id == "err-1":
            raise JudgeProtocolError("stderr 不应被下载")
        self.downloaded.append(file_id)
        return b"ok\n"

    async def delete_file(self, file_id: str) -> None:
        self.deleted.append(file_id)


async def test_windows_downloads_only_stdout_and_deletes_stderr_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        runner,
        "execution_profile",
        build_execution_profile("windows", Settings(_env_file=None)),
    )
    monkeypatch.setattr(runner, "_read_case_file", lambda storage_key, rel_path: b"ok\n")
    client = _WindowsStderrClient()
    ctx = SimpleNamespace(
        profile=_profile(
            "custom",
            source_filename="main.py",
            run_argv=[WINDOWS_PYTHON, "main.py"],
        ),
        submission=SimpleNamespace(source_code="print('ok')"),
        version=SimpleNamespace(checker="tokens"),
        limits={"cpu_ms": 1000, "wall_ms": 2000, "memory_bytes": 65536, "output_bytes": 1024},
        storage_key="suite",
    )
    case = SimpleNamespace(id=1, input_key="001.in", answer_key="001.out", ordinal=1)

    verdict, *_ = await runner._run_case(client, ctx, None, "print('ok')", case)

    assert verdict == "AC"
    assert client.downloaded == ["out-1"]
    assert sorted(client.deleted) == ["err-1", "input-1", "out-1"]
    run_request = client.requests[0]["cmd"][0]
    assert "/s" not in run_request["args"]
    assert run_request["args"][3:5] == [WINDOWS_PYTHON, "main.py"]
    assert run_request["copyOutCached"] == ["__oj_stdout.bin", "__oj_stderr.bin"]


async def test_opt_in_native_linux_stdio_preserves_raw_output_and_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner.settings, "judge_linux_native_stdio", True)
    monkeypatch.setattr(
        runner, "execution_profile", build_execution_profile("linux", Settings(_env_file=None))
    )
    monkeypatch.setattr(runner, "_read_case_file", lambda storage_key, path: b"ok\n")

    class NativeClient(_RecordingClient):
        async def run(self, request: dict[str, Any]) -> JudgeResult:
            self.requests.append(request)
            return JudgeResult(status="Accepted", file_ids={"stdout": "out-1", "stderr": "err-1"})

    client = NativeClient()
    limits = {"cpu_ms": 1000, "wall_ms": 2000, "memory_bytes": 65536, "output_bytes": 1024}
    argv = ["/usr/bin/python3", "main.py"]
    ctx = SimpleNamespace(
        profile=_profile("python3", source_filename="main.py", run_argv=argv),
        version=SimpleNamespace(checker="exact"), limits=limits, storage_key="suite",
    )
    case = SimpleNamespace(id=1, input_key="001.in", answer_key="001.out", ordinal=1)
    verdict, *_ = await runner._run_case(client, ctx, None, "print('ok')", case)
    assert verdict == "AC"
    cmd = client.requests[0]["cmd"][0]
    assert cmd["args"] == argv
    assert cmd["files"][:2] == [{"fileId": "input-1"}, {"name": "stdout", "max": 1025}]
    assert cmd["copyOutCached"] == ["stdout", "stderr"]
    assert cmd["cpuLimit"] == 1_000_000_000 and cmd["clockLimit"] == 2_000_000_000
    assert cmd["memoryLimit"] == 65536 and cmd["procLimit"] > 0
    assert sorted(client.deleted) == ["err-1", "input-1", "out-1"]
