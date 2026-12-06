"""Owner-only practice progress. Redis only wakes a fresh, authorized DB read."""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from collections.abc import AsyncIterator
from dataclasses import dataclass
from time import monotonic

from fastapi import Request
from redis.exceptions import RedisError
from sqlalchemy import func, or_, select
from starlette.responses import StreamingResponse

from app.api.deps import get_optional_user
from app.core.db import session_factory
from app.core.errors import AppError
from app.core.redis_client import get_redis
from app.judge.progress import progress_channel
from app.models import JudgeCaseResult, JudgeRun, ProblemVersion, Submission, TestSuite
from app.schemas.common import parse_positive_big_id

_open: Counter[int] = Counter()


@dataclass(frozen=True, slots=True)
class Progress:
    run_id: int
    state: str
    generation: int
    completed: int
    total: int

    def event(self) -> str:
        data = json.dumps({
            "state": self.state,
            "generation": self.generation,
            "completed": self.completed,
            "total": self.total,
        }, separators=(",", ":"))
        return f"event: progress\ndata: {data}\n\n"


def _not_found() -> AppError:
    return AppError("NOT_FOUND", "提交不存在", 404)


async def _read(request: Request, submission_id: int) -> tuple[int, Progress] | None:
    # Never hold a DB connection while the browser waits. Revalidate the cookie,
    # independently of the cached request state used by the ordinary HTTP endpoints.
    fresh = Request({**request.scope, "state": {}})
    async with session_factory() as db:
        viewer = await get_optional_user(fresh, db)
        if viewer is None:
            return None
        completed = (
            select(func.count(JudgeCaseResult.id))
            .where(
                JudgeCaseResult.run_id == JudgeRun.id,
                JudgeCaseResult.verdict != "SKIPPED",
                or_(
                    JudgeRun.state == "FINISHED",
                    JudgeCaseResult.attempt_token == JudgeRun.attempt_token,
                ),
            )
            .correlate(JudgeRun)
            .scalar_subquery()
        )
        stmt = (
            select(
                JudgeRun.id, JudgeRun.state, JudgeRun.generation, completed,
                func.coalesce(TestSuite.case_count, 0),
            )
            .select_from(Submission)
            .join(JudgeRun, JudgeRun.id == Submission.current_run_id)
            .join(ProblemVersion, ProblemVersion.id == JudgeRun.problem_version_id)
            .outerjoin(TestSuite, TestSuite.id == ProblemVersion.test_suite_id)
            .where(Submission.id == submission_id, Submission.context == "practice")
        )
        if viewer.role != "admin":
            stmt = stmt.where(Submission.user_id == viewer.id)
        row = (await db.execute(stmt)).one_or_none()
        return None if row is None else (viewer.id, Progress(*row))


async def _stream(
    request: Request, submission_id: int, owner: int, initial: Progress,
) -> AsyncIterator[str]:
    if _open.total() >= 64 or _open[owner] >= 3:
        return  # early EOF uses the same fallback as a disconnect
    _open[owner] += 1
    try:
        if initial.state == "FINISHED":
            yield initial.event()
            return
        end = monotonic() + 40
        last = None
        try:
            async with get_redis().pubsub(ignore_subscribe_messages=True) as channel:
                await asyncio.wait_for(channel.subscribe(progress_channel(initial.run_id)), 2)
                while monotonic() < end:
                    snapshot = await _read(request, submission_id)
                    if snapshot is None or snapshot[0] != owner:
                        return
                    _, value = snapshot
                    if value.run_id != initial.run_id:
                        return  # normal polling reads the replacement generation
                    yield value.event() if value != last else ": keep-alive\n\n"
                    last = value
                    if value.state == "FINISHED":
                        return
                    # Throttle checks for a burst of quick test cases.
                    if await channel.get_message(timeout=8) is not None:
                        await asyncio.sleep(.20)
                        for _ in range(64):
                            if await channel.get_message(timeout=0) is None:
                                break
        except (RedisError, OSError, TimeoutError):
            return
    finally:
        _open[owner] -= 1
        if not _open[owner]:
            del _open[owner]


async def submission_progress_response(request: Request, submission_id: str) -> StreamingResponse:
    try:
        sid = parse_positive_big_id(submission_id)
    except ValueError:
        raise _not_found() from None
    initial = await _read(request, sid)
    if initial is None:
        raise _not_found()
    owner, snapshot = initial
    return StreamingResponse(
        _stream(request, sid, owner, snapshot),
        media_type="text/event-stream",
        headers={"Cache-Control": "private, no-store", "X-Accel-Buffering": "no"},
    )
