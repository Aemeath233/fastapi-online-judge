"""判题 Celery 任务（Worker 侧）：仅携带 run_id，Worker 重新读取受信配置。

每条消息在独立事件循环内执行；循环关闭前归还该循环持有的 Redis 客户端与
SQLAlchemy 连接池连接，避免下一条消息复用已关闭循环上的异步资源。诊断探针
任务复用同一入口，便于在同一真实 Worker 进程验证连续任务的资源生命周期。
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from uuid import UUID

from app.core.logging import get_logger
from app.tasks.celery_app import celery_app

logger = get_logger("app.judge.task")


def run_in_owned_loop[T](factory: Callable[[], Awaitable[T]]) -> T:
    """每次调用拥有并关闭一个事件循环，退出前归还循环绑定的异步资源。"""

    async def _run() -> T:
        from app.core.db import engine
        from app.core.redis_client import dispose_redis

        try:
            return await factory()
        finally:
            # 正常结束、异常和心跳清理由调用方在协程内完成；这里只归还循环资源。
            await dispose_redis()
            await engine.dispose(close=True)

    return asyncio.run(_run())


@celery_app.task(
    name="oj.judge_run",
    bind=True,
    acks_late=True,
    reject_on_worker_lost=True,
    soft_time_limit=210,
    time_limit=240,
)
def judge_run_task(self, run_id: int) -> str:  # noqa: ANN001
    from app.judge.runner import execute_run

    outcome = run_in_owned_loop(lambda: execute_run(int(run_id)))
    logger.info("judge_task_done", run_id=run_id, outcome=outcome)
    return outcome


@celery_app.task(name="oj.trial_run", ignore_result=True, soft_time_limit=110, time_limit=120)
def trial_run_task(run_id: str) -> None:
    from app.services.trial_runs import process_trial

    run_in_owned_loop(lambda: process_trial(UUID(run_id)))


@celery_app.task(name="oj.cache_invalidate_probe")
def cache_invalidate_probe(contest_id: int) -> bool:
    """诊断探针：与判题任务共用每任务资源入口，推进一次指定比赛的缓存代次。"""
    from app.services.contest_standings import invalidate_contest_standings

    return run_in_owned_loop(lambda: invalidate_contest_standings(int(contest_id)))
