"""Celery 应用（P1 只建立骨架与连通性冒烟；判题任务在 P3 接入）。"""

from __future__ import annotations

from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "oj",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.tasks.judge"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    broker_connection_retry_on_startup=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
)


@celery_app.task(name="oj.smoke")
def smoke(x: int) -> int:
    """连通性冒烟任务：验证 broker 收发（P1 依赖锁定验证用）。"""
    return x + 1
