"""测试替身：仅在测试环境替换 go-judge 客户端（生产路径始终连接真实沙箱）。

按请求类型区分编译与逐点运行；脚本化返回状态、输出字节与 fileId，
用于覆盖 outbox 投递、Worker 恢复、attempt/代际与结果发布等可靠性路径。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.judge.client import FileError, JudgeResult, JudgeUnavailable


@dataclass
class CompileSpec:
    status: str = "Accepted"
    exit_status: int = 0
    stdout: str = ""
    stderr: str = ""
    artifact: bool = True


@dataclass
class CaseSpec:
    status: str = "Accepted"
    exit_status: int = 0
    stdout: bytes = b""
    stderr: bytes = b""
    memory: int = 1024
    time_ns: int = 1_000_000
    run_time_ns: int = 2_000_000
    size_error: bool = False


@dataclass
class FakeJudge:
    compile_specs: list[CompileSpec] = field(default_factory=lambda: [CompileSpec()])
    case_specs: list[CaseSpec] = field(default_factory=lambda: [CaseSpec()])
    run_errors: list[Exception] = field(default_factory=list)
    file_store: dict[str, bytes] = field(default_factory=dict)
    deleted: list[str] = field(default_factory=list)
    compile_calls: int = 0
    case_calls: int = 0
    requests: list[dict[str, Any]] = field(default_factory=list)
    _ids: int = 0

    async def __aenter__(self) -> FakeJudge:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def version(self) -> str:
        return "v1.14.0-fake"

    def _new_id(self, prefix: str) -> str:
        self._ids += 1
        return f"{prefix}-{self._ids}"

    async def run(self, request: dict[str, Any]) -> JudgeResult:
        self.requests.append(request)
        if self.run_errors:
            error = self.run_errors.pop(0)
            raise error
        cmd = request["cmd"][0]
        args = [str(a) for a in cmd.get("args", [])]
        is_compile = bool(args) and args[0] in ("/usr/bin/g++", "/usr/bin/python3")
        if is_compile:
            spec = self._next_compile()
            self.compile_calls += 1
            file_ids: dict[str, str] = {}
            if spec.status == "Accepted" and spec.exit_status == 0 and spec.artifact:
                file_id = self._new_id("artifact")
                self.file_store[file_id] = b"binary"
                file_ids["main"] = file_id
            return JudgeResult(
                status=spec.status,
                exit_status=spec.exit_status,
                files={"stdout": spec.stdout, "stderr": spec.stderr},
                file_ids=file_ids,
                time_ns=10_000_000,
                run_time_ns=20_000_000,
                memory_bytes=10_000_000,
            )
        spec = self._next_case()
        self.case_calls += 1
        file_ids = {}
        file_errors = []
        if spec.size_error:
            file_errors = [
                FileError(name="/w/.out", type="CopyOutSizeExceeded", message="too large")
            ]
            file_ids["/w/.err"] = self._store("err", spec.stderr)
        else:
            file_ids["/w/.out"] = self._store("out", spec.stdout)
            file_ids["/w/.err"] = self._store("err", spec.stderr)
        return JudgeResult(
            status=spec.status,
            exit_status=spec.exit_status,
            files={},
            file_ids=file_ids,
            file_errors=file_errors,
            time_ns=spec.time_ns,
            memory_bytes=spec.memory,
            run_time_ns=spec.run_time_ns,
        )

    def _store(self, prefix: str, content: bytes) -> str:
        file_id = self._new_id(prefix)
        self.file_store[file_id] = content
        return file_id

    def _next_compile(self) -> CompileSpec:
        if len(self.compile_specs) > 1:
            return self.compile_specs.pop(0)
        return self.compile_specs[0]

    def _next_case(self) -> CaseSpec:
        if len(self.case_specs) > 1:
            return self.case_specs.pop(0)
        return self.case_specs[0]

    async def upload_file(self, name: str, content: bytes) -> str:
        file_id = self._new_id("input")
        self.file_store[file_id] = content
        return file_id

    async def download_file(self, file_id: str) -> bytes:
        if file_id not in self.file_store:
            raise JudgeUnavailable("fake file missing")
        return self.file_store[file_id]

    async def delete_file(self, file_id: str) -> None:
        self.deleted.append(file_id)
        self.file_store.pop(file_id, None)

    async def cleanup(self) -> None:
        return None
