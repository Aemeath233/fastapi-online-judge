"""练习排行榜：PostgreSQL 事实查询 + Redis 短期可重建缓存（方案 §9、契约 §8）。

缓存保存完整已排序条目（含 rank），分页在内存完成；TTL 由配置控制。
缓存清空或不可用时从 PostgreSQL 重新计算，结果一致。
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.redis_client import get_redis
from app.core.timeutil import to_rfc3339_ms
from app.schemas.rankings import (
    PracticeRankingEntry,
    PracticeRankingResponse,
    RankingUser,
)

logger = get_logger("app.rankings")
settings = get_settings()

CACHE_PREFIX = "rankings:practice:v1"
LEGACY_CACHE_KEY = CACHE_PREFIX
GENERATION_KEY = f"{CACHE_PREFIX}:generation"
RULE_VERSION = "practice-v1"

_RANKING_SQL = text(
    """
    WITH valid AS (
        SELECT s.user_id, s.problem_id, min(s.submitted_at) AS first_ac_at
        FROM submissions s
        JOIN judge_runs r ON r.id = s.effective_run_id AND r.verdict = 'AC'
        JOIN problems p ON p.id = s.problem_id
        WHERE s.context = 'practice'
          AND p.visibility = 'public' AND p.status = 'published'
        GROUP BY s.user_id, s.problem_id
    ),
    solved AS (
        SELECT user_id, count(*) AS solved_count, max(first_ac_at) AS last_ac_at
        FROM valid GROUP BY user_id
    ),
    totals AS (
        SELECT s.user_id,
               count(*) AS practice_submissions,
               count(*) FILTER (WHERE r.verdict = 'AC') AS practice_accepted
        FROM submissions s
        LEFT JOIN judge_runs r ON r.id = s.effective_run_id
        JOIN problems p ON p.id = s.problem_id
        WHERE s.context = 'practice'
          AND p.visibility = 'public' AND p.status = 'published'
        GROUP BY s.user_id
    )
    SELECT u.id, u.username, u.nickname,
           coalesce(s.solved_count, 0) AS solved,
           s.last_ac_at,
           coalesce(t.practice_submissions, 0) AS practice_submissions,
           coalesce(t.practice_accepted, 0) AS practice_accepted
    FROM users u
    LEFT JOIN solved s ON s.user_id = u.id
    LEFT JOIN totals t ON t.user_id = u.id
    WHERE u.role = 'user' AND u.status = 'active'
    ORDER BY solved DESC, s.last_ac_at ASC NULLS LAST, u.id ASC
    """
)


def _assign_ranks(rows: list[dict[str, Any]]) -> None:
    previous: tuple[int, str | None] | None = None
    rank = 0
    for index, row in enumerate(rows, start=1):
        key = (row["solved"], row["last_ac_at"])
        if key != previous:
            rank = index
            previous = key
        row["rank"] = rank


def _row_to_entry(row: dict[str, Any]) -> PracticeRankingEntry:
    return PracticeRankingEntry(
        rank=row["rank"],
        user=RankingUser(id=row["id"], username=row["username"], nickname=row["nickname"]),
        solved=row["solved"],
        last_ac_at=_parse_time(row["last_ac_at"]),
        practice_submissions=row["practice_submissions"],
        practice_accepted=row["practice_accepted"],
    )


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


async def compute_entries(db: AsyncSession) -> list[dict[str, Any]]:
    result = await db.execute(_RANKING_SQL)
    rows = []
    for item in result.mappings():
        rows.append(
            {
                "id": str(item["id"]),
                "username": item["username"],
                "nickname": item["nickname"],
                "solved": int(item["solved"]),
                "last_ac_at": to_rfc3339_ms(item["last_ac_at"]) if item["last_ac_at"] else None,
                "practice_submissions": int(item["practice_submissions"]),
                "practice_accepted": int(item["practice_accepted"]),
            }
        )
    _assign_ranks(rows)
    return rows


def _payload(rows: list[dict[str, Any]], generated_at: datetime) -> dict[str, Any]:
    return {"generated_at": to_rfc3339_ms(generated_at), "entries": rows}


def _cache_key(generation: str) -> str:
    return f"{CACHE_PREFIX}:g:{generation}"


def _decode(value: bytes | str | None) -> str | None:
    if value is None:
        return None
    return value.decode() if isinstance(value, bytes) else value


async def current_generation() -> str | None:
    """读取共享缓存代次；缺失时以随机令牌原子初始化。

    随机令牌保证 Redis 清空/重启后旧代次不会与新代次复用；
    Redis 不可用时返回 None，调用方回源数据库且不写缓存。
    """
    try:
        redis = get_redis()
        generation = _decode(await redis.get(GENERATION_KEY))
        if generation:
            return generation
        candidate = uuid4().hex
        created = await redis.set(GENERATION_KEY, candidate, nx=True)
        if created:
            # 旧格式（无代次）缓存按安全未命中处理，随后重建
            await redis.delete(LEGACY_CACHE_KEY)
        return _decode(await redis.get(GENERATION_KEY))
    except Exception as exc:
        logger.warning("rankings_generation_read_failed", error=str(exc))
        return None


async def _read_cache(generation: str) -> dict[str, Any] | None:
    try:
        raw = await get_redis().get(_cache_key(generation))
    except Exception as exc:
        logger.warning("rankings_cache_read_failed", error=str(exc))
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


async def _write_cache(generation: str, rows: list[dict[str, Any]], generated_at: datetime) -> bool:
    try:
        await get_redis().set(
            _cache_key(generation),
            json.dumps(_payload(rows, generated_at), ensure_ascii=False),
            ex=settings.rankings_cache_seconds,
        )
        return True
    except Exception as exc:
        logger.warning("rankings_cache_write_failed", error=str(exc))
        return False


async def invalidate_practice_cache() -> bool:
    """在数据库事务提交后推进代次；旧代计算只能写入旧代键。"""
    try:
        await get_redis().set(GENERATION_KEY, uuid4().hex)
        return True
    except Exception as exc:
        logger.warning("rankings_cache_invalidate_failed", error=str(exc))
        return False


async def rebuild_practice_cache(db: AsyncSession) -> int:
    generation = await current_generation()
    generated_at = datetime.now(UTC)
    rows = await compute_entries(db)
    if generation is not None:
        await _write_cache(generation, rows, generated_at)
    return len(rows)


async def get_practice_rankings(
    db: AsyncSession,
    *,
    page: int,
    page_size: int,
    include_zero: bool,
) -> PracticeRankingResponse:
    generation = await current_generation()
    cached = await _read_cache(generation) if generation is not None else None
    if cached is not None:
        rows = list(cached["entries"])
        generated_at = _parse_time(cached.get("generated_at")) or datetime.now(UTC)
        cache_hit = True
    else:
        generated_at = datetime.now(UTC)
        rows = await compute_entries(db)
        if generation is not None:
            # 计算期间若发生失效，代次已推进；本结果只写入旧代键，不成为当前缓存
            await _write_cache(generation, rows, generated_at)
        cache_hit = False

    if not include_zero:
        rows = [row for row in rows if row["solved"] > 0]

    total = len(rows)
    start = (page - 1) * page_size
    items = [_row_to_entry(row) for row in rows[start : start + page_size]]
    return PracticeRankingResponse(
        items=items,
        page=page,
        page_size=page_size,
        total=total,
        generated_at=generated_at,
        cache_hit=cache_hit,
    )
