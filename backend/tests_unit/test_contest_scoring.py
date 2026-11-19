"""P5-R 计分核心纯函数回归（不依赖 PostgreSQL）。

覆盖 A6R.3/A6R.7 的固定输入：个人待判按提交计数、CE/SE、首次有效 AC 罚时上界、
未通过题 wrong_count、重判保留旧 effective AC 与 SE 确认。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from app.services.contest_standings import score_entries

START = datetime(2026, 11, 19, 10, 0, 0, tzinfo=UTC)
USER = SimpleNamespace(id=1, username="alice", nickname="Alice")
PROBLEM_A = SimpleNamespace(id=1, label="A", ordinal=1)
PROBLEM_B = SimpleNamespace(id=2, label="B", ordinal=2)
CONTEST = SimpleNamespace(start_at=START, penalty_seconds=1200)


def row(
    submission_id: int,
    verdict: str | None,
    *,
    state: str = "FINISHED",
    effective: bool = True,
    acknowledged: bool = False,
    minute: float = 1,
    problem_id: int = 1,
    official: bool = True,
) -> dict:
    submitted = START + timedelta(minutes=minute)
    return {
        "id": submission_id,
        "user_id": USER.id,
        "contest_problem_id": problem_id,
        "submitted_at": submitted,
        "is_official": official,
        # effective 结果与 current 状态无关：重判期间旧 AC 仍然有效。
        "effective_verdict": verdict if effective and verdict != "SE" else None,
        "current_state": state,
        "current_verdict": verdict,
        "se_acknowledged_at": submitted if acknowledged else None,
    }


def score(rows: list[dict], problems: list = None) -> dict:
    return score_entries(
        contest=CONTEST,
        problems=problems or [PROBLEM_A],
        submissions=rows,
        users=[USER],
    )


def test_first_ac_then_ce_se_and_two_pending_count_per_submission():
    result = score(
        [
            row(1, "AC", minute=1),
            row(2, "CE", minute=2),
            row(3, "SE", minute=3),
            row(4, None, state="QUEUED", minute=4),
            row(5, None, state="QUEUED", minute=5),
        ]
    )
    entry = result["entries"][0]
    assert (entry["solved"], entry["penalty_seconds"]) == (1, 60)
    assert (entry["pending_count"], entry["ce_count"], entry["se_count"]) == (2, 1, 1)
    assert entry["problems"][0]["status"] == "solved"
    assert (result["pending_count"], result["unresolved_system_errors"]) == (2, 1)
    assert result["provisional"] is True


def test_unsolved_problem_wrong_count_and_pending():
    result = score(
        [
            row(1, "WA", minute=1, problem_id=PROBLEM_B.id),
            row(2, None, state="QUEUED", minute=2, problem_id=PROBLEM_B.id),
            row(3, None, state="QUEUED", minute=3, problem_id=PROBLEM_B.id),
        ],
        problems=[PROBLEM_B],
    )
    entry = result["entries"][0]
    problem = entry["problems"][0]
    assert problem["status"] == "pending"
    assert (problem["attempts"], problem["penalty_seconds"]) == (1, 0)
    assert (entry["wrong_count"], entry["pending_count"], entry["penalty_seconds"]) == (1, 2, 0)
    assert result["pending_count"] == 2


def test_rejudge_keeps_old_effective_ac_and_adds_pending():
    result = score([row(1, "AC", state="QUEUED", effective=True, minute=1)])
    entry = result["entries"][0]
    assert (entry["solved"], entry["penalty_seconds"]) == (1, 60)
    assert entry["pending_count"] == 1
    assert result["pending_count"] == 1


def test_acknowledged_se_keeps_count_but_clears_unresolved():
    result = score(
        [
            row(1, "AC", minute=1),
            row(2, "CE", minute=2),
            row(3, "SE", minute=3, acknowledged=True),
        ]
    )
    entry = result["entries"][0]
    assert (entry["ce_count"], entry["se_count"]) == (1, 1)
    assert result["unresolved_system_errors"] == 0


def test_errors_after_first_ac_only_count_status_not_penalty():
    result = score(
        [
            row(1, "AC", minute=1),
            row(2, "WA", minute=2),
            row(3, "TLE", minute=3),
        ]
    )
    entry = result["entries"][0]
    assert (entry["solved"], entry["penalty_seconds"]) == (1, 60)
    assert entry["problems"][0]["attempts"] == 0
    assert entry["wrong_count"] == 0


def test_same_timestamp_orders_by_submission_id():
    result = score(
        [
            row(10, "WA", minute=1),
            row(11, "AC", minute=1),
        ]
    )
    entry = result["entries"][0]
    assert (entry["solved"], entry["penalty_seconds"]) == (1, 60 + 1200)


def test_non_official_submission_does_not_count():
    result = score(
        [
            row(1, "AC", minute=1),
            row(2, None, state="QUEUED", minute=2, official=False),
        ]
    )
    assert result["pending_count"] == 0
    assert result["entries"][0]["pending_count"] == 0
