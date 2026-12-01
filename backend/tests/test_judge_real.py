"""真实 go-judge 沙箱验证（OJ_REAL_JUDGE=1）。

与测试替身用例分开报告：本文件直接连接 Linux 沙箱，验证 A3.2 结果表、
字节比较、隔离、资源限制与 Worker 进程被终止后的恢复。
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import text

from app.core.db import session_factory, session_scope
from app.judge import dispatcher, runner
from app.judge.client import GoJudgeClient, JudgeUnavailable
from app.models import JudgeRun, Submission
from tests.conftest import get_csrf, login, register, write
from tests.test_admin_accounts import make_admin
from tests.test_admin_problems import ADMIN_PASSWORD, create_problem, publish_flow
from tests.test_package_validation import build_zip

pytestmark = [
    pytest.mark.judge_real,
    pytest.mark.skipif(
        os.environ.get("OJ_REAL_JUDGE") != "1",
        reason="需要真实 Linux go-judge 沙箱（设置 OJ_REAL_JUDGE=1）",
    ),
]

CPP_AC = "#include <iostream>\nint main(){int a,b;std::cin>>a>>b;std::cout<<a+b<<'\\n';}"
PY_AC = "import sys\na,b=map(int,sys.stdin.read().split())\nprint(a+b)"
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@dataclass
class Stats:
    compile_runs: int = 0
    case_runs: int = 0
    file_ids: list[str] = field(default_factory=list)


class CountingClient:
    """真实客户端代理：统计编译/运行次数，供“编译一次、多点复用”断言。"""

    def __init__(self, stats: Stats) -> None:
        self.stats = stats
        self.inner = GoJudgeClient()

    async def __aenter__(self) -> CountingClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.inner.cleanup()

    async def run(self, request):
        args = [str(a) for a in request["cmd"][0].get("args", [])]
        if "Main.java" in request["cmd"][0].get("copyIn", {}) or (
            args and args[0] in ("/usr/bin/g++", "/usr/bin/python3")
        ):
            self.stats.compile_runs += 1
        else:
            self.stats.case_runs += 1
        return await self.inner.run(request)

    async def upload_file(self, name: str, content: bytes) -> str:
        file_id = await self.inner.upload_file(name, content)
        self.stats.file_ids.append(file_id)
        return file_id

    async def download_file(self, file_id: str) -> bytes:
        return await self.inner.download_file(file_id)

    async def delete_file(self, file_id: str) -> None:
        await self.inner.delete_file(file_id)

    async def list_files(self) -> dict[str, str]:
        return await self.inner.list_files()

    async def version(self) -> str:
        return await self.inner.version()

    async def cleanup(self) -> None:
        await self.inner.cleanup()


@pytest_asyncio.fixture
async def admin(app):
    await make_admin()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        response = await login(client, "root", ADMIN_PASSWORD)
        assert response.status_code == 200, response.text
        yield client


@pytest_asyncio.fixture
async def alice(app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        response = await register(client, "alice")
        assert response.status_code == 201, response.text
        yield client


@pytest.fixture(autouse=True)
def relax_submit_limits(monkeypatch):
    from app.services import submission_service

    monkeypatch.setattr(submission_service.settings, "submit_min_interval_ms", 0)
    monkeypatch.setattr(submission_service.settings, "submit_rate_per_minute", 10000)
    monkeypatch.setattr(submission_service.settings, "submit_pending_limit", 50)


@pytest_asyncio.fixture
async def real(monkeypatch) -> Stats:
    stats = Stats()
    async with GoJudgeClient() as client:
        for file_id in await client.list_files():
            await client.delete_file(file_id)
    monkeypatch.setattr(runner, "create_client", lambda: CountingClient(stats))
    return stats


async def submit_and_run(
    admin, alice, *, slug: str, source: str, language: str = "cpp17", problem_id=None
) -> dict:
    if problem_id is None:
        problem_id, _, _ = await publish_flow(admin, slug=slug)
    headers = await get_csrf(alice)
    headers["Idempotency-Key"] = f"real-{slug}-{time.time_ns()}"
    response = await alice.post(
        "/api/v1/submissions",
        headers=headers,
        json={"problem_id": problem_id, "language_key": language, "source_code": source},
    )
    assert response.status_code == 202, response.text
    sid = response.json()["submission_id"]
    run_id = int(response.json()["current_run_id"])
    outcome = await runner.execute_run(run_id)
    assert outcome == "published", outcome
    detail = await alice.get(f"/api/v1/submissions/{sid}")
    assert detail.status_code == 200, detail.text
    return detail.json()


async def publish_custom(
    admin,
    *,
    slug: str,
    manifest: dict,
    files: dict[str, bytes],
    checker: str | None = None,
    limits: dict | None = None,
    allowed_languages: list[str] | None = None,
) -> str:
    detail = await create_problem(admin, slug=slug)
    problem_id = detail["id"]
    version_id = detail["versions"][0]["id"]
    payload = {"manifest.json": json.dumps(manifest).encode(), **files}
    package = build_zip(payload)
    uploaded = await write(
        admin,
        "POST",
        f"/api/v1/admin/problems/{problem_id}/test-suites",
        files={"file": ("pkg.zip", package, "application/zip")},
    )
    assert uploaded.status_code == 201, uploaded.text
    patch: dict = {
        "statement_md": "真实沙箱验证用题目",
        "test_suite_id": int(uploaded.json()["test_suite_id"]),
    }
    if checker:
        patch["checker"] = checker
    if limits:
        patch["limits"] = limits
    if allowed_languages:
        patch["allowed_languages"] = allowed_languages
    patched = await write(admin, "PATCH", f"/api/v1/admin/versions/{version_id}", json=patch)
    assert patched.status_code == 200, patched.text
    published = await write(admin, "POST", f"/api/v1/admin/versions/{version_id}/publish")
    assert published.status_code == 200, published.text
    return problem_id


# ---------- A3.2 结果表 ----------


@pytest.mark.parametrize("verdict", ["AC", "WA", "CE"])
async def test_real_java21(admin, alice, real, verdict):
    source = """
        import java.util.Scanner;
        public class Main {
            static class Sum {
                static int add(int a, int b) { return a + b; }
            }
            public static void main(String[] args) {
                Scanner in = new Scanner(System.in);
                System.out.println(Sum.add(in.nextInt(), in.nextInt()));
            }
        }
    """
    if verdict == "WA":
        source = source.replace("return a + b;", "return a + b + 1;")
    elif verdict == "CE":
        source = source.replace("return a + b;", "return ;")
    slug = f"real-java-{verdict.lower()}"
    problem_id = await publish_custom(
        admin,
        slug=slug,
        manifest={
            "format_version": 1,
            "name": "Java A+B",
            "cases": [
                {"id": key, "input": f"tests/{key}.in", "answer": f"tests/{key}.out"}
                for key in ("001", "002")
            ],
        },
        files={
            "tests/001.in": b"1 2\n",
            "tests/001.out": b"3\n",
            "tests/002.in": b"-5 7\n",
            "tests/002.out": b"2\n",
        },
        allowed_languages=["java21"],
    )
    detail = await submit_and_run(
        admin, alice, slug=slug, source=source, language="java21", problem_id=problem_id
    )
    assert detail["current_run"]["verdict"] == verdict, detail
    assert real.compile_runs == 1
    if verdict == "AC":
        assert [case["verdict"] for case in detail["case_results"]] == ["AC", "AC"]
        assert real.case_runs == 2
    async with GoJudgeClient() as client:
        assert await client.list_files() == {}


@pytest.mark.parametrize(
    ("source", "verdict"),
    [
        (CPP_AC, "AC"),
        (CPP_AC.replace("a+b", "a+b+1"), "WA"),
        ("int main(){ syntax error }", "CE"),
        ("int main(){while(true){}}", "TLE"),
        ("#include <unistd.h>\nint main(){sleep(10);}", "TLE"),
        (
            "#include <vector>\n#include <cstdio>\n"
            'int main(){std::vector<char> v(300u*1024*1024, 1); printf("%zu", v.size());}',
            "MLE",
        ),
        ("#include <cstdio>\nint main(){while(true) putchar('x');}", "OLE"),
        ("int main(){int *p=nullptr; *p=1;}", "RE"),
        ("int main(){return 3;}", "RE"),
    ],
)
async def test_real_cpp_verdict_table(admin, alice, real, source: str, verdict: str):
    detail = await submit_and_run(
        admin, alice, slug=f"real-cpp-{verdict.lower()}-{time.time_ns()}", source=source
    )
    assert detail["current_run"]["verdict"] == verdict
    cases = detail["case_results"]
    if verdict == "CE":
        assert cases == []
    else:
        assert cases[0]["verdict"] == verdict
        if verdict != "AC":
            assert cases[1]["verdict"] == "SKIPPED"
        else:
            assert [c["verdict"] for c in cases] == ["AC", "AC"]
    assert detail["current_run"]["max_cpu_ms"] is not None
    assert detail["current_run"]["max_memory_bytes"] is not None
    assert detail["current_run"]["total_cpu_ms"] is not None


@pytest.mark.parametrize(
    ("source", "verdict"),
    [
        (PY_AC, "AC"),
        (PY_AC.replace("print(a+b)", "print(a+b+1)"), "WA"),
        ("print 'x'", "CE"),
        ("raise SystemExit(3)", "RE"),
        ("while True:\n    pass", "TLE"),
        ("import time\ntime.sleep(10)", "TLE"),
    ],
)
async def test_real_python_verdict_table(admin, alice, real, source: str, verdict: str):
    detail = await submit_and_run(
        admin,
        alice,
        slug=f"real-py-{verdict.lower()}-{time.time_ns()}",
        source=source,
        language="python3",
    )
    assert detail["current_run"]["verdict"] == verdict
    if verdict == "CE":
        assert detail["case_results"] == []
    else:
        assert detail["case_results"][0]["verdict"] == verdict
        if verdict != "AC":
            assert detail["case_results"][1]["verdict"] == "SKIPPED"


async def test_real_compile_once_and_cache_cleanup(admin, alice, real):
    detail = await submit_and_run(admin, alice, slug="real-cache", source=CPP_AC)
    assert detail["current_run"]["verdict"] == "AC"
    assert real.compile_runs == 1
    assert real.case_runs == 2
    async with GoJudgeClient() as client:
        assert await client.list_files() == {}


async def test_real_duplicate_messages_publish_once(admin, alice, real):
    problem_id, _, _ = await publish_flow(admin, slug="real-dup")
    headers = await get_csrf(alice)
    headers["Idempotency-Key"] = f"real-dup-{time.time_ns()}"
    response = await alice.post(
        "/api/v1/submissions",
        headers=headers,
        json={"problem_id": problem_id, "language_key": "cpp17", "source_code": CPP_AC},
    )
    sid = int(response.json()["submission_id"])
    run_id = int(response.json()["current_run_id"])
    outcomes = await asyncio.gather(runner.execute_run(run_id), runner.execute_run(run_id))
    assert sorted(outcomes) == ["published", "skipped"]
    async with session_scope() as db:
        submission = await db.get(Submission, sid)
        run = await db.get(JudgeRun, run_id)
        assert submission is not None and run is not None
        assert run.verdict == "AC" and run.attempt_count == 1
        assert submission.effective_run_id == run_id
    assert real.compile_runs == 1


# ---------- 字节语义与边界 ----------


async def test_real_exact_non_utf8_bytes(admin, alice, real):
    manifest = {
        "format_version": 1,
        "name": "exact bytes",
        "cases": [{"id": "001", "input": "tests/001.in", "answer": "tests/001.out"}],
    }
    files = {"tests/001.in": b"", "tests/001.out": b"\xff"}
    problem_id = await publish_custom(
        admin, slug="real-exact", manifest=manifest, files=files, checker="exact"
    )
    good = await submit_and_run(
        admin,
        alice,
        slug="real-exact-good",
        problem_id=problem_id,
        language="python3",
        source="import sys\nsys.stdout.buffer.write(bytes([255]))",
    )
    assert good["current_run"]["verdict"] == "AC"
    bad = await submit_and_run(
        admin,
        alice,
        slug="real-exact-bad",
        problem_id=problem_id,
        language="python3",
        source="import sys\nsys.stdout.buffer.write(bytes([254]))",
    )
    assert bad["current_run"]["verdict"] == "WA"


async def test_real_empty_and_no_trailing_newline_and_large_input(admin, alice, real):
    manifest = {
        "format_version": 1,
        "name": "boundaries",
        "cases": [
            {"id": "001", "input": "tests/001.in", "answer": "tests/001.out"},
            {"id": "002", "input": "tests/002.in", "answer": "tests/002.out"},
            {"id": "003", "input": "tests/003.in", "answer": "tests/003.out"},
        ],
    }
    files = {
        "tests/001.in": b"",
        "tests/001.out": b"",
        "tests/002.in": b"1 2\n",
        "tests/002.out": b"3",  # 无末尾换行：tokens 比较应通过
        "tests/003.in": b"1 2\n" + b"7" * 400_000,
        "tests/003.out": b"3",
    }
    problem_id = await publish_custom(admin, slug="real-boundary", manifest=manifest, files=files)
    source = (
        "import sys\n"
        "data=sys.stdin.buffer.read().split()\n"
        "if data:\n"
        "    print(int(data[0])+int(data[1]))\n"
    )
    detail = await submit_and_run(
        admin,
        alice,
        slug="real-boundary-run",
        problem_id=problem_id,
        language="python3",
        source=source,
    )
    assert detail["current_run"]["verdict"] == "AC"
    assert [c["verdict"] for c in detail["case_results"]] == ["AC", "AC", "AC"]


async def test_real_token_whitespace_semantics(admin, alice, real):
    manifest = {
        "format_version": 1,
        "name": "tokens",
        "cases": [
            {"id": "001", "input": "tests/001.in", "answer": "tests/001.out"},
            {"id": "002", "input": "tests/002.in", "answer": "tests/002.out"},
        ],
    }
    files = {
        "tests/001.in": b"1\n",
        "tests/001.out": b"1 2\n",
        "tests/002.in": b"2\n",
        "tests/002.out": b"1",
    }
    problem_id = await publish_custom(admin, slug="real-tokens", manifest=manifest, files=files)
    source = "import sys\nn=int(sys.stdin.read().strip())\nprint('1\\t2' if n==1 else '1.0')\n"
    detail = await submit_and_run(
        admin,
        alice,
        slug="real-tokens-run",
        problem_id=problem_id,
        language="python3",
        source=source,
    )
    # 001：制表符等价空格 → AC；002：1.0 不等于 1 → WA，后续无点
    assert detail["current_run"]["verdict"] == "WA"
    assert detail["case_results"][0]["verdict"] == "AC"
    assert detail["case_results"][1]["verdict"] == "WA"


# ---------- 隔离与限制 ----------


ISOLATION_SCRIPT = """
import os, socket
out = []
for host, port in [('8.8.8.8', 53), ('172.17.0.1', 5432), ('169.254.169.254', 80)]:
    s = socket.socket(); s.settimeout(2)
    try:
        s.connect((host, port)); out.append(host + ' CONNECTED')
    except Exception as exc:
        out.append(host + ' BLOCKED ' + type(exc).__name__)
    finally:
        s.close()
