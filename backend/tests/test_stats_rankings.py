"""P4 统计与练习榜：effective 口径、去重、重判扣减、并列排名、缓存与重建。"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta, tzinfo
from uuid import uuid4

import httpx
import pytest_asyncio
from sqlalchemy import select

from app.core.db import session_factory, session_scope
from app.core.redis_client import get_redis
from app.models import (
    JudgeRun,
    LanguageProfile,
    Submission,
    User,
)
from app.services import rankings, stats
from tests.conftest import login, register, write
from tests.test_admin_accounts import make_admin
from tests.test_admin_problems import ADMIN_PASSWORD, publish_flow

BASE_TIME = datetime(2026, 11, 6, 8, 0, 0, tzinfo=UTC)
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest_asyncio.fixture
async def admin(app):
    await make_admin()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        response = await login(client, "root", ADMIN_PASSWORD)
        assert response.status_code == 200
        yield client


@pytest_asyncio.fixture
async def users(app):
    clients: dict[str, httpx.AsyncClient] = {}
    for name in ("alice", "bob", "carol", "dave", "erin"):
        client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        )
        response = await register(client, name)
        assert response.status_code == 201
        clients[name] = client
    yield clients
    for client in clients.values():
        await client.aclose()


@pytest_asyncio.fixture
async def problems(admin):
    first = await publish_flow(admin, slug="stats-a")
    second = await publish_flow(admin, slug="stats-b")
    third = await publish_flow(admin, slug="stats-c")
    return [first, second, third]


async def user_id(username: str) -> int:
    async with session_scope() as db:
        user = (await db.execute(select(User).where(User.username == username))).scalar_one()
        return user.id


async def language_id() -> int:
    async with session_scope() as db:
        profile = (
            await db.execute(select(LanguageProfile).where(LanguageProfile.language_key == "cpp17"))
        ).scalar_one()
        return profile.id


async def seed_submission(
    *,
    username: str,
    problem: tuple[str, str, str],
    verdict: str,
    submitted_at: datetime,
    context: str = "practice",
    superseded_by: str | None = None,
) -> int:
    problem_id, version_id, _ = problem
    uid = await user_id(username)
    profile_id = await language_id()
    async with session_scope() as db:
        submission = Submission(
            user_id=uid,
            problem_id=int(problem_id),
            problem_version_id=int(version_id),
            language_profile_id=profile_id,
            source_code="int main(){return 0;}",
            context=context,
            scope=f"submit.{context}",
            is_official=True,
            idempotency_key=f"seed-{uuid4().hex}",
            request_hash="0" * 64,
            submitted_at=submitted_at,
        )
        db.add(submission)
        await db.flush()
        run = JudgeRun(
            submission_id=submission.id,
            generation=1,
            problem_version_id=int(version_id),
            language_profile_id=profile_id,
            state="FINISHED",
            verdict=verdict,
            attempt_count=1,
            queued_at=submitted_at,
            started_at=submitted_at,
            finished_at=submitted_at,
        )
        db.add(run)
        await db.flush()
        submission.current_run_id = run.id
        if verdict != "SE":
            submission.effective_run_id = run.id
        if superseded_by is not None:
            new_run = JudgeRun(
                submission_id=submission.id,
                generation=2,
                problem_version_id=int(version_id),
                language_profile_id=profile_id,
                state="FINISHED",
                verdict=superseded_by,
                attempt_count=1,
                queued_at=submitted_at + timedelta(seconds=1),
                started_at=submitted_at + timedelta(seconds=1),
                finished_at=submitted_at + timedelta(seconds=1),
            )
            db.add(new_run)
            await db.flush()
            submission.current_run_id = new_run.id
            submission.effective_run_id = new_run.id if superseded_by != "SE" else None
        return submission.id


async def seed_practice_set(problems, users) -> None:
    """alice/bob 同解 3 题且最后 AC 相同；carol 解 2 题；dave/erin 零通过。"""
    p1, p2, p3 = problems
    # 每人的 AC 时间：alice 与 bob 完全相同
    base = BASE_TIME
    for problem, offset in ((p1, 0), (p2, 10), (p3, 20)):
        await seed_submission(
            username="alice",
            problem=problem,
            verdict="AC",
            submitted_at=base + timedelta(minutes=offset),
        )
        await seed_submission(
            username="bob",
            problem=problem,
            verdict="AC",
            submitted_at=base + timedelta(minutes=offset),
        )
    await seed_submission(
        username="carol", problem=p1, verdict="AC", submitted_at=base + timedelta(minutes=5)
    )
    await seed_submission(
        username="carol", problem=p2, verdict="AC", submitted_at=base + timedelta(minutes=15)
    )
    for username in ("dave", "erin"):
        await seed_submission(
            username=username, problem=p1, verdict="WA", submitted_at=base + timedelta(minutes=1)
        )


async def test_my_submission_activity_counts_calendar_days(users, problems, client, monkeypatch):
    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:
            return datetime(2026, 11, 25, 8, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(stats, "datetime", FixedDateTime)
    first_day = datetime(2025, 11, 25, 16, tzinfo=UTC)
    last_day = datetime(2026, 11, 24, 16, tzinfo=UTC)
    for timestamp in (
        first_day - timedelta(microseconds=1),
        first_day,
        last_day - timedelta(microseconds=1),
        last_day,
        last_day + timedelta(days=1),
    ):
        await seed_submission(
            username="alice",
            problem=problems[0],
            verdict="WA",
            submitted_at=timestamp,
            superseded_by="AC",
        )
    await seed_submission(
        username="alice",
        problem=problems[0],
        verdict="SE",
        submitted_at=last_day,
        context="contest",
    )
    await seed_submission(username="bob", problem=problems[0], verdict="AC", submitted_at=last_day)

    path = "/api/v1/users/me/activity"
    response = await users["alice"].get(path)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json() == {
        "start_date": "2025-11-26",
        "end_date": "2026-11-25",
        "days": [
            {"date": "2025-11-26", "submissions": 1},
            {"date": "2026-11-24", "submissions": 1},
            {"date": "2026-11-25", "submissions": 2},
        ],
    }
    response = await users["bob"].get(path)
    assert response.status_code == 200
    assert response.json()["days"] == [{"date": "2026-11-25", "submissions": 1}]
    assert (await users["carol"].get(path)).json()["days"] == []
    assert (await client.get(path)).status_code == 401
    assert (await client.get("/api/v1/users/alice/activity")).status_code == 404


async def ranking(client: httpx.AsyncClient, **params) -> dict:
    response = await client.get("/api/v1/rankings/practice", params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def supersede_submission(submission_id: int, verdict: str) -> None:
    async with session_scope() as db:
        submission = (
            await db.execute(select(Submission).where(Submission.id == submission_id))
        ).scalar_one()
        run = JudgeRun(
            submission_id=submission.id,
            generation=2,
            problem_version_id=submission.problem_version_id,
            language_profile_id=submission.language_profile_id,
            state="FINISHED",
            verdict=verdict,
            attempt_count=1,
            queued_at=submission.submitted_at + timedelta(seconds=1),
            started_at=submission.submitted_at + timedelta(seconds=1),
            finished_at=submission.submitted_at + timedelta(seconds=1),
        )
        db.add(run)
        await db.flush()
        submission.current_run_id = run.id
        submission.effective_run_id = run.id if verdict != "SE" else None


async def test_profile_stats_dedup_and_superseded_effective(admin, users, problems):
    problem = problems[0]
    alice = users["alice"]
    first_ac = await seed_submission(
        username="alice", problem=problem, verdict="AC", submitted_at=BASE_TIME
    )
    second_ac = await seed_submission(
        username="alice",
        problem=problem,
        verdict="AC",
        submitted_at=BASE_TIME + timedelta(minutes=1),
    )
    await seed_submission(
        username="alice",
        problem=problem,
        verdict="WA",
        submitted_at=BASE_TIME + timedelta(minutes=2),
    )
    profile = (await alice.get("/api/v1/users/alice")).json()
    assert profile["stats"] == {
        "practice_solved": 1,
        "practice_submissions": 3,
        "practice_accepted": 2,
        "last_ac_at": "2026-11-06T08:01:00.000Z",
    }

    # 一条 AC 被重判为 WA（新代 effective=WA）→ 仍有一条有效 AC
    await supersede_submission(first_ac, "WA")
    profile = (await alice.get("/api/v1/users/alice")).json()
    assert profile["stats"]["practice_solved"] == 1
    assert profile["stats"]["practice_accepted"] == 1
    assert profile["stats"]["last_ac_at"] == "2026-11-06T08:01:00.000Z"

    # 全部 AC 失效 → 通过题数回退
    await supersede_submission(second_ac, "WA")
    profile = (await alice.get("/api/v1/users/alice")).json()
    assert profile["stats"]["practice_solved"] == 0
    assert profile["stats"]["practice_accepted"] == 0
    assert profile["stats"]["last_ac_at"] is None


async def test_own_stats_include_private_and_contest(admin, users, problems):
    private_id, private_version, _ = await publish_flow(
        admin, slug="stats-private", visibility="private"
    )
    alice = users["alice"]
    await seed_submission(
        username="alice", problem=problems[0], verdict="AC", submitted_at=BASE_TIME
    )
    await seed_submission(
        username="alice",
        problem=(private_id, private_version, ""),
        verdict="AC",
        submitted_at=BASE_TIME,
    )
    await seed_submission(
        username="alice",
        problem=problems[1],
        verdict="WA",
        submitted_at=BASE_TIME,
        context="contest",
    )
    own = (await alice.get("/api/v1/users/me")).json()["own_stats"]
    assert own["practice_submissions"] == 3
    assert own["practice_accepted"] == 2
    assert own["practice_solved"] == 2
    public = (await alice.get("/api/v1/users/alice")).json()["stats"]
    assert public["practice_submissions"] == 1
    assert public["practice_accepted"] == 1
    assert public["practice_solved"] == 1


async def test_ranking_order_ties_zero_and_include_zero(admin, users, problems):
    await seed_practice_set(problems, users)
    data = await ranking(users["alice"])
    assert data["rule_version"] == "practice-v1"
    assert [e["user"]["username"] for e in data["items"]] == [
        "alice",
        "bob",
        "carol",
        "dave",
        "erin",
    ]
    assert [e["rank"] for e in data["items"]] == [1, 1, 3, 4, 4]
    assert [e["solved"] for e in data["items"]] == [3, 3, 2, 0, 0]
    assert data["total"] == 5
    assert data["items"][0]["last_ac_at"] == "2026-11-06T08:20:00.000Z"

    hidden = await ranking(users["alice"], include_zero="false")
    assert hidden["total"] == 3
    assert [e["user"]["username"] for e in hidden["items"]] == ["alice", "bob", "carol"]

    empty = await ranking(users["alice"], include_zero="false", page=2, page_size=2)
    assert [e["user"]["username"] for e in empty["items"]] == ["carol"]
    assert empty["total"] == 3


async def test_ranking_excludes_admin_disabled_and_archived(admin, users, problems):
    await seed_practice_set(problems, users)
    before = await ranking(users["alice"])
    assert "alice" in [e["user"]["username"] for e in before["items"]]

    carol_id = await user_id("carol")
    disabled = await write(admin, "POST", f"/api/v1/admin/users/{carol_id}/disable")
    assert disabled.status_code == 200
    after_disable = await ranking(users["alice"])
    assert "carol" not in [e["user"]["username"] for e in after_disable["items"]]
    assert (await users["carol"].get("/api/v1/users/carol")).status_code == 404

    problem_id = problems[0][0]
    archived = await write(admin, "DELETE", f"/api/v1/admin/problems/{problem_id}")
    assert archived.status_code == 204
    after_archive = await ranking(users["alice"])
    by_name = {e["user"]["username"]: e for e in after_archive["items"]}
    assert by_name["alice"]["solved"] == 2
    assert by_name["bob"]["solved"] == 2
    assert "carol" not in by_name
    profile = (await users["alice"].get("/api/v1/users/alice")).json()
    assert profile["stats"]["practice_solved"] == 2


async def test_ranking_cache_hit_rebuild_and_clear(admin, users, problems):
    await seed_practice_set(problems, users)
    first = await ranking(users["alice"])
    assert first["cache_hit"] is False
    second = await ranking(users["alice"])
    assert second["cache_hit"] is True
    assert first["items"] == second["items"]

    await get_redis().flushdb()
    third = await ranking(users["alice"])
    assert third["cache_hit"] is False
    assert third["items"] == first["items"]

    # 新增强 AC 后重建缓存，统计更新
    await seed_submission(
        username="dave",
        problem=problems[0],
        verdict="AC",
        submitted_at=BASE_TIME + timedelta(minutes=30),
    )
    async with session_scope() as db:
        count = await rankings.rebuild_practice_cache(db)
    assert count == 5
    rebuilt = await ranking(users["alice"])
    assert rebuilt["cache_hit"] is True
    by_name = {e["user"]["username"]: e for e in rebuilt["items"]}
    assert by_name["dave"]["solved"] == 1


async def test_solved_problems_dedup_and_order(admin, users, problems):
    p1, p2, _ = problems
    await seed_submission(username="alice", problem=p1, verdict="AC", submitted_at=BASE_TIME)
    await seed_submission(
        username="alice",
        problem=p1,
        verdict="AC",
        submitted_at=BASE_TIME + timedelta(minutes=5),
    )
    await seed_submission(
        username="alice", problem=p2, verdict="AC", submitted_at=BASE_TIME + timedelta(minutes=10)
    )
    response = await users["alice"].get("/api/v1/users/alice/solved")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 2
    assert [item["slug"] for item in data["items"]] == ["stats-b", "stats-a"]
    assert data["items"][1]["first_ac_at"] == "2026-11-06T08:00:00.000Z"

    carol_id = await user_id("carol")
    assert (
        await write(admin, "POST", f"/api/v1/admin/users/{carol_id}/disable")
    ).status_code == 200
    assert (await users["alice"].get("/api/v1/users/carol/solved")).status_code == 404


async def test_admin_public_profile_and_solved_are_hidden(admin, users, problems, client):
    await seed_submission(
        username="root", problem=problems[0], verdict="AC", submitted_at=BASE_TIME
    )
    # 匿名、本人（管理员）、其他用户调用公共入口 → 目标资格统一 404
    for caller in (client, users["alice"], admin):
        assert (await caller.get("/api/v1/users/root")).status_code == 404
        assert (await caller.get("/api/v1/users/root/solved")).status_code == 404
    # 不存在的账号同样 404，且两个公开入口同形
    assert (await client.get("/api/v1/users/no-such-user")).status_code == 404
    assert (await client.get("/api/v1/users/no-such-user/solved")).status_code == 404
    me = (await admin.get("/api/v1/users/me")).json()
    assert me["user"]["role"] == "admin"
    assert me["own_stats"]["practice_accepted"] == 1
    assert me["own_stats"]["practice_solved"] == 1

    ordinary = (await users["alice"].get("/api/v1/users/me")).json()
    assert ordinary["user"]["role"] == "user"
    assert ordinary["own_stats"]["practice_submissions"] == 0


async def test_old_snapshot_cannot_backfill_after_invalidation(admin, users, problems):
    """R4：计算旧快照 → 归档并失效 → 旧计算写回，后续请求仍以新代事实为准。"""
    await seed_submission(
        username="alice", problem=problems[0], verdict="AC", submitted_at=BASE_TIME
    )
    generation = await rankings.current_generation()
    assert generation is not None
    async with session_factory() as db:
        stale_rows = await rankings.compute_entries(db)
    assert stale_rows[0]["solved"] == 1

    archived = await write(admin, "DELETE", f"/api/v1/admin/problems/{problems[0][0]}")
    assert archived.status_code == 204
    # 模拟失效前开始的旧计算在失效完成后回填旧代键
    await rankings._write_cache(generation, stale_rows, datetime.now(UTC))

    after = await ranking(users["alice"])
    by_name = {e["user"]["username"]: e for e in after["items"]}
    assert by_name["alice"]["solved"] == 0
    assert after["cache_hit"] is False

    warmed = await ranking(users["alice"])
    assert warmed["cache_hit"] is True
    assert {e["user"]["username"]: e["solved"] for e in warmed["items"]}["alice"] == 0


async def test_legacy_cache_format_rebuilt_and_cleared(admin, users, problems):
    await seed_submission(
        username="alice", problem=problems[0], verdict="AC", submitted_at=BASE_TIME
    )
    await get_redis().flushdb()
    legacy = {
        "generated_at": "2026-11-06T00:00:00.000Z",
        "entries": [
            {
                "id": "999",
                "username": "ghost",
                "nickname": "ghost",
                "solved": 99,
                "last_ac_at": None,
                "practice_submissions": 99,
                "practice_accepted": 99,
                "rank": 1,
            }
        ],
    }
    await get_redis().set(rankings.LEGACY_CACHE_KEY, json.dumps(legacy))
    data = await ranking(users["alice"])
    assert data["cache_hit"] is False
    assert data["items"][0]["user"]["username"] == "alice"
    assert "ghost" not in [e["user"]["username"] for e in data["items"]]
    assert await get_redis().exists(rankings.LEGACY_CACHE_KEY) == 0


async def test_flushed_redis_rejects_old_generation_backfill(admin, users, problems):
    """R4：Redis 清空后使用新的随机代次，清空前的旧计算不能污染重建结果。"""
    await seed_submission(
        username="alice", problem=problems[0], verdict="AC", submitted_at=BASE_TIME
    )
    old_generation = await rankings.current_generation()
    assert old_generation is not None
    async with session_factory() as db:
        old_rows = await rankings.compute_entries(db)
    assert old_rows[0]["solved"] == 1

    archived = await write(admin, "DELETE", f"/api/v1/admin/problems/{problems[0][0]}")
    assert archived.status_code == 204
    await get_redis().flushdb()
    new_generation = await rankings.current_generation()
    assert new_generation is not None
    assert new_generation != old_generation
    await rankings._write_cache(old_generation, old_rows, datetime.now(UTC))

    data = await ranking(users["alice"])
    assert data["cache_hit"] is False
    assert {e["user"]["username"]: e["solved"] for e in data["items"]}["alice"] == 0


async def test_concurrent_cache_misses_are_consistent(admin, users, problems):
    await seed_practice_set(problems, users)
    await get_redis().flushdb()

    async def one() -> dict:
        async with session_factory() as db:
            return (
                await rankings.get_practice_rankings(db, page=1, page_size=20, include_zero=True)
            ).model_dump(mode="json")

    results = await asyncio.gather(one(), one(), one(), one(), one())
    for result in results:
        assert result["total"] == 5
        assert [e["rank"] for e in result["items"]] == [1, 1, 3, 4, 4]
        assert [e["user"]["username"] for e in result["items"]][:3] == ["alice", "bob", "carol"]


async def test_generation_is_shared_across_processes(admin, users, problems):
    await seed_submission(
        username="alice", problem=problems[0], verdict="AC", submitted_at=BASE_TIME
    )
    parent = await rankings.current_generation()
    assert parent is not None
    code = (
        "import asyncio\n"
        "from app.services.rankings import current_generation\n"
        "print(asyncio.run(current_generation()))\n"
    )
    child = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert child.returncode == 0, child.stderr
    assert child.stdout.strip() == parent

    assert await rankings.invalidate_practice_cache() is True
    child_after = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert child_after.returncode == 0, child_after.stderr
    assert child_after.stdout.strip() != parent


async def test_redis_unavailable_serves_database_and_invalidate_failure(
    admin, users, problems, monkeypatch
):
    await seed_submission(
        username="alice", problem=problems[0], verdict="AC", submitted_at=BASE_TIME
    )

    class DownRedis:
        async def get(self, *_args, **_kwargs):
            raise ConnectionError("redis down")

        async def set(self, *_args, **_kwargs):
            raise ConnectionError("redis down")

        async def delete(self, *_args, **_kwargs):
            raise ConnectionError("redis down")

        async def exists(self, *_args, **_kwargs):
            raise ConnectionError("redis down")

    monkeypatch.setattr(rankings, "get_redis", lambda: DownRedis())
    assert await rankings.current_generation() is None
    assert await rankings.invalidate_practice_cache() is False
    async with session_factory() as db:
        data = await rankings.get_practice_rankings(db, page=1, page_size=20, include_zero=True)
    assert data.cache_hit is False
    assert data.items[0].user.username == "alice"
    assert data.items[0].solved == 1


async def test_rebuild_during_invalidation_uses_current_generation(admin, users, problems):
    await seed_submission(
        username="alice", problem=problems[0], verdict="AC", submitted_at=BASE_TIME
    )
    generation = await rankings.current_generation()
    assert generation is not None
    async with session_factory() as db:
        old_rows = await rankings.compute_entries(db)

    archived = await write(admin, "DELETE", f"/api/v1/admin/problems/{problems[0][0]}")
    assert archived.status_code == 204
    await rankings._write_cache(generation, old_rows, datetime.now(UTC))

    async with session_factory() as db:
        count = await rankings.rebuild_practice_cache(db)
    assert count == 5
    data = await ranking(users["alice"])
    assert data["cache_hit"] is True
    assert {e["user"]["username"]: e["solved"] for e in data["items"]}["alice"] == 0


async def test_public_submission_list_has_no_internal_fields(admin, users, problems):
    await seed_submission(
        username="alice", problem=problems[0], verdict="AC", submitted_at=BASE_TIME
    )
    listing = await users["alice"].get("/api/v1/submissions")
    assert listing.status_code == 200
    item = listing.json()["items"][0]
    for forbidden in ("source_code", "compile_log", "request_hash", "internal_error_code"):
        assert forbidden not in json.dumps(item)


async def test_publish_and_rejudge_invalidate_ranking_cache(admin, users, problems, monkeypatch):
    from app.judge import runner
    from app.services import submission_service
    from tests.conftest import get_csrf
    from tests.fake_judge import CaseSpec, FakeJudge

    monkeypatch.setattr(submission_service.settings, "submit_min_interval_ms", 0)
    monkeypatch.setattr(submission_service.settings, "submit_rate_per_minute", 10000)
    fake = FakeJudge(case_specs=[CaseSpec(stdout=b"3\n"), CaseSpec(stdout=b"2\n")])
    monkeypatch.setattr(runner, "create_client", lambda: fake)

    problem_id = problems[0][0]
    headers = await get_csrf(users["alice"])
    headers["Idempotency-Key"] = f"stats-{int(time.time() * 1000)}"
    response = await users["alice"].post(
        "/api/v1/submissions",
        headers=headers,
        json={
            "problem_id": problem_id,
            "language_key": "cpp17",
            "source_code": "int main(){int a,b;std::cin>>a>>b;std::cout<<a+b;}",
        },
    )
    assert response.status_code == 202, response.text
    sid = int(response.json()["submission_id"])
    run_id = int(response.json()["current_run_id"])
    assert await runner.execute_run(run_id) == "published"

    first = await ranking(users["alice"])
    assert first["cache_hit"] is False
    by_name = {e["user"]["username"]: e for e in first["items"]}
    assert by_name["alice"]["solved"] == 1

    headers = await get_csrf(admin)
    headers["Idempotency-Key"] = f"rejudge-stats-{int(time.time() * 1000)}"
    rejudge = await admin.post(
        f"/api/v1/admin/submissions/{sid}/rejudge", headers=headers, json={"reason": "stat"}
    )
    assert rejudge.status_code == 202
    new_run = int(rejudge.json()["run_id"])
    fake.case_specs = [CaseSpec(stdout=b"0\n"), CaseSpec(stdout=b"2\n")]
    assert await runner.execute_run(new_run) == "published"

    after = await ranking(users["alice"])
    by_name = {e["user"]["username"]: e for e in after["items"]}
    assert by_name["alice"]["solved"] == 0
    assert by_name["alice"]["practice_accepted"] == 0
    profile = (await users["alice"].get("/api/v1/users/alice")).json()
    assert profile["stats"]["practice_solved"] == 0
