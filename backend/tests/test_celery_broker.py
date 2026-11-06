"""Celery + Redis 收发验证（锁定 celery 5.7.0 与 redis-py 8.1.0 broker 组合）。

真实 Redis、真实 worker 子进程（Windows 上用 solo 池；Linux 集成在 P3 走 Compose）。
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

pytestmark = pytest.mark.broker


def test_celery_send_receive_roundtrip():
    from app.tasks.celery_app import celery_app

    # 先投递（broker 缓冲），再启动 worker 消费
    async_result = celery_app.send_task("oj.smoke", args=[41])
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
        cwd=BACKEND_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    try:
        deadline = time.time() + 60
        value = None
        while time.time() < deadline:
            try:
                value = async_result.get(timeout=2, propagate=True)
                break
            except Exception:
                if proc.poll() is not None:
                    output = proc.stdout.read().decode(errors="replace") if proc.stdout else ""
                    pytest.fail(f"worker 退出：{output}")
                continue
        assert value == 42, f"期望 42，实际 {value!r}"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
