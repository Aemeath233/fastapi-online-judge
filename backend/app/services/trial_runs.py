"""Ephemeral trial jobs, separate from the submission journal."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime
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
_QUEUE_TIMEOUT = 85
_RUN_TIMEOUT = 90
_LEGACY_TIMEOUT = 180
# Atomically replace just the revision we read. A worker and a poller can
# race at the deadline, but only one can claim or finalize the record.
_REPLACE = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] then return 0 end
redis.call('SET', KEYS[1], ARGV[2], 'EX', ARGV[3])
if ARGV[4] == '1' then redis.call('DEL', KEYS[2]) end
return 1
"""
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
    started_at: float | None = None
    result: TrialRunResult


def _result_key(id_: UUID) -> str:
    return f"trial:result:{id_}"


def _job_key(id_: UUID) -> str:
    return f"trial:job:{id_}"


def _unavailable() -> AppError:
    return AppError("SERVICE_UNAVAILABLE", "试运行暂不可用，请稍后再试", 503)


def _expiration(record: TrialRecord, now: float) -> str | None:
    if record.result.state == "QUEUED" and now >= record.queued_at + _QUEUE_TIMEOUT:
        return "试运行等待超时，请重试"
    if record.result.state == "RUNNING":
        deadline = (
            record.started_at + _RUN_TIMEOUT
            if record.started_at is not None
            else record.queued_at + _LEGACY_TIMEOUT
        )
        if now >= deadline:
            return "试运行执行超时，请重试"
    return None


async def _replace_record(
    id_: UUID, previous: str | bytes, record: TrialRecord, *, consume: bool = False
) -> bool:
    return bool(
        await get_redis().eval(
            _REPLACE,
            2,
            _result_key(id_),
            _job_key(id_),
            previous,
            record.model_dump_json(),
            _TTL,
            int(consume),
        )
    )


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
        pipe.set(job_key, job.model_dump_json(), ex=_QUEUE_TIMEOUT)
        await pipe.execute()
        await asyncio.to_thread(
            celery_app.send_task,
            "oj.trial_run",
            args=[str(id_)],
            expires=datetime.fromtimestamp(record.queued_at + _QUEUE_TIMEOUT, UTC),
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
        while True:
            raw = await get_redis().get(_result_key(id_))
            record = TrialRecord.model_validate_json(raw) if raw is not None else None
            if raw is None or record is None or record.owner_id != owner_id:
                raise AppError("NOT_FOUND", "试运行不存在或结果已过期", 404)
            message = _expiration(record, time.time())
            if message is None:
                return record.result
            record.result.state = "FAILED"
            record.result.message = message
            if await _replace_record(id_, raw, record, consume=True):
                return record.result
    except RedisError:
        raise _unavailable() from None


async def process_trial(id_: UUID) -> None:
    from app.judge.trial import execute_trial

    redis = get_redis()
    raw_record = await redis.get(_result_key(id_))
    raw_job = await redis.get(_job_key(id_))
    if raw_job is None or raw_record is None:
        return
    job = TrialJob.model_validate_json(raw_job)
    record = TrialRecord.model_validate_json(raw_record)
    started = time.time()
    if record.result.state != "QUEUED" or _expiration(record, started) is not None:
        return
    record.started_at = started
    record.result.state = "RUNNING"
    running_revision = record.model_dump_json()
    if not await _replace_record(id_, raw_record, record, consume=True):
        return
    try:
        async with asyncio.timeout(max(0, started + _RUN_TIMEOUT - time.time())):
            async with session_scope() as db:
                profile = await db.get(LanguageProfile, job.profile_id)
                version = await db.get(ProblemVersion, job.version_id)
            if profile is None or version is None:
                raise ValueError("trial target missing")
            result = await execute_trial(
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
        result = TrialRunResult(
            id=id_,
            mode=job.mode,
            state="FAILED",
            message="试运行未完成，请稍后重试",
        )
    message = _expiration(record, time.time())
    if message is not None:
        record.result.state = "FAILED"
        record.result.message = message
    else:
        record.result = result
    await _replace_record(id_, running_revision, record)
