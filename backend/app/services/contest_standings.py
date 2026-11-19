"""比赛 ACM 榜单：事实查询、provisional 标记与 Redis 版本化缓存（P5/A6）。"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.config import get_settings
from app.core.db import engine
from app.core.logging import get_logger
from app.core.redis_client import get_redis
from app.core.timeutil import to_rfc3339_ms
from app.models import (
    Contest,
    ContestProblem,
    ContestRegistration,
    JudgeRun,
    Submission,
    User,
)
from app.schemas.contest import (
    ContestStandingProblem,
    ContestStandingsEntry,
    ContestStandingsResponse,
    ContestStandingUser,
)

logger = get_logger("app.contest_standings")
settings = get_settings()

CACHE_PREFIX = "rankings:contest:v1"
RULE_VERSION = "acm-v1"
PENALTY_VERDICTS = {"WA", "TLE", "MLE", "OLE", "RE"}


def _generation_key(contest_id: int) -> str:
    return f"{CACHE_PREFIX}:{contest_id}:generation"


def _cache_key(contest_id: int, generation: str) -> str:
    return f"{CACHE_PREFIX}:{contest_id}:g:{generation}"


def _decode(value: bytes | str | None) -> str | None:
    if value is None:
        return None
    return value.decode() if isinstance(value, bytes) else value


async def read_generation(contest_id: int) -> str | None:
    """只读当前代次；不初始化，供写入前复核，避免旧计算写入新代键。"""
    try:
        return _decode(await get_redis().get(_generation_key(contest_id)))
    except Exception as exc:
        logger.warning("contest_generation_read_failed", contest_id=contest_id, error=str(exc))
        return None


async def current_generation(contest_id: int) -> str | None:
    try:
        redis = get_redis()
        generation = _decode(await redis.get(_generation_key(contest_id)))
        if generation:
            return generation
        await redis.set(_generation_key(contest_id), uuid4().hex, nx=True)
        return _decode(await redis.get(_generation_key(contest_id)))
    except Exception as exc:
        logger.warning("contest_generation_read_failed", contest_id=contest_id, error=str(exc))
        return None


@asynccontextmanager
async def fact_snapshot(contest_id: int) -> AsyncIterator[tuple[AsyncSession, Contest]]:
    """独立只读事务的 REPEATABLE READ 快照。

    API 在进入本服务前已用请求会话读取过比赛配置；为使计分配置、题目、资格、
    提交与 run 来自同一快照，这里在第一次查询前把隔离级别固定为 REPEATABLE READ，
    并重新读取比赛行。GET 与 CLI 重建共用这一入口。
    """
    from app.core.errors import AppError

    async with engine.connect() as connection:
        connection = await connection.execution_options(isolation_level="REPEATABLE READ")
        async with AsyncSession(bind=connection, expire_on_commit=False) as db:
            contest = await db.get(Contest, contest_id)
            if contest is None:
                raise AppError("NOT_FOUND", "比赛不存在", 404)
            yield db, contest


async def invalidate_contest_standings(contest_id: int) -> bool:
    try:
        await get_redis().set(_generation_key(contest_id), uuid4().hex)
        return True
    except Exception as exc:
        logger.warning("contest_standings_invalidate_failed", contest_id=contest_id, error=str(exc))
        return False


async def invalidate_for_run(run_id: int) -> None:
    """结果发布后按提交上下文失效对应比赛缓存。"""
    try:
        from app.core.db import session_scope

        async with session_scope() as db:
            row = (
                await db.execute(
                    select(Submission.contest_id)
                    .join(JudgeRun, JudgeRun.submission_id == Submission.id)
                    .where(JudgeRun.id == run_id)
                )
            ).scalar_one_or_none()
        if row is not None:
            await invalidate_contest_standings(row)
    except Exception as exc:
        logger.warning("contest_standings_invalidate_run_failed", run_id=run_id, error=str(exc))


async def invalidate_for_user(user_id: int) -> None:
    """账号资格变化后按报名或正式提交关联失效受影响比赛。"""
    try:
        from app.core.db import session_scope

        async with session_scope() as db:
            rows = (
                await db.execute(
                    select(ContestRegistration.contest_id)
                    .where(ContestRegistration.user_id == user_id)
                    .union(
                        select(Submission.contest_id).where(
                            Submission.user_id == user_id,
                            Submission.contest_id.is_not(None),
                        )
                    )
                )
            ).all()
        for row in rows:
            contest_id = row[0]
            if contest_id is not None:
                await invalidate_contest_standings(int(contest_id))
    except Exception as exc:
        logger.warning("contest_standings_invalidate_user_failed", user_id=user_id, error=str(exc))


def _serialize_problem(
    label: str,
    status: str,
    attempts: int,
    penalty_seconds: int,
    first_ac_at: datetime | None,
) -> dict[str, Any]:
    return {
        "label": label,
        "status": status,
        "attempts": attempts,
        "penalty_seconds": penalty_seconds,
        "first_ac_at": to_rfc3339_ms(first_ac_at) if first_ac_at else None,
    }


def score_entries(
    *,
    contest: Any,
    problems: Sequence[Any],
    submissions: Sequence[Mapping[Any, Any]],
    users: Sequence[Any],
) -> dict[str, Any]:
    """纯计分：输入同一快照中的比赛、题目、正式提交与合格账号。"""
    by_user: dict[int, dict[int | None, list[dict[str, Any]]]] = {}
    pending_total = 0
    unresolved_se = 0
    for row in submissions:
        if not row["is_official"]:
            continue
        item: dict[str, Any] = dict(row)
        by_user.setdefault(item["user_id"], {}).setdefault(item["contest_problem_id"], []).append(
            item
        )
        if item["current_state"] != "FINISHED":
            pending_total += 1
        if item["current_verdict"] == "SE" and item["se_acknowledged_at"] is None:
            unresolved_se += 1

    entries: list[dict[str, Any]] = []
    for user in users:
        user_rows = by_user.get(user.id, {})
        solved = 0
        penalty = 0
        last_ac: datetime | None = None
        pending_entry = 0
        wrong_entry = 0
        ce_entry = 0
        se_entry = 0
        problem_items: list[dict[str, Any]] = []
        for problem in problems:
            rows = sorted(
                user_rows.get(problem.id, []),
                key=lambda r: (r["submitted_at"], r["id"]),
            )
            attempts = 0
            first_ac: datetime | None = None
            pending = False
            # 状态计数扫完整组正式提交；计分只看首次有效 AC 之前的错误。
            for sub in rows:
                state = sub["current_state"]
                current_verdict = sub["current_verdict"]
                effective_verdict = sub["effective_verdict"]
                # 有效 verdict：已发布结果优先；尚未发布但已终态时取 current。
                scored_verdict = effective_verdict or (
                    current_verdict if state == "FINISHED" else None
                )
                if state != "FINISHED":
                    pending = True
                    # 个人待判按未终态 current run 对应的正式提交逐条计数。
                    pending_entry += 1
                if scored_verdict == "CE":
                    ce_entry += 1
                if current_verdict == "SE":
                    # 确认后仍保留 SE 计数，仅从全榜未确认数移除。
                    se_entry += 1
                if first_ac is not None:
                    continue
                if effective_verdict == "AC":
                    first_ac = sub["submitted_at"]
                    continue
                if scored_verdict in PENALTY_VERDICTS:
                    attempts += 1
            if first_ac is not None:
                solved += 1
                problem_penalty = int((first_ac - contest.start_at).total_seconds())
                problem_penalty += attempts * contest.penalty_seconds
                penalty += problem_penalty
                if last_ac is None or first_ac > last_ac:
                    last_ac = first_ac
                status = "solved"
                problem_items.append(
                    _serialize_problem(problem.label, status, attempts, problem_penalty, first_ac)
                )
            else:
                wrong_entry += attempts
                status = "pending" if pending else ("failed" if rows else "untouched")
                problem_items.append(_serialize_problem(problem.label, status, attempts, 0, None))
        entries.append(
            {
                "user": {"id": str(user.id), "username": user.username, "nickname": user.nickname},
                "solved": solved,
                "penalty_seconds": penalty,
                "last_ac_at": to_rfc3339_ms(last_ac) if last_ac else None,
                "pending_count": pending_entry,
                "wrong_count": wrong_entry,
                "ce_count": ce_entry,
                "se_count": se_entry,
                "problems": problem_items,
                "status": "active",
            }
        )

    entries.sort(
        key=lambda e: (
            -e["solved"],
            e["penalty_seconds"],
            e["last_ac_at"] is None,
            e["last_ac_at"] or "",
            int(e["user"]["id"]),
        )
    )
    previous: tuple[int, int, str | None] | None = None
    rank = 0
    for index, entry in enumerate(entries, start=1):
        key = (entry["solved"], entry["penalty_seconds"], entry["last_ac_at"])
        if key != previous:
            rank = index
            previous = key
        entry["rank"] = rank

    return {
        "generated_at": to_rfc3339_ms(datetime.now(UTC)),
        "entries": entries,
        "provisional": pending_total > 0 or unresolved_se > 0,
        "pending_count": pending_total,
        "unresolved_system_errors": unresolved_se,
    }


async def compute_entries(db: AsyncSession, contest: Contest) -> dict[str, Any]:
    current_run = aliased(JudgeRun)
    effective_run = aliased(JudgeRun)
    submissions = (
        (
            await db.execute(
                select(
                    Submission.id,
                    Submission.user_id,
                    Submission.contest_problem_id,
                    Submission.submitted_at,
                    Submission.is_official,
                    effective_run.verdict.label("effective_verdict"),
                    current_run.state.label("current_state"),
                    current_run.verdict.label("current_verdict"),
                    current_run.se_acknowledged_at.label("se_acknowledged_at"),
                )
                .select_from(Submission)
                .join(effective_run, effective_run.id == Submission.effective_run_id, isouter=True)
                .join(current_run, current_run.id == Submission.current_run_id)
                .where(Submission.contest_id == contest.id, Submission.context == "contest")
            )
        )
        .mappings()
        .all()
    )

    problems = (
        await db.execute(
            select(ContestProblem.id, ContestProblem.label, ContestProblem.ordinal)
            .where(ContestProblem.contest_id == contest.id)
            .order_by(ContestProblem.ordinal)
        )
    ).all()

    registered = (
        (
            await db.execute(
                select(ContestRegistration.user_id).where(
                    ContestRegistration.contest_id == contest.id,
                    ContestRegistration.status == "active",
                )
            )
        )
        .scalars()
        .all()
    )
    participant_ids = set(registered)
    for row in submissions:
        if row.is_official:
            participant_ids.add(row.user_id)
    users = (
        (
            await db.execute(
                select(User).where(
                    User.id.in_(participant_ids),
                    User.role == "user",
                    User.status == "active",
                )
            )
        )
        .scalars()
        .all()
    )

    return score_entries(
        contest=contest,
        problems=problems,
        submissions=submissions,
        users=users,
    )


async def _read_cache(contest_id: int, generation: str) -> dict[str, Any] | None:
    try:
        raw = await get_redis().get(_cache_key(contest_id, generation))
    except Exception as exc:
        logger.warning("contest_cache_read_failed", contest_id=contest_id, error=str(exc))
        return None
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict) or "entries" not in data:
        return None
    return data


async def _write_cache(contest_id: int, generation: str, payload: dict[str, Any]) -> bool:
    try:
        await get_redis().set(
            _cache_key(contest_id, generation),
            json.dumps(payload, ensure_ascii=False),
            ex=settings.rankings_cache_seconds,
        )
        return True
    except Exception as exc:
        logger.warning("contest_cache_write_failed", contest_id=contest_id, error=str(exc))
        return False


async def get_standings(
    db: AsyncSession,
    contest: Contest,
    *,
    page: int,
    page_size: int,
) -> ContestStandingsResponse:
    # 先确定代次，再建立事实快照；结果只写回捕获的那一代。
    generation = await current_generation(contest.id)
    cached = await _read_cache(contest.id, generation) if generation is not None else None
    if cached is not None:
        payload: dict[str, Any] = cached
    else:
        async with fact_snapshot(contest.id) as (snapshot_db, snapshot_contest):
            payload = await compute_entries(snapshot_db, snapshot_contest)
        if generation is not None and await read_generation(contest.id) == generation:
            await _write_cache(contest.id, generation, payload)

    entries = list(payload["entries"])
    total = len(entries)
    start = (page - 1) * page_size
    items = [
        ContestStandingsEntry(
            rank=entry["rank"],
            user=ContestStandingUser(**entry["user"]),
            solved=entry["solved"],
            penalty_seconds=entry["penalty_seconds"],
            last_ac_at=entry["last_ac_at"],
            pending_count=entry["pending_count"],
            wrong_count=entry["wrong_count"],
            ce_count=entry["ce_count"],
            se_count=entry["se_count"],
            problems=[ContestStandingProblem(**p) for p in entry["problems"]],
            status=entry["status"],
        )
        for entry in entries[start : start + page_size]
    ]
    return ContestStandingsResponse(
        items=items,
        page=page,
        page_size=page_size,
        total=total,
        generated_at=payload["generated_at"],
        provisional=payload["provisional"],
        pending_count=payload["pending_count"],
        unresolved_system_errors=payload["unresolved_system_errors"],
    )


async def rebuild_contest_standings(db: AsyncSession, contest_id: int) -> int:
    """CLI 重建入口：与 GET 共用代次优先、一致快照与写入前复核。"""
    generation = await current_generation(contest_id)
    async with fact_snapshot(contest_id) as (snapshot_db, snapshot_contest):
        payload = await compute_entries(snapshot_db, snapshot_contest)
    if generation is not None and await read_generation(contest_id) == generation:
        await _write_cache(contest_id, generation, payload)
    return len(payload["entries"])


__all__ = [
    "compute_entries",
    "current_generation",
    "fact_snapshot",
    "get_standings",
    "invalidate_contest_standings",
    "invalidate_for_run",
    "invalidate_for_user",
    "read_generation",
    "rebuild_contest_standings",
    "score_entries",
]
