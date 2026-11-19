"""P5-R 补修回归（A6R）：榜单失效、重建快照、状态计数、截止与重放授权。

除标记的 Worker 用例外均使用专用测试数据库/Redis；固定截止用数据库时钟，
并发同步用 threading/asyncio 事件并设超时。真实 go-judge 用例在 test_judge_real.py。
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.redis_client import get_redis
from app.judge import dispatcher, runner
from app.models import (
    Contest,
    ContestRegistration,
    IdempotencyRecord,
    JudgeRun,
    OutboxEvent,
    Submission,
    User,
)
from app.services import contest_service, contest_standings, submission_service
from tests.conftest import get_csrf, write
from tests.test_admin_problems import publish_flow
from tests.test_contests import (
    CPP_SOURCE,
    admin,
    contest_submit,
    make_contest,
    register_all,
    seed_contest_submission,
    set_times,
    standings,
    users,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def relax_limits(monkeypatch):
    monkeypatch.setattr(submission_service.settings, "submit_min_interval_ms", 0)
    monkeypatch.setattr(submission_service.settings, "submit_rate_per_minute", 10000)
    monkeypatch.setattr(submission_service.settings, "submit_pending_limit", 50)
    monkeypatch.setattr(runner.settings, "judge_heartbeat_seconds", 30)


async def _counts() -> tuple[int, int, int]:
    """显式逐项查询，避免 async generator 无法被 tuple() 消费。"""
    async with session_scope() as db:
        submissions = (await db.execute(select(func.count()).select_from(Submission))).scalar_one()
        runs = (await db.execute(select(func.count()).select_from(JudgeRun))).scalar_one()
        outbox = (await db.execute(select(func.count()).select_from(OutboxEvent))).scalar_one()
    return int(submissions), int(runs), int(outbox)


async def _generation(contest_id: int) -> str | None:
    return await contest_standings.read_generation(contest_id)


async def _user_id(username: str) -> int:
    async with session_scope() as db:
        row = (await db.execute(select(User.id).where(User.username == username))).scalar_one()
        return int(row)


# ---------- A6R.1 榜单失效与 Worker 连接 ----------


async def test_board_refreshes_after_accept(admin, users):
    problem = await publish_flow(admin, slug="r1-pending")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-5))
    await register_all(contest["id"], ["alice"])
    assert (await standings(users["alice"], contest["id"]))["pending_count"] == 0
    accepted = await contest_submit(users["alice"], contest["id"], "A")
    assert accepted.status_code == 202, accepted.text
    current = await standings(users["alice"], contest["id"])
    assert current["pending_count"] == 1, current
    assert current["provisional"] is True


async def test_terminal_se_invalidates_contest_board(admin, users, monkeypatch):
    problem = await publish_flow(admin, slug="r1-terminal-se")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-5))
    await register_all(contest["id"], ["alice"])
    _, run_id = await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict=None, minute=1, state="QUEUED"
    )
    assert (await standings(users["alice"], contest["id"]))["pending_count"] == 1

    async def fail_attempt(*_args):
        raise runner.DeterministicError("REVIEW_FAILURE", "test fixture")

    monkeypatch.setattr(runner, "_execute_attempt", fail_attempt)
    assert await runner.execute_run(run_id) == "se"
    current = await standings(users["alice"], contest["id"])
    assert (current["pending_count"], current["unresolved_system_errors"]) == (0, 1), current


async def test_retry_exhausted_se_invalidates_contest_board(admin, users, monkeypatch):
    problem = await publish_flow(admin, slug="r1-retry-se")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-5))
    await register_all(contest["id"], ["alice"])
    _, run_id = await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict=None, minute=1, state="QUEUED"
    )
    # 从上限前一次开始，让真实 claim_run 把 attempt_count 增加到上限。
    async with session_scope() as db:
        run = await db.get(JudgeRun, run_id)
        assert run is not None
        run.attempt_count = runner.settings.judge_max_attempts - 1
    assert (await standings(users["alice"], contest["id"]))["pending_count"] == 1

    async def fail_attempt(*_args):
        raise runner.InfrastructureError("REVIEW_UNAVAILABLE", "test fixture")

    monkeypatch.setattr(runner, "_execute_attempt", fail_attempt)
    assert await runner.execute_run(run_id) == "se"
    async with session_scope() as db:
        run = await db.get(JudgeRun, run_id)
        assert run is not None
        assert (run.state, run.verdict) == ("FINISHED", "SE")
        assert run.attempt_count == runner.settings.judge_max_attempts
        assert run.internal_error_code == "REVIEW_UNAVAILABLE"
    current = await standings(users["alice"], contest["id"])
    assert (current["pending_count"], current["unresolved_system_errors"]) == (0, 1), current


async def test_stale_run_does_not_advance_generation(admin, users, monkeypatch):
    problem = await publish_flow(admin, slug="r1-stale-run")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-5))
    await register_all(contest["id"], ["alice"])
    _, run_id = await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict=None, minute=1, state="QUEUED"
    )
    # 让 current_run 指向另一代，领取必然失败，不应触发任何失效。
    async with session_scope() as db:
        run = await db.get(JudgeRun, run_id)
        assert run is not None
        submission = await db.get(Submission, run.submission_id)
        assert submission is not None
        submission.current_run_id = None
    before = await _generation(int(contest["id"]))
    invalidated = []

    async def spy(*_args):
        invalidated.append(True)

    monkeypatch.setattr(contest_standings, "invalidate_for_run", spy)
    assert await runner.execute_run(run_id) == "skipped"
    assert invalidated == []
    assert await _generation(int(contest["id"])) == before


async def test_registration_and_account_status_invalidate(admin, users):
    problem = await publish_flow(admin, slug="r1-reg-invalidate")
    upcoming = await make_contest(admin, [problem], start_delta=timedelta(minutes=5))
    upcoming_id = int(upcoming["id"])

    async def act_and_check(contest_id: int, call, label: str, expected: int) -> str | None:
        before = await _generation(contest_id)
        response = await call()
        assert response.status_code == expected, (label, response.text())
        after = await _generation(contest_id)
        assert after not in (None, before), (label, before, after)
        return after

    await act_and_check(
        upcoming_id,
        lambda: write(users["alice"], "POST", f"/api/v1/contests/{upcoming['id']}/registration"),
        "register",
        201,
    )
    await act_and_check(
        upcoming_id,
        lambda: write(users["alice"], "DELETE", f"/api/v1/contests/{upcoming['id']}/registration"),
        "unregister",
        204,
    )

    # 账号状态变化用进行中的比赛与已预热榜单，同时核对实际过滤效果。
    running = await make_contest(admin, [problem], start_delta=timedelta(minutes=-5))
    running_id = int(running["id"])
    await register_all(running["id"], ["alice"])
    await seed_contest_submission(
        contest=running, label="A", username="alice", verdict="AC", minute=1
    )
    before = await standings(admin, running["id"])
    assert [row["user"]["username"] for row in before["items"]] == ["alice"]
    alice_id = await _user_id("alice")

    await act_and_check(
        running_id,
        lambda: write(admin, "POST", f"/api/v1/admin/users/{alice_id}/disable"),
        "disable",
        200,
    )
    disabled = await standings(admin, running["id"])
    assert disabled["items"] == []
    await act_and_check(
        running_id,
        lambda: write(admin, "POST", f"/api/v1/admin/users/{alice_id}/enable"),
        "enable",
        200,
    )
    enabled = await standings(admin, running["id"])
    assert [row["user"]["username"] for row in enabled["items"]] == ["alice"]


async def test_worker_redis_survives_sequential_task_loops():
    """同一进程两次 asyncio.run（真实 Redis），第二次不得 Event loop is closed。"""
    assert "16379" in get_settings().redis_url
    script = """
