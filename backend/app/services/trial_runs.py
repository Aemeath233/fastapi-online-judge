"""Ephemeral trial jobs, separate from the submission journal."""

from __future__ import annotations

import asyncio
import time
from uuid import UUID, uuid4

from pydantic import BaseModel
from redis.exceptions import RedisError

from app.core.db import session_scope
from app.core.errors import AppError
from app.core.logging import get_logger
from app.core.redis_client import get_redis
from app.models import LanguageProfile, ProblemVersion
from app.schemas.trial_run import TrialMode, TrialRunResult

_TTL = 600
_EXPIRES_AFTER = 180
logger = get_logger("app.judge.trial")


class TrialJob(BaseModel):
    id: UUID
    owner_id: int
    profile_id: int
    version_id: int
    mode: TrialMode
    source: str
    custom_input: str
    sample_ordinal: int | None = None


class TrialRecord(BaseModel):
    owner_id: int
    queued_at: float
    result: TrialRunResult


def _result_key(id_: UUID) -> str:
    return f"trial:result:{id_}"


def _job_key(id_: UUID) -> str:
    return f"trial:job:{id_}"


def _unavailable() -> AppError:
    return AppError("SERVICE_UNAVAILABLE", "试运行暂不可用，请稍后再试", 503)


async def enqueue_trial(
    *,
    owner_id: int,
    profile_id: int,
    version_id: int,
    mode: TrialMode,
    source: str,
    custom_input: str,
    sample_ordinal: int | None,
) -> UUID:
    from app.tasks.celery_app import celery_app

    id_ = uuid4()
    job = TrialJob(
        id=id_,
        owner_id=owner_id,
        profile_id=profile_id,
        version_id=version_id,
        mode=mode,
        source=source,
        custom_input=custom_input,
        sample_ordinal=sample_ordinal,
    )
    result_key, job_key = _result_key(id_), _job_key(id_)
    record = TrialRecord(
        owner_id=owner_id,
        queued_at=time.time(),
        result=TrialRunResult(id=id_, mode=mode),
    )
    redis = get_redis()
    try:
        pipe = redis.pipeline()
        pipe.set(result_key, record.model_dump_json(), ex=_TTL)
        pipe.set(job_key, job.model_dump_json(), ex=_EXPIRES_AFTER)
        await pipe.execute()
        await asyncio.to_thread(
            celery_app.send_task,
            "oj.trial_run",
            args=[str(id_)],
            expires=85,
            priority=9,
            retry=False,
            ignore_result=True,
        )
    except Exception as exc:
        logger.warning("trial_enqueue_failed", error_type=type(exc).__name__)
        try:
            await redis.delete(result_key, job_key)
        except RedisError:
            pass
        raise _unavailable() from None
    return id_


async def read_trial(id_: UUID, owner_id: int) -> TrialRunResult:
    try:
        raw = await get_redis().get(_result_key(id_))
    except RedisError:
        raise _unavailable() from None
    record = TrialRecord.model_validate_json(raw) if raw is not None else None
    if record is None or record.owner_id != owner_id:
        raise AppError("NOT_FOUND", "试运行不存在或结果已过期", 404)
    if (
        record.result.state in ("QUEUED", "RUNNING")
        and time.time() - record.queued_at > _EXPIRES_AFTER
    ):
        return record.result.model_copy(
            update={"state": "FAILED", "message": "试运行等待超时，请重试"}
        )
    return record.result


async def process_trial(id_: UUID) -> None:
    from app.judge.trial import execute_trial

    redis = get_redis()
    result_key = _result_key(id_)
    raw_job = await redis.getdel(_job_key(id_))
    raw_record = await redis.get(result_key)
    if raw_job is None or raw_record is None:
        return
    job = TrialJob.model_validate_json(raw_job)
    record = TrialRecord.model_validate_json(raw_record)
    record.result.state = "RUNNING"
    await redis.set(result_key, record.model_dump_json(), ex=_TTL)
    try:
        async with session_scope() as db:
            profile = await db.get(LanguageProfile, job.profile_id)
            version = await db.get(ProblemVersion, job.version_id)
        if profile is None or version is None:
            raise ValueError("trial target missing")
        async with asyncio.timeout(90):
            record.result = await execute_trial(
                id_,
                job.mode,
                profile,
                version,
                job.source,
                job.custom_input,
                sample_ordinal=job.sample_ordinal,
            )
    except Exception as exc:
        logger.warning("trial_failed", trial_id=str(id_), error_type=type(exc).__name__)
        record.result = TrialRunResult(
            id=id_,
            mode=job.mode,
            state="FAILED",
            message="试运行未完成，请稍后重试",
        )
    await redis.set(result_key, record.model_dump_json(), ex=_TTL)
