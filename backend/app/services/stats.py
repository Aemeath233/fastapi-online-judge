"""公开练习统计与个人统计（IMPLEMENTATION_PLAN §9.1、API_CONTRACT §3.1/§8）。

- 公开口径：practice 上下文 + 当前 public/published 题目 + effective run 结果。
- 本人统计：本人全部提交（含比赛上下文），用于个人页区分公开榜范围。
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.user import PublicPracticeStats

_PUBLIC_STATS_SQL = text(
    """
    SELECT
        (SELECT count(*) FROM (
            SELECT s.problem_id
            FROM submissions s
            JOIN judge_runs r ON r.id = s.effective_run_id AND r.verdict = 'AC'
            JOIN problems p ON p.id = s.problem_id
            WHERE s.user_id = :user_id AND s.context = 'practice'
              AND p.visibility = 'public' AND p.status = 'published'
            GROUP BY s.problem_id
        ) solved) AS practice_solved,
        (SELECT max(s.submitted_at)
         FROM submissions s
         JOIN judge_runs r ON r.id = s.effective_run_id AND r.verdict = 'AC'
         JOIN problems p ON p.id = s.problem_id
         WHERE s.user_id = :user_id AND s.context = 'practice'
           AND p.visibility = 'public' AND p.status = 'published') AS last_ac_at,
        (SELECT count(*) FROM submissions s
         JOIN problems p ON p.id = s.problem_id
         WHERE s.user_id = :user_id AND s.context = 'practice'
           AND p.visibility = 'public' AND p.status = 'published') AS practice_submissions,
        (SELECT count(*) FROM submissions s
         JOIN judge_runs r ON r.id = s.effective_run_id AND r.verdict = 'AC'
         JOIN problems p ON p.id = s.problem_id
         WHERE s.user_id = :user_id AND s.context = 'practice'
           AND p.visibility = 'public' AND p.status = 'published') AS practice_accepted
    """
)

_OWN_STATS_SQL = text(
    """
    SELECT
        (SELECT count(DISTINCT s.problem_id)
         FROM submissions s
         JOIN judge_runs r ON r.id = s.effective_run_id AND r.verdict = 'AC'
         WHERE s.user_id = :user_id) AS practice_solved,
        (SELECT max(s.submitted_at)
         FROM submissions s
         JOIN judge_runs r ON r.id = s.effective_run_id AND r.verdict = 'AC'
         WHERE s.user_id = :user_id) AS last_ac_at,
        (SELECT count(*) FROM submissions s WHERE s.user_id = :user_id) AS practice_submissions,
        (SELECT count(*) FROM submissions s
         JOIN judge_runs r ON r.id = s.effective_run_id AND r.verdict = 'AC'
         WHERE s.user_id = :user_id) AS practice_accepted
    """
)


def _stats_from_row(row) -> PublicPracticeStats:  # noqa: ANN001
    return PublicPracticeStats(
        practice_solved=int(row.practice_solved or 0),
        practice_submissions=int(row.practice_submissions or 0),
        practice_accepted=int(row.practice_accepted or 0),
        last_ac_at=row.last_ac_at,
    )


async def public_practice_stats(db: AsyncSession, user_id: int) -> PublicPracticeStats:
    row = (await db.execute(_PUBLIC_STATS_SQL, {"user_id": user_id})).one()
    return _stats_from_row(row)


async def own_stats(db: AsyncSession, user_id: int) -> PublicPracticeStats:
    row = (await db.execute(_OWN_STATS_SQL, {"user_id": user_id})).one()
    return _stats_from_row(row)


def empty_stats() -> PublicPracticeStats:
    return PublicPracticeStats(
        practice_solved=0,
        practice_submissions=0,
        practice_accepted=0,
        last_ac_at=None,
    )


__all__ = ["public_practice_stats", "own_stats", "empty_stats"]
