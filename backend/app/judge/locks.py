"""判题行锁顺序（P3-R 统一）：submission → run。

领取、恢复、逐点写入与最终发布全部通过本模块取得行锁，并在锁等待后刷新
ORM identity map（``populate_existing``），资格判断只使用数据库当前值。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import JudgeRun, Submission


async def lock_submission(db: AsyncSession, submission_id: int) -> Submission | None:
    return (
        await db.execute(
            select(Submission)
            .where(Submission.id == submission_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()


async def lock_run(db: AsyncSession, run_id: int) -> JudgeRun | None:
    return (
        await db.execute(
            select(JudgeRun)
            .where(JudgeRun.id == run_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()


async def submission_id_for_run(db: AsyncSession, run_id: int) -> int | None:
    return (
        await db.execute(select(JudgeRun.submission_id).where(JudgeRun.id == run_id))
    ).scalar_one_or_none()


async def db_now(db: AsyncSession) -> datetime:
    return (await db.execute(select(func.clock_timestamp()))).scalar_one()


__all__ = ["lock_submission", "lock_run", "submission_id_for_run", "db_now"]
