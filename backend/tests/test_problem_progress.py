"""A11：题库本人练习状态筛选与公开通过率口径。"""

from __future__ import annotations

from datetime import timedelta

import httpx
import pytest_asyncio
from sqlalchemy import select

from app.api import problems as problems_api
from app.core.db import session_scope
from app.models import JudgeRun, LanguageProfile, Submission
from tests.conftest import login, register, write
from tests.test_admin_accounts import make_admin
from tests.test_admin_problems import ADMIN_PASSWORD, publish_flow
from tests.test_stats_rankings import BASE_TIME, seed_submission, user_id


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
    for name in ("alice", "bob", "banned"):
        client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        )
        assert (await register(client, name)).status_code == 201
        clients[name] = client
    yield clients
    for client in clients.values():
        await client.aclose()


async def _language_id() -> int:
    async with session_scope() as db:
        return (
            await db.execute(
                select(LanguageProfile.id).where(LanguageProfile.language_key == "cpp17")
            )
        ).scalar_one()


async def seed_pending(username: str, problem: tuple[str, str, str]) -> int:
    problem_id, version_id, _ = problem
    uid = await user_id(username)
    profile_id = await _language_id()
    async with session_scope() as db:
        submission = Submission(
            user_id=uid,
            problem_id=int(problem_id),
            problem_version_id=int(version_id),
            language_profile_id=profile_id,
            source_code="int main(){return 0;}",
            context="practice",
            scope="submit.practice",
            is_official=True,
            idempotency_key=f"pending-{problem_id}-{username}",
            request_hash="0" * 64,
            submitted_at=BASE_TIME,
            current_run_id=None,
            effective_run_id=None,
        )
        db.add(submission)
        await db.flush()
        return submission.id


async def seed_se_rejudge_keeps_old_ac(submission_id: int) -> None:
    async with session_scope() as db:
        submission = await db.get(Submission, submission_id)
        assert submission is not None and submission.effective_run_id is not None
        old = await db.get(JudgeRun, submission.effective_run_id)
        assert old is not None
        run = JudgeRun(
            submission_id=submission.id,
            generation=2,
            problem_version_id=submission.problem_version_id,
            language_profile_id=submission.language_profile_id,
            state="FINISHED",
            verdict="SE",
            attempt_count=3,
            queued_at=BASE_TIME + timedelta(minutes=5),
            started_at=BASE_TIME + timedelta(minutes=5),
            finished_at=BASE_TIME + timedelta(minutes=5),
        )
        db.add(run)
        await db.flush()
        submission.current_run_id = run.id
        # 重判失败保留旧有效 AC
        assert submission.effective_run_id == old.id


async def rejudge_ac_to_wa(submission_id: int) -> None:
    """独立事务发布新一代 WA 并切换有效结果（模拟重判发布）。"""
    async with session_scope() as db:
        submission = await db.get(Submission, submission_id)
        assert submission is not None and submission.effective_run_id is not None
        old = await db.get(JudgeRun, submission.effective_run_id)
        assert old is not None and old.verdict == "AC"
        run = JudgeRun(
            submission_id=submission.id,
            generation=2,
            problem_version_id=submission.problem_version_id,
            language_profile_id=submission.language_profile_id,
            state="FINISHED",
            verdict="WA",
            attempt_count=1,
            queued_at=BASE_TIME + timedelta(minutes=10),
            started_at=BASE_TIME + timedelta(minutes=10),
            finished_at=BASE_TIME + timedelta(minutes=10),
        )
        db.add(run)
        await db.flush()
        submission.current_run_id = run.id
        submission.effective_run_id = run.id


