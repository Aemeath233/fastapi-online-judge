"""判题 Celery 任务（Worker 侧）：仅携带 run_id，Worker 重新读取受信配置。"""

from __future__ import annotations

import asyncio

from app.core.logging import get_logger
from app.tasks.celery_app import celery_app

logger = get_logger("app.judge.task")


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

    outcome = asyncio.run(execute_run(int(run_id)))
    logger.info("judge_task_done", run_id=run_id, outcome=outcome)
    return outcome