import asyncio
from app.services.contest_standings import invalidate_contest_standings
print([asyncio.run(invalidate_contest_standings(-1)) for _ in range(2)])
"""
    result = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        timeout=15,
        env=dict(os.environ),
    )
    assert result.returncode == 0, result.stderr
    assert "[True, True]" in result.stdout, result.stdout


# ---------- A6R.2 重建与一致快照 ----------


async def test_rebuild_does_not_publish_old_snapshot_to_new_generation(admin, users, monkeypatch):
    problem = await publish_flow(admin, slug="r2-rebuild")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-10))
    contest_id = int(contest["id"])
    await register_all(contest["id"], ["alice"])
    await standings(users["alice"], contest["id"])
    original = contest_standings.compute_entries

    async def compute_then_publish(db, row):
        result = await original(db, row)
        assert result["entries"][0]["solved"] == 0
        await seed_contest_submission(
            contest=contest, label="A", username="alice", verdict="AC", minute=1
        )
        assert await contest_standings.invalidate_contest_standings(contest_id)
        return result

    monkeypatch.setattr(contest_standings, "compute_entries", compute_then_publish)
    async with session_scope() as db:
        await contest_standings.rebuild_contest_standings(db, contest_id)
    monkeypatch.setattr(contest_standings, "compute_entries", original)
    current = await standings(users["alice"], contest["id"])
    assert current["items"][0]["solved"] == 1, current


async def test_consistent_snapshot_during_concurrent_change(admin, users, monkeypatch):
    problem = await publish_flow(admin, slug="r2-snapshot")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-10))
    contest_id = int(contest["id"])
    await register_all(contest["id"], ["alice"])
    await standings(users["alice"], contest["id"])
    original = contest_standings.compute_entries
    entered = asyncio.Event()
    release = asyncio.Event()

    async def slow_compute(db, row):
        # 第一次查询确定 REPEATABLE READ 快照。
        await db.execute(select(func.count()).select_from(Submission))
        entered.set()
        await asyncio.wait_for(release.wait(), timeout=8)
        return await original(db, row)

    # 清掉预热缓存，确保本次读取真正进入 compute_entries。
    await get_redis().flushdb()
    monkeypatch.setattr(contest_standings, "compute_entries", slow_compute)
    async with session_scope() as db:
        contest_row = await db.get(Contest, contest_id)
        assert contest_row is not None
        task = asyncio.create_task(
            contest_standings.get_standings(db, contest_row, page=1, page_size=20)
        )
        await asyncio.wait_for(entered.wait(), timeout=8)
        await seed_contest_submission(
            contest=contest, label="A", username="alice", verdict="AC", minute=1
        )
        assert await contest_standings.invalidate_contest_standings(contest_id)
        release.set()
        stale = await asyncio.wait_for(task, timeout=8)
        assert stale.items[0].solved == 0  # 旧请求允许完成自己的快照
    monkeypatch.setattr(contest_standings, "compute_entries", original)
    current = await standings(users["alice"], contest["id"])
    assert current["items"][0]["solved"] == 1  # 下一次读取看到新事实


async def test_cache_miss_hit_flush_and_rebuild(admin, users):
    problem = await publish_flow(admin, slug="r2-cache")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-10))
    await register_all(contest["id"], ["alice"])
    await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="AC", minute=1
    )
    first = await standings(users["alice"], contest["id"])
    second = await standings(users["alice"], contest["id"])
    assert first["items"] == second["items"]
    assert first["generated_at"] == second["generated_at"]
    await get_redis().flushdb()
    rebuilt = await standings(users["alice"], contest["id"])
    assert rebuilt["items"] == first["items"]
    async with session_scope() as db:
        count = await contest_standings.rebuild_contest_standings(db, int(contest["id"]))
    assert count == 1
    after_cli = await standings(users["alice"], contest["id"])
    assert after_cli["items"] == first["items"]


# ---------- A6R.3 计分与状态计数 ----------


async def test_counts_after_first_ac(admin, users):
    problem = await publish_flow(admin, slug="r3-counts")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-10))
    for minute, verdict, state in [
        (1, "AC", "FINISHED"),
        (2, "CE", "FINISHED"),
        (3, "SE", "FINISHED"),
        (4, None, "QUEUED"),
        (5, None, "QUEUED"),
    ]:
        await seed_contest_submission(
            contest=contest,
            label="A",
            username="alice",
            verdict=verdict,
            minute=minute,
            state=state,
        )
    current = await standings(users["alice"], contest["id"])
    row = current["items"][0]
    assert (current["pending_count"], current["unresolved_system_errors"]) == (2, 1)
    assert (row["pending_count"], row["ce_count"], row["se_count"]) == (2, 1, 1), row
    assert (row["solved"], row["problems"][0]["penalty_seconds"]) == (1, 60), row

    # 确认 SE 后保留 SE 计数，仅清未确认数。
    async with session_scope() as db:
        run = (
            (
                await db.execute(
                    select(JudgeRun).where(
                        JudgeRun.verdict == "SE",
                        JudgeRun.submission_id.in_(
                            select(Submission.id).where(Submission.contest_id == int(contest["id"]))
                        ),
                    )
                )
            )
            .scalars()
            .first()
        )
        assert run is not None
        run.se_acknowledged_at = datetime.now(UTC)
    await contest_standings.invalidate_contest_standings(int(contest["id"]))
    current = await standings(users["alice"], contest["id"])
    assert current["unresolved_system_errors"] == 0
    assert current["items"][0]["se_count"] == 1


async def test_unsolved_wrong_count_and_pending(admin, users):
    problem = await publish_flow(admin, slug="r3-unsolved")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-10))
    for minute, verdict, state in [
        (1, "WA", "FINISHED"),
        (2, None, "QUEUED"),
        (3, None, "QUEUED"),
    ]:
        await seed_contest_submission(
            contest=contest,
            label="A",
            username="alice",
            verdict=verdict,
            minute=minute,
            state=state,
        )
    current = await standings(users["alice"], contest["id"])
    row = current["items"][0]
    assert row["problems"][0]["status"] == "pending"
    assert row["problems"][0]["penalty_seconds"] == 0
    assert (row["wrong_count"], row["pending_count"]) == (1, 2), row


async def test_dispatcher_lease_exhaustion_refreshes_and_keeps_effective(admin, users):
    problem = await publish_flow(admin, slug="r1-lease-exhausted")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-10))
    contest_id = int(contest["id"])
    await register_all(contest["id"], ["alice"])
    submission_id, first_run_id = await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="AC", minute=1
    )
    warmed = await standings(users["alice"], contest["id"])
    assert warmed["items"][0]["solved"] == 1
    penalty = warmed["items"][0]["penalty_seconds"]

    # 第二代重判仍为当前目标，最后一次尝试的租约已过期。
    async with session_scope() as db:
        first_run = await db.get(JudgeRun, first_run_id)
        assert first_run is not None
        now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
        second = JudgeRun(
            submission_id=submission_id,
            generation=2,
            problem_version_id=first_run.problem_version_id,
            language_profile_id=first_run.language_profile_id,
            state="RUNNING",
            attempt_count=runner.settings.judge_max_attempts,
            attempt_token="expired-token",
            queued_at=now - timedelta(minutes=5),
            started_at=now - timedelta(minutes=4),
            lease_expires_at=now - timedelta(seconds=1),
        )
        db.add(second)
        await db.flush()
        submission = await db.get(Submission, submission_id)
        assert submission is not None
        submission.current_run_id = second.id
        second_id = second.id

    during = await standings(users["alice"], contest["id"])
    assert (during["pending_count"], during["unresolved_system_errors"]) == (1, 0), during
    assert during["items"][0]["solved"] == 1

    generation_before = await _generation(contest_id)
    result = await dispatcher.recover_once()
    assert result["exhausted"] == 1
    generation_after = await _generation(contest_id)
    assert generation_after not in (None, generation_before)

    async with session_scope() as db:
        run = await db.get(JudgeRun, second_id)
        assert run is not None
        assert (run.state, run.verdict) == ("FINISHED", "SE")
        assert run.internal_error_code == "LEASE_EXHAUSTED"
        submission = await db.get(Submission, submission_id)
        assert submission is not None
        assert submission.effective_run_id == first_run_id

    current = await standings(users["alice"], contest["id"])
    assert (current["pending_count"], current["unresolved_system_errors"]) == (0, 1), current
    assert current["items"][0]["solved"] == 1
    assert current["items"][0]["penalty_seconds"] == penalty

    # 重复扫描无新写入，不推进代次。
    stable_generation = await _generation(contest_id)
    again = await dispatcher.recover_once()
    assert again["exhausted"] == 0
    assert await _generation(contest_id) == stable_generation


# ---------- A6R.5 时间窗与重放授权 ----------


async def test_four_window_boundaries_with_fixed_clock(admin, users, monkeypatch):
    problem = await publish_flow(admin, slug="r5-boundaries")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-5))
    await register_all(contest["id"], ["alice"])
    start = datetime(2026, 11, 19, 10, 0, 0, tzinfo=UTC)
    end = start + timedelta(seconds=10)
    now_values: list[datetime] = []

    async def fixed_now(_db):
        return now_values[-1]

    monkeypatch.setattr(contest_service, "_now", fixed_now)
    cases = [
        (start - timedelta(microseconds=1), 409),
        (start, 202),
        (end - timedelta(microseconds=1), 202),
        (end, 409),
    ]
    for moment, expected in cases:
        await set_times(contest["id"], start, end)
        now_values.append(moment)
        response = await contest_submit(users["alice"], contest["id"], "A")
        assert response.status_code == expected, (moment, response.text)


async def test_submission_lock_wait_crosses_fixed_database_deadline(admin, users, monkeypatch):
    problem = await publish_flow(admin, slug="r5-fixed-window")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-5))
    contest_id = int(contest["id"])
    await register_all(contest["id"], ["alice"])
    async with session_scope() as db:
        row = await db.get(Contest, contest_id)
        assert row is not None
        db_now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
        deadline = db_now + timedelta(seconds=2)
        row.end_at = deadline
        row.registration_close_at = deadline

    waiting = asyncio.Event()
    original_lock = contest_service._lock_contest

    async def observe_lock(db, selected_id):
        transaction_start = (await db.execute(select(func.now()))).scalar_one()
        assert transaction_start < deadline
        waiting.set()
        return await original_lock(db, selected_id)

    monkeypatch.setattr(contest_service, "_lock_contest", observe_lock)
    before = await _counts()
    async with session_scope() as db:
        await db.execute(select(Contest.id).where(Contest.id == contest_id).with_for_update())
        submission = asyncio.create_task(contest_submit(users["alice"], contest["id"], "A"))
        await asyncio.wait_for(waiting.wait(), timeout=1.5)
        await db.execute(text("SELECT pg_sleep_until(:deadline)"), {"deadline": deadline})
        assert not submission.done()

    response = await asyncio.wait_for(submission, timeout=5)
    assert (response.status_code, response.json()["code"]) == (409, "CONTEST_ENDED")
    assert await _counts() == before


async def _assert_rejected_without_original(
    response, contest_id: int, counts: tuple[int, int, int], generation: str | None
) -> None:
    assert "submission_id" not in response.text
    assert await _counts() == counts
    assert await _generation(contest_id) == generation


async def test_replay_after_normal_end_returns_same_response(admin, users):
    problem = await publish_flow(admin, slug="r5-replay-end")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-5))
    contest_id = int(contest["id"])
    await register_all(contest["id"], ["alice"])
    accepted = await contest_submit(users["alice"], contest_id, "A", key="replay-end-key")
    assert accepted.status_code == 202, accepted.text
    await set_times(
        contest_id, datetime.now(UTC) - timedelta(hours=2), datetime.now(UTC) - timedelta(hours=1)
    )
    counts = await _counts()
    generation = await _generation(contest_id)
    replay = await contest_submit(users["alice"], contest_id, "A", key="replay-end-key")
    assert replay.status_code == 202
    assert replay.json() == accepted.json()
    assert await _counts() == counts
    assert await _generation(contest_id) == generation


async def test_replay_denied_when_registration_lost(admin, users):
    problem = await publish_flow(admin, slug="r5-replay-reg")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-5))
    contest_id = int(contest["id"])
    await register_all(contest["id"], ["alice"])
    accepted = await contest_submit(users["alice"], contest_id, "A", key="replay-reg-key")
    assert accepted.status_code == 202, accepted.text
    alice_id = await _user_id("alice")
    async with session_scope() as db:
        reg = (
            await db.execute(
                select(ContestRegistration).where(
                    ContestRegistration.contest_id == contest_id,
                    ContestRegistration.user_id == alice_id,
                )
            )
        ).scalar_one()
        reg.status = "cancelled"
    counts, generation = await _counts(), await _generation(contest_id)
    denied = await contest_submit(users["alice"], contest_id, "A", key="replay-reg-key")
    assert denied.status_code == 403 and denied.json()["code"] == "CONTEST_NOT_REGISTERED"
    await _assert_rejected_without_original(denied, contest_id, counts, generation)


async def test_replay_after_contest_cancelled_by_admin(admin, users):
    problem = await publish_flow(admin, slug="r5-replay-cancel")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-5))
    contest_id = int(contest["id"])
    await register_all(contest["id"], ["alice"])
    accepted = await contest_submit(users["alice"], contest_id, "A", key="replay-cancel-key")
    assert accepted.status_code == 202, accepted.text
    r = await write(admin, "POST", f"/api/v1/admin/contests/{contest_id}/cancel")
    assert r.status_code == 200, r.text()
    counts, generation = await _counts(), await _generation(contest_id)

    # 原受理账号保持有效会话，重放按目标比赛状态拒绝。
    denied = await contest_submit(users["alice"], contest_id, "A", key="replay-cancel-key")
    assert denied.status_code == 409 and denied.json()["code"] == "CONTEST_CANCELLED"
    await _assert_rejected_without_original(denied, contest_id, counts, generation)

    # 历史读取沿用比赛 GET 权限：原账号仍可读自己的提交，但不能发新提交。
    detail = await users["alice"].get(
        f"/api/v1/contests/{contest_id}/submissions/{accepted.json()['submission_id']}"
    )
    assert detail.status_code == 200, detail.text


async def test_replay_denied_after_account_disabled(admin, users):
    problem = await publish_flow(admin, slug="r5-replay-disabled")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-5))
    contest_id = int(contest["id"])
    await register_all(contest["id"], ["alice"])
    accepted = await contest_submit(users["alice"], contest_id, "A", key="replay-disabled-key")
    assert accepted.status_code == 202, accepted.text
    alice_id = await _user_id("alice")
    r = await write(admin, "POST", f"/api/v1/admin/users/{alice_id}/disable")
    assert r.status_code == 200, r.text()
    counts, generation = await _counts(), await _generation(contest_id)
    denied = await contest_submit(users["alice"], contest_id, "A", key="replay-disabled-key")
    # 当前守卫顺序：/auth/csrf 换发预会话后，写请求在 CurrentUser 处返回 401。
    assert denied.status_code == 401
    await _assert_rejected_without_original(denied, contest_id, counts, generation)


async def test_replay_denied_on_csrf_failure(admin, users):
    problem = await publish_flow(admin, slug="r5-replay-csrf")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-5))
    contest_id = int(contest["id"])
    await register_all(contest["id"], ["alice"])
    accepted = await contest_submit(users["alice"], contest_id, "A", key="replay-csrf-key")
    assert accepted.status_code == 202, accepted.text
    counts, generation = await _counts(), await _generation(contest_id)
    headers = await get_csrf(users["alice"])
    headers["X-CSRF-Token"] = "invalid-token"
    headers["Idempotency-Key"] = "replay-csrf-key"
    denied = await users["alice"].post(
        f"/api/v1/contests/{contest_id}/submissions",
        headers=headers,
        json={"problem_label": "A", "language_key": "cpp17", "source_code": "int main(){}"},
    )
    assert denied.status_code == 403 and denied.json()["code"] == "CSRF_TOKEN_INVALID"
    await _assert_rejected_without_original(denied, contest_id, counts, generation)


async def test_rollback_replay_uses_scalar_ids_and_returns_original_202(admin, users, monkeypatch):
    """真实制造提交事务的 IntegrityError，进入回滚分支后返回原 202。"""
    problem = await publish_flow(admin, slug="r5-rollback-replay")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-5))
    contest_id = int(contest["id"])
    await register_all(contest["id"], ["alice"])
    submission_id, run_id = await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="AC", minute=1
    )
    key = "rollback-replay-key"
    alice_id = await _user_id("alice")
    request_hash = contest_service.contest_request_hash(contest_id, "A", "cpp17", CPP_SOURCE)
    async with session_scope() as db:
        submission = await db.get(Submission, submission_id)
        seed_run = await db.get(JudgeRun, run_id)
        assert submission is not None and seed_run is not None
        payload = submission_service.accepted_payload(submission, seed_run, "cpp17")
        payload["location"] = f"/contests/{contest_id}/submissions/{submission_id}"

    original_lock = contest_service._lock_contest
    injected = asyncio.Event()

    async def inject_record_then_lock(db, selected_id):
        # 在服务完成第二次幂等复查之后、写入提交之前插入原受理记录，
        # 使本次事务在 commit 时触发 idempotency_records 唯一约束。
        async with session_scope() as seed_db:
            seed_db.add(
                IdempotencyRecord(
                    user_id=alice_id,
                    scope="submit.contest",
                    idempotency_key=key,
                    request_hash=request_hash,
                    response=payload,
                )
            )
        injected.set()
        return await original_lock(db, selected_id)

    monkeypatch.setattr(contest_service, "_lock_contest", inject_record_then_lock)
    counts = await _counts()
    response = await contest_submit(users["alice"], contest_id, "A", key=key)
    assert injected.is_set()
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["submission_id"] == submission_id
    assert body["submitted_at"] == payload["submitted_at"]
    assert body["location"] == payload["location"]
    assert await _counts() == counts


async def test_rollback_without_record_reraises_original_integrity_error(admin, users, monkeypatch):
    """回滚后没有匹配记录时，保留原 IntegrityError 而不是改写为业务错误。"""
    problem = await publish_flow(admin, slug="r5-rollback-no-record")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-5))
    contest_id = int(contest["id"])
    await register_all(contest["id"], ["alice"])
    await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="WA", minute=1
    )
    alice_id = await _user_id("alice")
    counts = await _counts()
    sentinel = IntegrityError("INSERT idempotency_records", {}, Exception("duplicate key"))
    original_commit = AsyncSession.commit
    calls = {"count": 0}

    async def failing_commit_once(self):
        # 只让受理事务的第一次 commit 失败；session_scope 退出时恢复正常提交。
        calls["count"] += 1
        if calls["count"] == 1:
            raise sentinel
        return await original_commit(self)

    with monkeypatch.context() as patch:
        patch.setattr(AsyncSession, "commit", failing_commit_once)
        async with session_scope() as db:
            user = await db.get(User, alice_id)
            contest_row = await db.get(Contest, contest_id)
            assert user is not None and contest_row is not None
            with pytest.raises(IntegrityError) as info:
                await contest_service.accept_contest_submission(
                    db,
                    user,
                    contest=contest_row,
                    problem_label="A",
                    language_key="cpp17",
                    source_code=CPP_SOURCE,
                    idempotency_key="rollback-no-record-key",
                )
            assert info.value is sentinel
    assert await _counts() == counts


async def test_cross_contest_same_key_conflicts(admin, users):
    problem = await publish_flow(admin, slug="r5-cross")
    first = await make_contest(admin, [problem], start_delta=timedelta(minutes=-5))
    second = await make_contest(admin, [problem], start_delta=timedelta(minutes=-5))
    await register_all(first["id"], ["alice"])
    await register_all(second["id"], ["alice"])
    accepted = await contest_submit(users["alice"], first["id"], "A", key="cross-key")
    assert accepted.status_code == 202, accepted.text
    counts = await _counts()
    first_generation = await _generation(int(first["id"]))
    second_generation = await _generation(int(second["id"]))

    conflict = await contest_submit(users["alice"], second["id"], "A", key="cross-key")
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_CONFLICT"
    assert "submission_id" not in conflict.text
    assert await _counts() == counts
    assert await _generation(int(first["id"])) == first_generation
    assert await _generation(int(second["id"])) == second_generation


async def test_same_contest_different_content_conflicts(admin, users):
    problem = await publish_flow(admin, slug="r5-conflict")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-5))
    await register_all(contest["id"], ["alice"])
    accepted = await contest_submit(users["alice"], contest["id"], "A", key="conflict-key")
    assert accepted.status_code == 202
    counts, generation = await _counts(), await _generation(int(contest["id"]))
    headers = await get_csrf(users["alice"])
    headers["Idempotency-Key"] = "conflict-key"
    response = await users["alice"].post(
        f"/api/v1/contests/{contest['id']}/submissions",
        headers=headers,
        json={"problem_label": "A", "language_key": "python3", "source_code": "print(1)"},
    )
    assert response.status_code == 409 and response.json()["code"] == "IDEMPOTENCY_KEY_CONFLICT"
    assert "submission_id" not in response.text
    assert await _counts() == counts
    assert await _generation(int(contest["id"])) == generation


async def test_same_key_other_user_is_independent(admin, users):
    problem = await publish_flow(admin, slug="r5-scope")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-5))
    await register_all(contest["id"], ["alice", "bob"])
    first = await contest_submit(users["alice"], contest["id"], "A", key="shared-key")
    assert first.status_code == 202
    before = await _counts()
    second = await contest_submit(users["bob"], contest["id"], "A", key="shared-key")
    assert second.status_code == 202
    assert second.json()["submission_id"] != first.json()["submission_id"]
    after = await _counts()
    assert after[0] == before[0] + 1
    assert after[1] == before[1] + 1
    assert after[2] == before[2] + 1