@pytest_asyncio.fixture
async def dataset(admin, users):
    user_ids = {name: await user_id(name) for name in ("alice", "bob", "banned")}
    disabled = await write(admin, "POST", f"/api/v1/admin/users/{user_ids['banned']}/disable")
    assert disabled.status_code == 200

    problems = {
        "solved_easy": await publish_flow(
            admin, slug="a11-solved-easy", difficulty="easy", tags=["入门"]
        ),
        "attempted_hard": await publish_flow(
            admin, slug="a11-attempted-hard", difficulty="hard", tags=["图论"]
        ),
        "solved_medium": await publish_flow(
            admin, slug="a11-solved-medium", difficulty="medium", tags=["入门"]
        ),
        "multi_ac": await publish_flow(
            admin, slug="a11-multi-ac", difficulty="easy", tags=["图论"]
        ),
        "degraded": await publish_flow(
            admin, slug="a11-degraded", difficulty="medium", tags=["图论"]
        ),
        "se_keeps_ac": await publish_flow(
            admin, slug="a11-se-keeps-ac", difficulty="hard", tags=["入门"]
        ),
        "contest_only": await publish_flow(
            admin, slug="a11-contest-only", difficulty="easy", tags=["入门"]
        ),
        "pending_only": await publish_flow(
            admin, slug="a11-pending-only", difficulty="medium", tags=["图论"]
        ),
        "untouched": await publish_flow(
            admin, slug="a11-untouched", difficulty="hard", tags=["入门"]
        ),
        "stats": await publish_flow(admin, slug="a11-stats", difficulty="easy", tags=["入门"]),
    }

    await seed_submission(
        username="alice",
        problem=problems["solved_easy"],
        verdict="AC",
        submitted_at=BASE_TIME,
    )
    await seed_submission(
        username="bob",
        problem=problems["solved_easy"],
        verdict="CE",
        submitted_at=BASE_TIME,
    )
    await seed_submission(
        username="alice",
        problem=problems["attempted_hard"],
        verdict="WA",
        submitted_at=BASE_TIME,
    )
    await seed_submission(
        username="bob",
        problem=problems["attempted_hard"],
        verdict="AC",
        submitted_at=BASE_TIME,
    )
    await seed_submission(
        username="alice",
        problem=problems["solved_medium"],
        verdict="AC",
        submitted_at=BASE_TIME,
    )
    await seed_submission(
        username="alice",
        problem=problems["solved_medium"],
        verdict="AC",
        submitted_at=BASE_TIME + timedelta(seconds=1),
    )
    await seed_submission(
        username="alice",
        problem=problems["multi_ac"],
        verdict="AC",
        submitted_at=BASE_TIME,
    )
    await seed_submission(
        username="alice",
        problem=problems["multi_ac"],
        verdict="AC",
        submitted_at=BASE_TIME + timedelta(seconds=1),
    )
    await seed_submission(
        username="alice",
        problem=problems["multi_ac"],
        verdict="AC",
        submitted_at=BASE_TIME + timedelta(seconds=2),
        superseded_by="WA",
    )
    await seed_submission(
        username="alice",
        problem=problems["degraded"],
        verdict="AC",
        submitted_at=BASE_TIME,
        superseded_by="WA",
    )
    se_ac = await seed_submission(
        username="alice",
        problem=problems["se_keeps_ac"],
        verdict="AC",
        submitted_at=BASE_TIME,
    )
    await seed_se_rejudge_keeps_old_ac(se_ac)
    await seed_submission(
        username="alice",
        problem=problems["contest_only"],
        verdict="AC",
        submitted_at=BASE_TIME,
        context="contest",
    )
    await seed_pending("alice", problems["pending_only"])
    await seed_submission(
        username="alice",
        problem=problems["stats"],
        verdict="AC",
        submitted_at=BASE_TIME,
    )
    await seed_submission(
        username="alice",
        problem=problems["stats"],
        verdict="WA",
        submitted_at=BASE_TIME + timedelta(seconds=1),
    )
    await seed_submission(
        username="alice",
        problem=problems["stats"],
        verdict="CE",
        submitted_at=BASE_TIME + timedelta(seconds=2),
    )
    await seed_submission(
        username="alice",
        problem=problems["stats"],
        verdict="SE",
        submitted_at=BASE_TIME + timedelta(seconds=3),
    )
    await seed_pending("alice", problems["stats"])
    await seed_submission(
        username="bob",
        problem=problems["stats"],
        verdict="AC",
        submitted_at=BASE_TIME + timedelta(seconds=4),
    )
    await seed_submission(
        username="alice",
        problem=problems["stats"],
        verdict="AC",
        submitted_at=BASE_TIME + timedelta(seconds=5),
        superseded_by="WA",
    )
    await seed_submission(
        username="root",
        problem=problems["stats"],
        verdict="AC",
        submitted_at=BASE_TIME + timedelta(seconds=6),
    )
    await seed_submission(
        username="banned",
        problem=problems["stats"],
        verdict="AC",
        submitted_at=BASE_TIME + timedelta(seconds=7),
    )
    await seed_submission(
        username="bob",
        problem=problems["stats"],
        verdict="AC",
        submitted_at=BASE_TIME + timedelta(seconds=8),
        context="contest",
    )
    return problems


