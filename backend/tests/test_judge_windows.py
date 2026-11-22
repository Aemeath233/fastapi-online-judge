"""Windows 原生 go-judge：提交 → 真实 Worker → 结果（OJ_WINDOWS_JUDGE=1）。

覆盖 Python/C++ AC、Python 编译错误与 Python 超时；Linux 仍走现有镜像与
`test_judge_real.py`，本文件在非 Windows 或未显式启用时跳过。
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import time
import uuid

import httpx
import pytest

from app.core.db import session_scope
from app.judge import dispatcher
from app.models import JudgeRun
from tests.conftest import get_csrf, login, register
from tests.test_admin_accounts import make_admin
from tests.test_admin_problems import ADMIN_PASSWORD, publish_flow
from tests.test_p5_worker import BACKEND_DIR, _worker_command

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


async def _wait_terminal(run_id: int, timeout: float = 120.0) -> JudgeRun:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        async with session_scope() as db:
            run = await db.get(JudgeRun, run_id)
            if run is not None and run.state == "FINISHED":
                return run
        await asyncio.sleep(0.25)
    raise AssertionError(f"run {run_id} 未在 {timeout}s 内到达终态")


async def test_windows_native_worker_python_cpp_and_errors(app, monkeypatch):
    from app.services import submission_service
    from app.tasks.celery_app import celery_app

    monkeypatch.setattr(submission_service.settings, "submit_min_interval_ms", 0)
    monkeypatch.setattr(submission_service.settings, "submit_rate_per_minute", 10000)
    monkeypatch.setattr(submission_service.settings, "submit_pending_limit", 20)

    await make_admin()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as admin:
        assert (await login(admin, "root", ADMIN_PASSWORD)).status_code == 200
        problem_id, _version_id, _suite_id = await publish_flow(
            admin, slug=f"win-native-{uuid.uuid4().hex[:8]}"
        )

    queue = f"win-native-{uuid.uuid4().hex[:10]}"
    worker = subprocess.Popen(
        _worker_command(queue),
        cwd=BACKEND_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    cases = [
        ("python-ac", "python3", PY_AC, "AC"),
        ("cpp-ac", "cpp17", CPP_AC, "AC"),
        ("python-ce", "python3", PY_CE, "CE"),
        ("python-tle", "python3", PY_TLE, "TLE"),
    ]
    try:
        await asyncio.sleep(3)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as alice:
            assert (await register(alice, "win-alice")).status_code == 201
            for label, language, source, expected in cases:
                headers = await get_csrf(alice)
                headers["Idempotency-Key"] = f"win-{label}-{uuid.uuid4().hex}"
                response = await alice.post(
                    "/api/v1/submissions",
                    json={
                        "problem_id": str(problem_id),
                        "language_key": language,
                        "source_code": source,
                    },
                    headers=headers,
                )
                assert response.status_code == 202, response.text
                run_id = int(response.json()["current_run_id"])
                dispatched = await dispatcher.dispatch_once(
                    sender=lambda rid: celery_app.send_task("oj.judge_run", args=[rid], queue=queue)
                )
                assert dispatched >= 1
                run = await _wait_terminal(run_id)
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
