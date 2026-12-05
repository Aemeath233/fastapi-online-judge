"""Windows 原生 go-judge：提交 → 真实 Worker → 结果（OJ_WINDOWS_JUDGE=1）。

覆盖 Python 和 C++ 判定矩阵、空白兼容、多测试点汇总，以及 exact 原始字节。
Linux 仍走现有镜像与 `test_judge_real.py`，本文件在非 Windows 或未显式启用时跳过。
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
import uuid

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select

from app.core.db import session_scope
from app.judge import dispatcher
from app.judge.client import GoJudgeClient
from app.models import JudgeCaseResult, JudgeRun
from tests.conftest import get_csrf, login, register, write
from tests.test_admin_accounts import make_admin
from tests.test_admin_problems import ADMIN_PASSWORD, create_problem, publish_flow
from tests.test_p5_worker import BACKEND_DIR, _worker_command
from tests.test_package_validation import build_zip

pytestmark = [
    pytest.mark.judge_real,
    pytest.mark.skipif(
        sys.platform != "win32" or os.environ.get("OJ_WINDOWS_JUDGE") != "1",
        reason="需要 Windows 原生 go-judge 与 OJ_WINDOWS_JUDGE=1",
    ),
]

PY_AC = "import sys\na,b=map(int,sys.stdin.read().split())\nprint(a+b)"
PY_CE = "print("
PY_TLE = "while True:\n    pass"
CPP_AC = "#include <iostream>\nint main(){long long a,b;std::cin>>a>>b;std::cout<<a+b;}"
PY_FF = "import sys\nsys.stdout.buffer.write(bytes([255]))"
PY_FE = "import sys\nsys.stdout.buffer.write(bytes([254]))"
PY_FF_LIMIT = "import sys\nsys.stdout.buffer.write(bytes([255]) * 1024)"
PY_FF_OVER = "import sys\nsys.stdout.buffer.write(bytes([255]) * 1025)"
PY_EMPTY = "pass"


@pytest_asyncio.fixture
async def admin(app):
    await make_admin()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        assert (await login(client, "root", ADMIN_PASSWORD)).status_code == 200
        yield client


@pytest_asyncio.fixture
async def alice(app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        assert (await register(client, "win-alice")).status_code == 201
        yield client


@pytest.fixture(autouse=True)
def relax_submit_limits(monkeypatch):
    from app.services import submission_service

    monkeypatch.setattr(submission_service.settings, "submit_min_interval_ms", 0)
    monkeypatch.setattr(submission_service.settings, "submit_rate_per_minute", 10000)
    monkeypatch.setattr(submission_service.settings, "submit_pending_limit", 20)


@pytest_asyncio.fixture
async def worker_queue():
    queue = f"win-native-{uuid.uuid4().hex[:10]}"
    worker = subprocess.Popen(
        _worker_command(queue),
        cwd=BACKEND_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    try:
        await asyncio.sleep(3)
        yield queue
        assert worker.poll() is None, "Worker 在处理期间退出"
    finally:
        worker.terminate()
        try:
            worker.wait(timeout=15)
        except subprocess.TimeoutExpired:
            worker.kill()
            worker.wait(timeout=10)
        if worker.returncode not in (0, 1, 143, 15, -15):
            output = worker.stdout.read().decode(errors="replace") if worker.stdout else ""
            print(f"worker_exit={worker.returncode}\n{output[-4000:]}")


async def _wait_terminal(run_id: int, timeout: float = 120.0) -> JudgeRun:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        async with session_scope() as db:
            run = await db.get(JudgeRun, run_id)
            if run is not None and run.state == "FINISHED":
                return run
        await asyncio.sleep(0.25)
    raise AssertionError(f"run {run_id} 未在 {timeout}s 内到达终态")


async def _submit(
    alice: httpx.AsyncClient,
    queue: str,
    problem_id: str,
    source: str,
    *,
    language: str = "python3",
    label: str = "case",
) -> JudgeRun:
    from app.tasks.celery_app import celery_app

    headers = await get_csrf(alice)
    headers["Idempotency-Key"] = f"win-{label}-{uuid.uuid4().hex}"
    response = await alice.post(
        "/api/v1/submissions",
        json={"problem_id": str(problem_id), "language_key": language, "source_code": source},
        headers=headers,
    )
    assert response.status_code == 202, response.text
    run_id = int(response.json()["current_run_id"])
    deadline = time.monotonic() + 10
    dispatched = 0
    while time.monotonic() < deadline and dispatched == 0:
        dispatched = await dispatcher.dispatch_once(
            sender=lambda rid: celery_app.send_task("oj.judge_run", args=[rid], queue=queue)
        )
        if dispatched == 0:
            await asyncio.sleep(0.1)
    assert dispatched >= 1
    return await _wait_terminal(run_id)


async def _publish_exact(
    admin: httpx.AsyncClient, *, slug: str, answer: bytes, output_bytes: int = 1024
) -> str:
    detail = await create_problem(admin, slug=slug)
    problem_id = detail["id"]
    version_id = detail["versions"][0]["id"]
    manifest = {
        "format_version": 1,
        "name": "windows raw bytes",
        "cases": [{"id": "001", "input": "tests/001.in", "answer": "tests/001.out"}],
    }
    package = build_zip(
        {
            "manifest.json": json.dumps(manifest).encode(),
            "tests/001.in": b"",
            "tests/001.out": answer,
        }
    )
    uploaded = await write(
        admin,
        "POST",
        f"/api/v1/admin/problems/{problem_id}/test-suites",
        files={"file": ("pkg.zip", package, "application/zip")},
    )
    assert uploaded.status_code == 201, uploaded.text
    patched = await write(
        admin,
        "PATCH",
        f"/api/v1/admin/versions/{version_id}",
        json={
            "statement_md": "Windows 原始字节验证",
            "test_suite_id": int(uploaded.json()["test_suite_id"]),
            "checker": "exact",
            "limits": {
                "cpu_ms": 2000,
                "wall_ms": 4000,
                "memory_bytes": 67108864,
                "output_bytes": output_bytes,
            },
        },
    )
    assert patched.status_code == 200, patched.text
    published = await write(admin, "POST", f"/api/v1/admin/versions/{version_id}/publish")
    assert published.status_code == 200, published.text
    return problem_id


async def _clear_judge_files() -> None:
    async with GoJudgeClient() as client:
        for file_id in await client.list_files():
            await client.delete_file(file_id)


async def _wait_cache_empty(timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        async with GoJudgeClient() as client:
            if await client.list_files() == {}:
                return
        await asyncio.sleep(0.25)
    raise AssertionError("go-judge 缓存未在超时内清空")


async def test_windows_native_worker_python_cpp_and_errors(admin, alice, worker_queue) -> None:
    problem_id, _version_id, _suite_id = await publish_flow(
        admin, slug=f"win-native-{uuid.uuid4().hex[:8]}"
    )
    cases = [
        ("python-ac", "python3", PY_AC, "AC"),
        ("python-wa", "python3", "print('你好 × ½')", "WA"),
        ("python-ce", "python3", PY_CE, "CE"),
        ("python-tle", "python3", PY_TLE, "TLE"),
        (
            "python-mle",
            "python3",
            "blocks = [bytearray(8 * 1024 * 1024) for _ in range(36)]",
            "MLE",
        ),
        ("python-ole", "python3", "print('x' * (6 * 1024 * 1024))", "OLE"),
        ("python-re", "python3", "raise RuntimeError('runtime diagnostic')", "RE"),
        (
            "python-spacing",
            "python3",
            PY_AC.replace("print(a+b)", "print(' ', a+b, '  '); print()"),
            "AC",
        ),
        ("cpp-ac", "cpp17", CPP_AC, "AC"),
        ("cpp-wa", "cpp17", "int main() {}", "WA"),
        ("cpp-ce", "cpp17", "int main(){return missing_identifier;}", "CE"),
        ("cpp-tle", "cpp17", "int main(){volatile unsigned n=0;while(true){++n;}}", "TLE"),
        (
            "cpp-mle",
            "cpp17",
            "#include <vector>\nint main(){std::vector<std::vector<char>> v;"
            "for(int i=0;i<36;++i)v.emplace_back(8*1024*1024, 'x');return v[0][0];}",
            "MLE",
        ),
        (
            "cpp-ole",
            "cpp17",
            "#include <iostream>\n#include <string>\n"
            "int main(){std::cout<<std::string(6*1024*1024,'x');}",
            "OLE",
        ),
        ("cpp-re", "cpp17", "int main(){return 7;}", "RE"),
        (
            "cpp-spacing",
            "cpp17",
            CPP_AC.replace("std::cout<<a+b", 'std::cout<<"  "<<a+b<<"  "<<std::endl'),
            "AC",
        ),
    ]
    for label, language, source, expected in cases:
        run = await _submit(alice, worker_queue, problem_id, source, language=language, label=label)
        print(
            f"case={label} verdict={run.verdict} attempts={run.attempt_count} "
            f"cpu_ms={run.max_cpu_ms} memory={run.max_memory_bytes} "
            f"compile_log={(run.compile_log or '')[:80]!r}"
        )
        assert run.verdict == expected, (
            label,
            run.verdict,
            run.internal_error_code,
            run.compile_log,
        )
        if expected == "CE":
            assert run.compile_log
        if expected == "AC":
            async with session_scope() as db:
                verdicts = await db.scalars(
                    select(JudgeCaseResult.verdict)
                    .where(JudgeCaseResult.run_id == run.id)
                    .order_by(JudgeCaseResult.ordinal)
                )
                assert verdicts.all() == ["AC", "AC"]


async def test_windows_native_python_interpreter_path_with_spaces(
    admin, alice, worker_queue
) -> None:
    python_path = os.environ.get("OJ_WINDOWS_PYTHON", "")
    if not python_path or " " not in python_path or not os.path.isfile(python_path):
        pytest.skip("需要 OJ_WINDOWS_PYTHON 指向含空格的有效 Python 可执行文件")
    problem_id = await _publish_exact(
        admin,
        slug=f"win-space-{uuid.uuid4().hex[:8]}",
        answer=os.path.abspath(python_path).encode(),
        output_bytes=1024,
    )
    source = "import sys\nsys.stdout.write(sys.executable)"
    run = await _submit(alice, worker_queue, problem_id, source, label="space-python")
    print(
        f"case=space-python python={python_path!r} verdict={run.verdict} "
        f"attempts={run.attempt_count} cpu_ms={run.max_cpu_ms} "
        f"memory={run.max_memory_bytes}"
    )
    assert run.verdict == "AC", (
        run.verdict,
        run.internal_error_code,
        run.compile_log,
    )


async def test_windows_native_raw_bytes_exact_and_output_limit(admin, alice, worker_queue) -> None:
    await _clear_judge_files()
    single_problem = await _publish_exact(
        admin, slug=f"win-bytes-{uuid.uuid4().hex[:8]}", answer=b"\xff", output_bytes=1024
    )
    for label, source, expected in [
        ("ff-ac", PY_FF, "AC"),
        ("fe-wa", PY_FE, "WA"),
    ]:
        run = await _submit(alice, worker_queue, single_problem, source, label=label)
        print(
            f"case={label} verdict={run.verdict} attempts={run.attempt_count} "
            f"cpu_ms={run.max_cpu_ms} memory={run.max_memory_bytes} "
            f"error={run.internal_error_code}"
        )
        assert run.verdict == expected, (
            label,
            run.verdict,
            run.internal_error_code,
            run.compile_log,
        )

    limit_problem = await _publish_exact(
        admin,
        slug=f"win-limit-{uuid.uuid4().hex[:8]}",
        answer=b"\xff" * 1024,
        output_bytes=1024,
    )
    for label, source, expected in [
        ("ff-limit-ac", PY_FF_LIMIT, "AC"),
        ("ff-overflow", PY_FF_OVER, "OLE"),
    ]:
        run = await _submit(alice, worker_queue, limit_problem, source, label=label)
        print(
            f"case={label} verdict={run.verdict} attempts={run.attempt_count} "
            f"cpu_ms={run.max_cpu_ms} memory={run.max_memory_bytes} "
            f"error={run.internal_error_code}"
        )
        assert run.verdict == expected, (
            label,
            run.verdict,
            run.internal_error_code,
            run.compile_log,
        )

    unicode_problem = await _publish_exact(
        admin, slug=f"win-utf8-{uuid.uuid4().hex[:8]}", answer="你好 × ½\n".encode()
    )
    unicode_run = await _submit(
        alice,
        worker_queue,
        unicode_problem,
        "import sys\nsys.stdout.buffer.write('你好 × ½\\n'.encode())",
        label="unicode-ac",
    )
    assert unicode_run.verdict == "AC"

    empty_problem = await _publish_exact(
        admin, slug=f"win-empty-{uuid.uuid4().hex[:8]}", answer=b"", output_bytes=1024
    )
    empty_run = await _submit(alice, worker_queue, empty_problem, PY_EMPTY, label="empty-ac")
    print(
        f"case=empty-ac verdict={empty_run.verdict} attempts={empty_run.attempt_count} "
        f"cpu_ms={empty_run.max_cpu_ms} memory={empty_run.max_memory_bytes}"
    )
    assert empty_run.verdict == "AC", (
        empty_run.verdict,
        empty_run.internal_error_code,
        empty_run.compile_log,
    )

    await _wait_cache_empty()
