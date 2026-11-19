"""P5-R A6R.1/A6R.7：Worker 连接生命周期与同一进程连续真实判题。

- `test_real_worker_handles_two_sequential_tasks`：Redis 诊断探针，验证同一
  Celery Worker 进程连续两条任务都能创建/归还未关闭循环上的连接。
- `test_same_worker_processes_two_real_judge_runs`：真实链路，API 受理 →
  Dispatcher → 隔离队列 → 同一 solo Worker → go-judge → 榜单代次与分数。
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import time
import uuid
from datetime import timedelta

import pytest

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.redis_client import get_redis
from app.judge import dispatcher
from app.models import JudgeRun
from app.services import contest_standings
from tests.test_admin_problems import publish_flow
from tests.test_contests import (  # noqa: F401  fixture 以同名参数注入
    admin,
    contest_submit,
    make_contest,
    register_all,
    standings,
    users,
)

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _worker_command(queue: str) -> list[str]:
    return [
        sys.executable,
        "-m",
        "celery",
        "-A",
        "app.tasks.celery_app:celery_app",
        "worker",
        "--pool=solo",
        "--concurrency=1",
        "-Q",
        queue,
        "--without-gossip",
        "--without-mingle",
        "--without-heartbeat",
        "--loglevel=warning",
    ]


@pytest.mark.broker
def test_real_worker_handles_two_sequential_tasks():
    """同一真实 Celery Worker 进程连续处理两条 Redis 失效探针任务。"""
    from app.tasks.celery_app import celery_app
    from app.tasks.judge import cache_invalidate_probe, run_in_owned_loop  # noqa: F401  注册任务

    assert "16379" in get_settings().redis_url
    before = asyncio.run(contest_standings.current_generation(-1))
    first = celery_app.send_task("oj.cache_invalidate_probe", args=[-1])
    second = celery_app.send_task("oj.cache_invalidate_probe", args=[-1])
    proc = subprocess.Popen(
        _worker_command("celery"),
        cwd=BACKEND_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    try:
        deadline = time.time() + 90
        values: dict[str, bool] = {}
        while time.time() < deadline and len(values) < 2:
            for task in (first, second):
                if task.id in values:
                    continue
                try:
                    values[task.id] = bool(task.get(timeout=2, propagate=True))
                except Exception:
                    continue
            if proc.poll() is not None:
                output = proc.stdout.read().decode(errors="replace") if proc.stdout else ""
                pytest.fail(f"worker 退出：{output}")
        assert len(values) == 2 and all(values.values()), values
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()

    after = asyncio.run(contest_standings.current_generation(-1))
    assert after not in (before, None)
    assert run_in_owned_loop(lambda: get_redis().ping()) is True


async def _wait_terminal(run_id: int, timeout: float = 150.0) -> JudgeRun:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        async with session_scope() as db:
            run = await db.get(JudgeRun, run_id)
            if run is not None and run.state == "FINISHED":
                return run
        await asyncio.sleep(0.25)
    raise AssertionError(f"run {run_id} 未在 {timeout}s 内到达终态")


async def _wait_generation(contest_id: int, previous: str | None, timeout: float = 30.0) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        generation = await contest_standings.read_generation(contest_id)
        if generation is not None and generation != previous:
            return generation
        await asyncio.sleep(0.25)
    raise AssertionError(f"比赛 {contest_id} 的缓存代次未在 {timeout}s 内推进")


async def _dispatch(queue: str) -> int:
    from app.tasks.celery_app import celery_app

    return await dispatcher.dispatch_once(
        sender=lambda run_id: celery_app.send_task("oj.judge_run", args=[run_id], queue=queue)
    )


async def _submit_and_verify(
    alice,
    contest: dict,
    label: str,
    *,
    queue: str,
    expected_solved: int,
    key: str,
) -> dict:
    contest_id = int(contest["id"])
    accepted = await contest_submit(alice, contest["id"], label, key=key)
    assert accepted.status_code == 202, accepted.text
    payload = accepted.json()
    run_id = int(payload["current_run_id"])

    # 受理后热榜应立即计入待判；保存判题前的代次作为刷新基准。
    warm = await standings(alice, contest["id"])
    assert warm["pending_count"] == 1, warm
    generation_before_judge = await contest_standings.read_generation(contest_id)
    assert generation_before_judge is not None

    assert await _dispatch(queue) == 1
    run = await _wait_terminal(run_id)
    assert run.verdict == "AC", (run.verdict, run.internal_error_code)
    generation_after_judge = await _wait_generation(contest_id, generation_before_judge)

    current = await standings(alice, contest["id"])
    assert current["pending_count"] == 0, current
    assert current["items"][0]["solved"] == expected_solved, current
    return {
        "run_id": run_id,
        "submission_id": payload["submission_id"],
        "verdict": run.verdict,
        "generation_before": generation_before_judge,
        "generation_after": generation_after_judge,
        "solved": current["items"][0]["solved"],
    }


@pytest.mark.judge_real
@pytest.mark.skipif(
    os.environ.get("OJ_REAL_JUDGE") != "1",
    reason="需要真实 Linux go-judge 沙箱与隔离 Worker（设置 OJ_REAL_JUDGE=1）",
)
async def test_same_worker_processes_two_real_judge_runs(admin, users, monkeypatch):
    from app.services import submission_service

    monkeypatch.setattr(submission_service.settings, "submit_min_interval_ms", 0)
    monkeypatch.setattr(submission_service.settings, "submit_rate_per_minute", 10000)
    monkeypatch.setattr(submission_service.settings, "submit_pending_limit", 50)

    p1 = await publish_flow(admin, slug=f"p5r-worker-{uuid.uuid4().hex[:8]}")
    p2 = await publish_flow(admin, slug=f"p5r-worker-{uuid.uuid4().hex[:8]}")
    contest = await make_contest(
        admin,
        [p1, p2],
        start_delta=timedelta(minutes=-5),
        end_delta=timedelta(minutes=30),
    )
    await register_all(contest["id"], ["alice"])
    alice = users["alice"]
    queue = f"p5r-{uuid.uuid4().hex[:10]}"

    worker = subprocess.Popen(
        _worker_command(queue),
        cwd=BACKEND_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    try:
        first = await _submit_and_verify(
            alice,
            contest,
            "A",
            queue=queue,
            expected_solved=1,
            key=f"p5r-worker-a-{uuid.uuid4().hex}",
        )
        second = await _submit_and_verify(
            alice,
            contest,
            "B",
            queue=queue,
            expected_solved=2,
            key=f"p5r-worker-b-{uuid.uuid4().hex}",
        )
        assert worker.poll() is None, "Worker 处理两条任务期间退出"
        assert first["generation_after"] != first["generation_before"]
        assert second["generation_after"] != second["generation_before"]
        print(f"worker_pid={worker.pid} queue={queue} first={first} second={second}")
    finally:
        worker.terminate()
        try:
            worker.wait(timeout=15)
        except subprocess.TimeoutExpired:
            worker.kill()
            worker.wait(timeout=10)
        if worker.returncode not in (0, 143, 15, -15):
            output = worker.stdout.read().decode(errors="replace") if worker.stdout else ""
            print(f"worker_exit={worker.returncode}\n{output[-4000:]}")
