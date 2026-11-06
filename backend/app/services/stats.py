"""公开练习统计（P1 返回零值口径；真实计算在提交/榜单落地阶段接入）。"""

from __future__ import annotations

from app.schemas.user import PublicPracticeStats


def empty_stats() -> PublicPracticeStats:
    return PublicPracticeStats(
        practice_solved=0,
        practice_submissions=0,
        practice_accepted=0,
        last_ac_at=None,
    )
