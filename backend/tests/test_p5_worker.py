"""P5-R A6R.1：同一真实 Celery Worker 进程连续处理两条任务。

使用诊断探针任务复用判题任务的每任务资源入口，采集两次结果和 Redis 代次；
需要隔离 Redis（compose.test.yml）在 127.0.0.1:16379 可连接。
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import time

import pytest

from app.core.config import get_settings
from app.core.redis_client import get_redis

pytestmark = pytest.mark.broker


def test_real_worker_handles_two_sequential_tasks():
    from app.services import contest_standings
    from app.tasks.celery_app import celery_app
    from app.tasks.judge import cache_invalidate_probe  # noqa: F401  注册任务

    assert "16379" in get_settings().redis_url
    backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    before = asyncio.run(contest_standings.current_generation(-1))

    def submit():
        return celery_app.send_task("oj.cache_invalidate_probe", args=[-1])

    first, second = submit(), submit()
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "celery",
            "-A",
            "app.tasks.celery_app:celery_app",
            "worker",
            "--pool=solo",
            "--loglevel=warning",
        ],
        cwd=backend_dir,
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
    assert asyncio.run(get_redis().ping()) is True