for path in ['/mnt/d/Code/Python/fastapi-oj/backend/.env', '/app/.env', '/workspace/.env']:
    try:
        open(path).read(); out.append(path + ' SECRET_READ')
    except Exception as exc:
        out.append(path + ' ABSENT ' + type(exc).__name__)
try:
    open('/usr/bin/oj-hack', 'w').write('x'); out.append('USR_WRITABLE')
except Exception as exc:
    out.append('USR_READONLY ' + type(exc).__name__)
print('\\n'.join(out))
"""

FORK_SCRIPT = """
import os, time
for _ in range(300):
    try:
        pid = os.fork()
    except OSError:
        break
    if pid == 0:
        time.sleep(0.2)
        os._exit(0)
time.sleep(0.3)
print('done')
"""


async def _direct_python(client: GoJudgeClient, source: str, *, cpu: int, clock: int, proc: int):
    request = {
        "cmd": [
            {
                "args": ["/usr/bin/python3", "-c", source],
                "env": ["PATH=/usr/bin:/bin", "HOME=/tmp"],
                "files": [
                    {"content": ""},
                    {"name": "stdout", "max": 4_194_304},
                    {"name": "stderr", "max": 262144},
                ],
                "cpuLimit": cpu * 1_000_000,
                "clockLimit": clock * 1_000_000,
                "memoryLimit": 268_435_456,
                "procLimit": proc,
            }
        ]
    }
    return await client.run(request)


async def test_real_isolation_network_files_process(real):
    async with GoJudgeClient() as client:
        isolation = await _direct_python(client, ISOLATION_SCRIPT, cpu=2_000, clock=4_000, proc=16)
        stdout = isolation.files.get("stdout", "")
        assert "CONNECTED" not in stdout, stdout
        assert "SECRET_READ" not in stdout, stdout
        assert "USR_WRITABLE" not in stdout, stdout
        assert "BLOCKED" in stdout and "ABSENT" in stdout and "USR_READONLY" in stdout

        forked = await _direct_python(client, FORK_SCRIPT, cpu=2_000, clock=4_000, proc=16)
        assert forked.status in ("Accepted", "Nonzero Exit Status", "Signalled"), forked.status
        assert forked.proc_peak <= 16 or forked.proc_peak == 0

        after = await _direct_python(
            client, "print('still-alive')", cpu=1_000, clock=3_000, proc=16
        )
        assert after.status == "Accepted" and after.files.get("stdout", "").strip() == "still-alive"

        filled = await _direct_python(
            client,
            "open('/w/fill','wb').write(b'x'*100_000_000)",
            cpu=2_000,
            clock=4_000,
            proc=16,
        )
        assert filled.status != "Accepted"

        after_fill = await _direct_python(
            client, "print('after-fill')", cpu=1_000, clock=3_000, proc=16
        )
        assert after_fill.status == "Accepted"


async def test_real_judge_version_and_auth(real):
    async with GoJudgeClient() as client:
        version = await client.version()
        assert "v1.14.0" in version, version
    with pytest.raises(JudgeUnavailable):
        async with GoJudgeClient(auth_token="wrong-token") as client:
            await client.run({"cmd": [{"args": ["/bin/true"]}]})


async def test_real_compile_limits_enforced(real):
    source = "#include <bits/stdc++.h>\nint main(){return 0;}"
    base = {
        "cmd": [
            {
                "args": ["/usr/bin/g++", "main.cpp", "-std=c++17", "-O2", "-pipe", "-o", "main"],
                "env": ["PATH=/usr/bin:/bin", "HOME=/tmp"],
                "files": [
                    {"content": ""},
                    {"name": "stdout", "max": 262144},
                    {"name": "stderr", "max": 262144},
                ],
                "procLimit": 64,
                "copyIn": {"main.cpp": {"content": source}},
                "copyOutCached": ["main"],
            }
        ]
    }
    async with GoJudgeClient() as client:
        memory_payload = {
            **base,
            "cmd": [
                {
                    **base["cmd"][0],
                    "memoryLimit": 67108864,
                    "cpuLimit": 10_000_000_000,
                    "clockLimit": 20_000_000_000,
                }
            ],
        }
        memory_limited = await client.run(memory_payload)
        assert memory_limited.status == "Memory Limit Exceeded", memory_limited.status

        clock_payload = {
            **base,
            "cmd": [
                {
                    **base["cmd"][0],
                    "memoryLimit": 536870912,
                    "cpuLimit": 10_000_000_000,
                    "clockLimit": 200_000_000,
                }
            ],
        }
        clock_limited = await client.run(clock_payload)
        assert clock_limited.status == "Time Limit Exceeded", clock_limited.status


async def test_real_large_output_boundary(real):
    async with GoJudgeClient() as client:
        result = await _direct_python(
            client, "print('x' * (3 * 1024 * 1024))", cpu=2_000, clock=4_000, proc=16
        )
        assert result.status == "Accepted", result.status
        assert len(result.files.get("stdout", "")) == 3 * 1024 * 1024 + 1


# ---------- Worker 强制终止与恢复（跨进程） ----------


async def _wait_run_state(run_id: int, states: set[str], timeout: float = 20.0) -> JudgeRun:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        async with session_factory() as db:
            run = await db.get(JudgeRun, run_id)
            if run is not None and run.state in states:
                return run
        await asyncio.sleep(0.03)
    raise AssertionError(f"run {run_id} 未进入状态 {states}")


async def test_real_default_platform_worker_uses_linux_judge(admin, alice):
    """Windows Worker 未显式配置平台时默认连接 Linux 沙箱。"""
    from app.tasks.celery_app import celery_app
    from tests.test_p5_worker import BACKEND_DIR as WORKER_DIR
    from tests.test_p5_worker import _worker_command

    assert runner.execution_profile.name == "linux"
    problem_id, _, _ = await publish_flow(admin, slug=f"real-default-{time.time_ns()}")
    headers = await get_csrf(alice)
    headers["Idempotency-Key"] = f"real-default-{time.time_ns()}"
    response = await alice.post(
        "/api/v1/submissions",
        headers=headers,
        json={"problem_id": problem_id, "language_key": "python3", "source_code": PY_AC},
    )
    assert response.status_code == 202, response.text
    run_id = int(response.json()["current_run_id"])

    queue = f"real-default-{time.time_ns()}"
    worker = subprocess.Popen(  # noqa: S603
        _worker_command(queue),
        cwd=WORKER_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    try:
        await asyncio.sleep(3)
        dispatched = await dispatcher.dispatch_once(
            sender=lambda rid: celery_app.send_task("oj.judge_run", args=[rid], queue=queue)
        )
        assert dispatched >= 1
        run = await _wait_run_state(run_id, {"FINISHED"})
        assert run.verdict == "AC", (run.verdict, run.internal_error_code, run.compile_log)
    finally:
        worker.terminate()
        try:
            worker.wait(timeout=15)
        except subprocess.TimeoutExpired:
            worker.kill()
            worker.wait(timeout=10)


async def test_real_worker_killed_mid_run_recovers(admin, alice, real):
    manifest = {
        "format_version": 1,
        "name": "kill recovery",
        "cases": [
            {"id": "001", "input": "tests/001.in", "answer": "tests/001.out"},
            {"id": "002", "input": "tests/002.in", "answer": "tests/002.out"},
            {"id": "003", "input": "tests/003.in", "answer": "tests/003.out"},
        ],
    }
    files = {
        "tests/001.in": b"",
        "tests/001.out": b"ok\n",
        "tests/002.in": b"",
        "tests/002.out": b"ok\n",
        "tests/003.in": b"",
        "tests/003.out": b"ok\n",
    }
    problem_id = await publish_custom(admin, slug="real-kill", manifest=manifest, files=files)
    source = '#include <unistd.h>\n#include <iostream>\nint main(){sleep(2);std::cout<<"ok\\n";}'
    headers = await get_csrf(alice)
    headers["Idempotency-Key"] = f"real-kill-{time.time_ns()}"
    response = await alice.post(
        "/api/v1/submissions",
        headers=headers,
        json={"problem_id": problem_id, "language_key": "cpp17", "source_code": source},
    )
    sid = int(response.json()["submission_id"])
    run_id = int(response.json()["current_run_id"])

    log_path = os.path.join(tempfile.gettempdir(), f"judge_child_{run_id}.log")
    log_file = open(log_path, "wb")
    process = subprocess.Popen(  # noqa: S603
        [sys.executable, "-m", "tests.judge_child", str(run_id)],
        cwd=BACKEND_DIR,
        env=os.environ.copy(),
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )
    try:
        running = await _wait_run_state(run_id, {"RUNNING"})
        assert running.attempt_count == 1
    except AssertionError:
        log_file.flush()
        with open(log_path, encoding="utf-8", errors="replace") as fh:
            print("child log:", fh.read()[:1000])
        print("child returncode:", process.poll())
        raise
    finally:
        process.kill()
        await asyncio.to_thread(process.wait, 10)
        log_file.close()

    async with session_scope() as db:
        await db.execute(
            text(
                "UPDATE judge_runs SET lease_expires_at = "
                "clock_timestamp() - interval '10 seconds' WHERE id = :run_id"
            ),
            {"run_id": run_id},
        )
    result = await dispatcher.recover_once()
    assert result["requeued"] == 1
    async with session_scope() as db:
        await db.execute(
            text("UPDATE judge_runs SET next_attempt_at = clock_timestamp() WHERE id = :run_id"),
            {"run_id": run_id},
        )
    outcome = await runner.execute_run(run_id)
    assert outcome == "published", outcome
    async with session_scope() as db:
        run = await db.get(JudgeRun, run_id)
        submission = await db.get(Submission, sid)
        assert run is not None and submission is not None
        assert run.verdict == "AC" and run.attempt_count == 2
        assert submission.effective_run_id == run_id