def _items(response: httpx.Response) -> dict[str, dict]:
    assert response.status_code == 200, response.text
    return {item["slug"]: item for item in response.json()["items"]}


async def test_problem_status_permissions_and_cache(admin, client):
    await publish_flow(admin, slug="a11-perm", tags=["入门"])

    public = await client.get("/api/v1/problems")
    assert public.status_code == 200
    assert public.headers["cache-control"] == "private, no-store"
    assert _items(public)["a11-perm"]["my_practice_status"] is None

    assert (await client.get("/api/v1/problems", params={"practice_status": "solved"})).json()[
        "code"
    ] == "AUTH_REQUIRED"
    assert (
        await client.get("/api/v1/problems", params={"practice_status": "bad"})
    ).status_code == 422

    client.cookies.set("oj_session", "invalid-session-token")
    expired = await client.get("/api/v1/problems", params={"practice_status": "solved"})
    assert expired.status_code == 401 and expired.json()["code"] == "SESSION_EXPIRED"


async def test_user_status_filters_are_applied_before_pagination(admin, users, dataset, client):
    alice = users["alice"]
    bob = users["bob"]

    alice_solved = await alice.get(
        "/api/v1/problems", params={"practice_status": "solved", "page_size": 100}
    )
    assert set(_items(alice_solved)) == {
        "a11-solved-easy",
        "a11-solved-medium",
        "a11-multi-ac",
        "a11-se-keeps-ac",
        "a11-stats",
    }
    alice_attempted = await alice.get(
        "/api/v1/problems", params={"practice_status": "attempted", "page_size": 100}
    )
    assert set(_items(alice_attempted)) == {
        "a11-attempted-hard",
        "a11-degraded",
        "a11-pending-only",
    }
    alice_untouched = await alice.get(
        "/api/v1/problems", params={"practice_status": "unattempted", "page_size": 100}
    )
    assert set(_items(alice_untouched)) == {"a11-contest-only", "a11-untouched"}

    bob_solved = await bob.get(
        "/api/v1/problems", params={"practice_status": "solved", "page_size": 100}
    )
    assert set(_items(bob_solved)) == {"a11-attempted-hard", "a11-stats"}
    bob_attempted = await bob.get(
        "/api/v1/problems", params={"practice_status": "attempted", "page_size": 100}
    )
    assert set(_items(bob_attempted)) == {"a11-solved-easy"}

    # 状态 + 标签在分页前过滤；total 与逐页数据一致
    tag_id = next(
        tag["id"]
        for tag in (await client.get("/api/v1/tags")).json()["items"]
        if tag["name"] == "入门"
    )
    page1 = await alice.get(
        "/api/v1/problems",
        params={"practice_status": "solved", "tag": tag_id, "page": 1, "page_size": 2},
    )
    assert page1.json()["total"] == 4
    assert [i["slug"] for i in page1.json()["items"]] == ["a11-solved-easy", "a11-solved-medium"]
    page2 = await alice.get(
        "/api/v1/problems",
        params={"practice_status": "solved", "tag": tag_id, "page": 2, "page_size": 2},
    )
    assert [i["slug"] for i in page2.json()["items"]] == ["a11-se-keeps-ac", "a11-stats"]

    combined = await alice.get(
        "/api/v1/problems",
        params={"practice_status": "solved", "difficulty": "easy"},
    )
    assert set(_items(combined)) == {"a11-solved-easy", "a11-multi-ac", "a11-stats"}

    root_view = await admin.get(
        "/api/v1/problems", params={"practice_status": "solved", "page_size": 100}
    )
    assert "a11-stats" in _items(root_view)


