"""Celery 任务与发件箱（P3 起实现判题任务）。"""

from app.tasks.celery_app import celery_app

__all__ = ["celery_app"]