async def test_effective_run_rules(dataset, users):
    alice = users["alice"]
    solved = _items(
        await alice.get("/api/v1/problems", params={"practice_status": "solved", "page_size": 100})
    )
    attempted = _items(
        await alice.get(
            "/api/v1/problems", params={"practice_status": "attempted", "page_size": 100}
        )
    )
    unattempted = _items(
        await alice.get(
            "/api/v1/problems", params={"practice_status": "unattempted", "page_size": 100}
        )
    )
    assert solved["a11-multi-ac"]["my_practice_status"] == "solved"
    assert solved["a11-se-keeps-ac"]["my_practice_status"] == "solved"
    assert attempted["a11-degraded"]["my_practice_status"] == "attempted"
    assert attempted["a11-pending-only"]["my_practice_status"] == "attempted"
    assert unattempted["a11-contest-only"]["my_practice_status"] == "unattempted"


async def test_public_acceptance_counts_exclude_ineligible(dataset, client, admin):
    item = _items(await client.get("/api/v1/problems", params={"page_size": 100}))["a11-stats"]
    # alice AC/WA/CE + bob AC + alice 的 AC→WA 重判 = 5 次有效提交；AC 为 alice+bob=2
    assert item["submission_count"] == 5
    assert item["accepted_count"] == 2
    assert item["my_practice_status"] is None

    zero = _items(await client.get("/api/v1/problems", params={"page_size": 100}))["a11-untouched"]
    assert zero["accepted_count"] == 0 and zero["submission_count"] == 0

    root_view = _items(await admin.get("/api/v1/problems", params={"page_size": 100}))["a11-stats"]
    assert root_view["accepted_count"] == 2
    assert root_view["submission_count"] == 5
    assert root_view["my_practice_status"] == "solved"


async def test_list_response_uses_single_snapshot(users, dataset, monkeypatch):
    """A11R：行选取后并发发布重判，整份响应仍读取同一快照；下一请求可见新结果。"""
    alice = users["alice"]
    uid = await user_id("alice")
    problem_id = int(dataset["solved_easy"][0])
    async with session_scope() as db:
        submission_id = (
            await db.execute(
                select(Submission.id)
                .join(JudgeRun, JudgeRun.id == Submission.effective_run_id)
                .where(
                    Submission.user_id == uid,
                    Submission.problem_id == problem_id,
                    Submission.context == "practice",
                    JudgeRun.verdict == "AC",
                )
            )
        ).scalar_one()

    original = problems_api.tags_for_problems
    released = False

    async def racing_tags(db, problem_ids):
        # tags 查询位于“行选取”和“通过率/本人状态聚合”之间：
        # 在此用独立事务把有效 AC 重判为 WA 并提交，制造读取窗口。
        nonlocal released
        if not released:
            released = True
            await rejudge_ac_to_wa(submission_id)
        return await original(db, problem_ids)

    monkeypatch.setattr(problems_api, "tags_for_problems", racing_tags)

    params = {"q": "a11-solved-easy", "practice_status": "solved", "page_size": 100}
    first = await alice.get("/api/v1/problems", params=params)
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["total"] == 1
    assert len(body["items"]) == 1
    item = body["items"][0]
    assert item["my_practice_status"] == "solved"
    assert item["accepted_count"] == 1
    assert item["submission_count"] == 2

    # 提交已完成：下一次请求必须读到新结果
    second = await alice.get("/api/v1/problems", params=params)
    assert second.json()["total"] == 0
    assert second.json()["items"] == []

    after = await alice.get("/api/v1/problems", params={"q": "a11-solved-easy", "page_size": 100})
    row = after.json()["items"][0]
    assert row["my_practice_status"] == "attempted"
    assert row["accepted_count"] == 0
    assert row["submission_count"] == 2
