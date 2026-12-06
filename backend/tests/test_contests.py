"""P5 比赛：管理、报名、题面权限、时间窗、幂等、ACM 计分与榜单（A6）。"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import func, select, text

from app.core.db import session_factory, session_scope
from app.core.redis_client import get_redis
from app.judge import runner
from app.models import (
    Contest,
    ContestProblem,
    ContestRegistration,
    JudgeRun,
    LanguageProfile,
    Problem,
    ProblemVersion,
    Submission,
    User,
)
from app.models import (
    TestSuite as ContestTestSuite,
)
from app.services import contest_service, contest_standings, submission_service
from tests.conftest import get_csrf, login, register, write
from tests.test_admin_accounts import make_admin
from tests.test_admin_problems import ADMIN_PASSWORD, STATEMENT, publish_flow, upload_suite

CPP_SOURCE = "#include <iostream>\nint main(){int a,b;std::cin>>a>>b;std::cout<<a+b<<'\\n';}"
BASE = datetime.now(UTC).replace(microsecond=0)


@pytest_asyncio.fixture
async def admin(app):
    await make_admin()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        response = await login(client, "root", ADMIN_PASSWORD)
        assert response.status_code == 200, response.text
        yield client


@pytest_asyncio.fixture
async def users(app):
    clients: dict[str, httpx.AsyncClient] = {}
    for name in ("alice", "bob", "carol", "dave", "erin"):
        client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        )
        response = await register(client, name)
        assert response.status_code == 201, response.text
        clients[name] = client
    yield clients
    for client in clients.values():
        await client.aclose()


@pytest.fixture(autouse=True)
def relax_limits(monkeypatch):
    monkeypatch.setattr(submission_service.settings, "submit_min_interval_ms", 0)
    monkeypatch.setattr(submission_service.settings, "submit_rate_per_minute", 10000)
    monkeypatch.setattr(submission_service.settings, "submit_pending_limit", 50)
    monkeypatch.setattr(runner.settings, "judge_heartbeat_seconds", 30)


async def problem_ids(contest_id: str) -> dict[str, tuple[int, int, int]]:
    """label -> (contest_problem_id, problem_id, version_id)。"""
    async with session_scope() as db:
        rows = (
            await db.execute(
                select(
                    ContestProblem.label,
                    ContestProblem.id,
                    ContestProblem.problem_id,
                    ContestProblem.problem_version_id,
                ).where(ContestProblem.contest_id == int(contest_id))
            )
        ).all()
    return {label: (cp, pid, vid) for label, cp, pid, vid in rows}


async def make_contest(
    admin: httpx.AsyncClient,
    problems: list[tuple[str, str, str]],
    *,
    start_delta: timedelta = timedelta(minutes=28),
    end_delta: timedelta = timedelta(minutes=88),
    reg_open_delta: timedelta = timedelta(minutes=-2),
    reg_close_delta: timedelta | None = None,
    publish: bool = True,
    languages: list[str] | None = None,
    penalty_seconds: int = 1200,
) -> dict:
    start = BASE + start_delta
    end = BASE + end_delta
    payload = {
        "title": f"P5 比赛 {uuid4().hex[:8]}",
        "description_md": "比赛介绍",
        "start_at": start.isoformat(),
        "end_at": end.isoformat(),
        "registration_open_at": (BASE + reg_open_delta).isoformat(),
        "registration_close_at": (BASE + reg_close_delta).isoformat()
        if reg_close_delta is not None
        else end.isoformat(),
        "penalty_seconds": penalty_seconds,
        "allowed_languages": languages or ["cpp17", "python3"],
        "problems": [
            {"problem_id": pid, "version_id": vid, "label": label}
            for label, (pid, vid, _) in zip(
                ["A", "B", "C"][: len(problems)], problems, strict=False
            )
        ],
    }
    r = await write(admin, "POST", "/api/v1/admin/contests", json=payload)
    assert r.status_code == 201, r.text()
    contest_id = r.json()["id"]
    if publish:
        r = await write(admin, "POST", f"/api/v1/admin/contests/{contest_id}/publish")
        assert r.status_code == 200, r.text()
    async with session_scope() as db:
        detail = await db.get(Contest, int(contest_id))
        assert detail is not None
        return {
            "id": contest_id,
            "start_at": start,
            "end_at": end,
            "penalty_seconds": penalty_seconds,
        }


async def set_times(contest_id: str, start: datetime, end: datetime) -> None:
    async with session_scope() as db:
        contest = await db.get(Contest, int(contest_id))
        assert contest is not None
        contest.start_at = start
        contest.end_at = end


async def register_all(contest_id: str, names: list[str]) -> None:
    async with session_scope() as db:
        for name in names:
            user = (await db.execute(select(User).where(User.username == name))).scalar_one()
            db.add(
                ContestRegistration(contest_id=int(contest_id), user_id=user.id, status="active")
            )


async def contest_submit(
    client: httpx.AsyncClient,
    contest_id: str,
    label: str,
    *,
    key: str | None = None,
    language: str = "cpp17",
    source: str = CPP_SOURCE,
) -> httpx.Response:
    headers = await get_csrf(client)
    headers["Idempotency-Key"] = key or uuid4().hex
    return await client.post(
        f"/api/v1/contests/{contest_id}/submissions",
        headers=headers,
        json={"problem_label": label, "language_key": language, "source_code": source},
    )


async def seed_contest_submission(
    *,
    contest: dict,
    label: str,
    username: str,
    verdict: str | None,
    minute: float,
    state: str = "FINISHED",
    official: bool = True,
    effective: bool = True,
    acknowledged: bool = False,
) -> tuple[int, int]:
    async with session_scope() as db:
        user = (await db.execute(select(User).where(User.username == username))).scalar_one()
        language = (
            await db.execute(select(LanguageProfile).where(LanguageProfile.language_key == "cpp17"))
        ).scalar_one()
        cp, problem_id, version_id = (await problem_ids(contest["id"]))[label]
        submitted = contest["start_at"] + timedelta(minutes=minute)
        submission = Submission(
            user_id=user.id,
            problem_id=problem_id,
            problem_version_id=version_id,
            language_profile_id=language.id,
            source_code=CPP_SOURCE,
            context="contest",
            scope="submit.contest",
            contest_id=int(contest["id"]),
            contest_problem_id=cp,
            is_official=official,
            idempotency_key=f"seed-{uuid4().hex}",
            request_hash="0" * 64,
            submitted_at=submitted,
        )
        db.add(submission)
        await db.flush()
        run = JudgeRun(
            submission_id=submission.id,
            generation=1,
            problem_version_id=version_id,
            language_profile_id=language.id,
            state=state,
            verdict=verdict,
            attempt_count=1 if state == "FINISHED" else 0,
            queued_at=submitted,
            finished_at=submitted if state == "FINISHED" else None,
            se_acknowledged_at=submitted if acknowledged else None,
        )
        db.add(run)
        await db.flush()
        submission.current_run_id = run.id
        if effective and verdict != "SE":
            submission.effective_run_id = run.id
        return submission.id, run.id


async def standings(client: httpx.AsyncClient, contest_id: str) -> dict:
    r = await client.get(f"/api/v1/contests/{contest_id}/standings")
    assert r.status_code == 200, r.text
    return r.json()


# ---------- 管理、发布与锁定 ----------


async def test_admin_contest_create_publish_and_lock(admin, users):
    p1 = await publish_flow(admin, slug="p5-a")
    p2 = await publish_flow(admin, slug="p5-b")
    contest = await make_contest(admin, [p1, p2])
    detail = (await admin.get(f"/api/v1/admin/contests/{contest['id']}")).json()
    assert detail["status"] == "published"
    assert detail["problem_count"] == 2
    assert [p["label"] for p in detail["problems"]] == ["A", "B"]

    # 开始前可编辑
    r = await write(
        admin, "PATCH", f"/api/v1/admin/contests/{contest['id']}", json={"title": "改名前"}
    )
    assert r.status_code == 200 and r.json()["title"] == "改名前"

    # 开始后配置锁定
    await set_times(contest["id"], BASE - timedelta(minutes=5), BASE + timedelta(minutes=30))
    r = await write(
        admin, "PATCH", f"/api/v1/admin/contests/{contest['id']}", json={"title": "开始后改名"}
    )
    assert r.status_code == 409
    assert r.json()["code"] == "CONTEST_STARTED"

    # 取消后报名与提交均拒绝
    r = await write(admin, "POST", f"/api/v1/admin/contests/{contest['id']}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    r = await admin.get(f"/api/v1/contests/{contest['id']}")
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    r = await write(users["alice"], "POST", f"/api/v1/contests/{contest['id']}/registration")
    assert r.status_code == 409 and r.json()["code"] == "CONTEST_CANCELLED"
    r = await contest_submit(users["alice"], contest["id"], "A")
    assert r.status_code == 409 and r.json()["code"] == "CONTEST_CANCELLED"


async def test_admin_contest_publish_validation(admin):
    p1 = await publish_flow(admin, slug="p5-invalid")
    payload = {
        "title": "坏时间",
        "start_at": (BASE + timedelta(minutes=10)).isoformat(),
        "end_at": (BASE + timedelta(minutes=5)).isoformat(),
        "registration_open_at": (BASE - timedelta(minutes=1)).isoformat(),
        "problems": [{"problem_id": p1[0], "version_id": p1[1], "label": "A"}],
    }
    r = await write(admin, "POST", "/api/v1/admin/contests", json=payload)
    assert r.status_code == 422


# ---------- 报名与访问矩阵 ----------


async def test_registration_window_duplicate_cancel_and_reregister(admin, users):
    p1 = await publish_flow(admin, slug="p5-reg")
    contest = await make_contest(admin, [p1], start_delta=timedelta(minutes=10))
    alice = users["alice"]
    r = await write(alice, "POST", f"/api/v1/contests/{contest['id']}/registration")
    assert r.status_code == 201 and r.json()["registration"]["registered"] is True
    r = await write(alice, "POST", f"/api/v1/contests/{contest['id']}/registration")
    assert r.status_code == 409
    r = await write(alice, "DELETE", f"/api/v1/contests/{contest['id']}/registration")
    assert r.status_code == 204
    r = await write(alice, "POST", f"/api/v1/contests/{contest['id']}/registration")
    assert r.status_code == 201

    closed = await make_contest(
        admin,
        [p1],
        start_delta=timedelta(minutes=10),
        reg_open_delta=timedelta(minutes=-30),
        reg_close_delta=timedelta(minutes=-20),
    )
    bob = users["bob"]
    r = await write(bob, "POST", f"/api/v1/contests/{closed['id']}/registration")
    assert r.status_code == 409 and r.json()["code"] == "REGISTRATION_CLOSED"

    # 禁用账号不能报名
    async with session_scope() as db:
        disabled = (await db.execute(select(User).where(User.username == "carol"))).scalar_one()
        disabled.status = "disabled"
    r = await write(users["carol"], "POST", f"/api/v1/contests/{closed['id']}/registration")
    assert r.status_code in (401, 403)


async def test_problem_access_matrix_and_private_problem(admin, users, app):
    private = await publish_flow(admin, slug="p5-private", visibility="private")
    contest = await make_contest(admin, [private], start_delta=timedelta(minutes=10))
    anon = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
    # 赛前：匿名 403，登录 403，管理员 200
    r = await users["alice"].get(f"/api/v1/contests/{contest['id']}/problems")
    assert r.status_code == 403 and r.json()["code"] == "CONTEST_NOT_STARTED"
    r = await admin.get(f"/api/v1/contests/{contest['id']}/problems")
    assert r.status_code == 200
    r = await anon.get(f"/api/v1/contests/{contest['id']}/problems")
    assert r.status_code == 403

    # 进行中：匿名 401，未报名 403，报名 200；私有题在通用题库 404
    await set_times(contest["id"], BASE - timedelta(minutes=5), BASE + timedelta(minutes=30))
    await register_all(contest["id"], ["alice"])
    r = await anon.get(f"/api/v1/contests/{contest['id']}/problems")
    assert r.status_code == 401 and r.json()["code"] == "AUTH_REQUIRED"
    r = await users["bob"].get(f"/api/v1/contests/{contest['id']}/problems")
    assert r.status_code == 403 and r.json()["code"] == "CONTEST_NOT_REGISTERED"
    r = await users["alice"].get(f"/api/v1/contests/{contest['id']}/problems/A")
    assert r.status_code == 200
    body = r.json()
    assert body["contest_id"] == contest["id"] and body["label"] == "A"
    assert body["statement_md"]
    r = await users["alice"].get("/api/v1/problems/p5-private")
    assert r.status_code == 404

    # 结束后：匿名 401，登录未报名可回顾
    await set_times(contest["id"], BASE - timedelta(minutes=60), BASE - timedelta(minutes=32))
    r = await anon.get(f"/api/v1/contests/{contest['id']}/problems/A")
    assert r.status_code == 401
    r = await users["bob"].get(f"/api/v1/contests/{contest['id']}/problems/A")
    assert r.status_code == 200
    await anon.aclose()


# ---------- 时间窗、锁等待与幂等 ----------


async def test_submission_window_exact_start_end_and_lock_wait(admin, users, monkeypatch):
    p1 = await publish_flow(admin, slug="p5-window")
    contest = await make_contest(admin, [p1], start_delta=timedelta(minutes=10))
    await register_all(contest["id"], ["alice"])

    start_at = contest["start_at"]
    end_at = contest["end_at"]
    real_now = contest_service._now

    async def fake_start(_db):
        return start_at

    monkeypatch.setattr(contest_service, "_now", fake_start)
    r = await contest_submit(users["alice"], contest["id"], "A", key="boundary-start")
    assert r.status_code == 202, r.text

    async def fake_end(_db):
        return end_at

    monkeypatch.setattr(contest_service, "_now", fake_end)
    r = await contest_submit(users["alice"], contest["id"], "A", key="boundary-end")
    assert r.status_code == 409 and r.json()["code"] == "CONTEST_ENDED"

    # 锁等待跨过截止时间：取锁后重新读取数据库时间
    monkeypatch.setattr(contest_service, "_now", real_now)
    now = datetime.now(UTC)
    await set_times(contest["id"], now - timedelta(minutes=5), now + timedelta(seconds=2))
    await register_all(contest["id"], ["bob"])
    hold = asyncio.Event()
    release = asyncio.Event()

    async def locker():
        async with session_factory() as db:
            contest_row = (
                await db.execute(select(Contest).where(Contest.id == int(contest["id"])))
            ).scalar_one()
            await db.execute(
                select(Contest).where(Contest.id == int(contest["id"])).with_for_update()
            )
            hold.set()
            await release.wait()
            # 以数据库时间把截止时间推到过去，请求取锁后必须读取新的数据库时间
            db_now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
            contest_row.end_at = db_now - timedelta(seconds=1)
            await db.commit()

    task = asyncio.create_task(locker())
    await hold.wait()
    request_task = asyncio.create_task(
        contest_submit(users["bob"], contest["id"], "A", key="lock-wait")
    )
    await asyncio.sleep(0.3)
    release.set()
    await task
    response = await asyncio.wait_for(request_task, timeout=10)
    assert response.status_code == 409 and response.json()["code"] == "CONTEST_ENDED"


async def test_accept_contest_submission_and_idempotent_replay_after_end(admin, users):
    p1 = await publish_flow(admin, slug="p5-idem")
    contest = await make_contest(
        admin, [p1], start_delta=timedelta(minutes=-5), end_delta=timedelta(minutes=25)
    )
    await register_all(contest["id"], ["alice"])
    r = await contest_submit(users["alice"], contest["id"], "A", key="same-key")
    assert r.status_code == 202, r.text
    accepted = r.json()
    assert accepted["context"] == "contest"
    assert accepted["location"].startswith(f"/contests/{contest['id']}/submissions/")

    # 截止后重放同键：202 原结果，不检查窗口
    await set_times(contest["id"], BASE - timedelta(hours=1), BASE - timedelta(minutes=30))
    r = await contest_submit(users["alice"], contest["id"], "A", key="same-key")
    assert r.status_code == 202
    assert r.json()["submission_id"] == accepted["submission_id"]
    assert r.json()["submitted_at"] == accepted["submitted_at"]

    # 同键不同内容 -> 409
    headers = await get_csrf(users["alice"])
    headers["Idempotency-Key"] = "same-key"
    r = await users["alice"].post(
        f"/api/v1/contests/{contest['id']}/submissions",
        headers=headers,
        json={"problem_label": "A", "language_key": "python3", "source_code": "print(1)"},
    )
    assert r.status_code == 409 and r.json()["code"] == "IDEMPOTENCY_KEY_CONFLICT"


async def test_contest_submission_uses_site_languages_and_keeps_other_eligibility(admin, users):
    p1 = await publish_flow(admin, slug="p5-elig")
    async with session_scope() as db:
        version = await db.get(ProblemVersion, int(p1[1]))
        assert version is not None
        version.allowed_languages = ["cpp17"]
    contest = await make_contest(
        admin,
        [p1],
        start_delta=timedelta(minutes=-5),
        end_delta=timedelta(minutes=25),
        languages=["obsolete-language"],
    )
    async with session_scope() as db:
        stored_contest = await db.get(Contest, int(contest["id"]))
        assert stored_contest is not None
        stored_contest.allowed_languages = ["cpp17"]
    await register_all(contest["id"], ["alice"])
    r = await contest_submit(users["bob"], contest["id"], "A")
    assert r.status_code == 403 and r.json()["code"] == "CONTEST_NOT_REGISTERED"
    r = await contest_submit(
        users["alice"], contest["id"], "A", language="python3", source="print(3)"
    )
    assert r.status_code == 202, r.text
    r = await contest_submit(users["alice"], contest["id"], "A", language="obsolete")
    assert r.status_code == 422 and r.json()["code"] == "LANGUAGE_NOT_ALLOWED"
    r = await contest_submit(users["alice"], contest["id"], "B")
    assert r.status_code == 404


async def test_same_timestamp_order_by_submission_id(admin, users):
    p1 = await publish_flow(admin, slug="p5-same-time")
    contest = await make_contest(
        admin, [p1], start_delta=timedelta(minutes=-60), end_delta=timedelta(minutes=60)
    )
    await register_all(contest["id"], ["alice"])
    # 同一 submitted_at 下按 submission_id 升序：两条 WA 先于 AC 计罚
    await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="WA", minute=10
    )
    await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="WA", minute=10
    )
    await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="AC", minute=10
    )
    await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="AC", minute=10
    )
    data = await standings(users["alice"], contest["id"])
    alice = next(e for e in data["items"] if e["user"]["username"] == "alice")
    assert alice["solved"] == 1
    assert alice["penalty_seconds"] == 3000


async def test_submission_before_end_counted_after_end(admin, users):
    p1 = await publish_flow(admin, slug="p5-late-finish")
    contest = await make_contest(
        admin, [p1], start_delta=timedelta(minutes=-120), end_delta=timedelta(minutes=60)
    )
    await register_all(contest["id"], ["alice"])
    submission_id, run_id = await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="AC", minute=110
    )
    # 截止前受理（start+110），截止后完成：成绩仍按受理时间计入
    db_now = None
    async with session_scope() as db:
        db_now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
        contest_row = await db.get(Contest, int(contest["id"]))
        assert contest_row is not None
        contest_row.end_at = db_now - timedelta(minutes=5)
        run = await db.get(JudgeRun, run_id)
        assert run is not None
        run.finished_at = db_now + timedelta(minutes=30)
        submission = await db.get(Submission, submission_id)
        assert submission is not None
        assert submission.submitted_at < contest_row.end_at
    data = await standings(users["alice"], contest["id"])
    alice = next(e for e in data["items"] if e["user"]["username"] == "alice")
    assert alice["solved"] == 1


async def test_penalty_verdicts_before_first_ac(admin, users):
    p1 = await publish_flow(admin, slug="p5-penalty")
    contest = await make_contest(
        admin, [p1], start_delta=timedelta(minutes=-60), end_delta=timedelta(minutes=60)
    )
    await register_all(contest["id"], ["alice"])
    for index, verdict in enumerate(("WA", "TLE", "MLE", "OLE", "RE"), start=1):
        await seed_contest_submission(
            contest=contest, label="A", username="alice", verdict=verdict, minute=index
        )
    await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="AC", minute=10
    )
    data = await standings(users["alice"], contest["id"])
    alice = next(e for e in data["items"] if e["user"]["username"] == "alice")
    assert alice["solved"] == 1
    assert alice["penalty_seconds"] == 600 + 5 * 1200


async def test_multiple_ac_and_three_wa_rules(admin, users):
    problems = [await publish_flow(admin, slug=f"p5-multi-{i}") for i in range(2)]
    contest = await make_contest(
        admin,
        problems,
        start_delta=timedelta(minutes=-60),
        end_delta=timedelta(minutes=60),
    )
    await register_all(contest["id"], ["alice"])
    # A 两次 AC：使用最早 AC，之后 AC 不改变成绩
    await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="AC", minute=10
    )
    await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="AC", minute=15
    )
    # B 连续 3 次 WA：未通过、罚时 0、错误 3
    for minute in (5, 10, 15):
        await seed_contest_submission(
            contest=contest, label="B", username="alice", verdict="WA", minute=minute
        )
    data = await standings(users["alice"], contest["id"])
    alice = next(e for e in data["items"] if e["user"]["username"] == "alice")
    assert alice["solved"] == 1
    assert alice["penalty_seconds"] == 600
    assert alice["wrong_count"] == 3
    problem_a = next(p for p in alice["problems"] if p["label"] == "A")
    problem_b = next(p for p in alice["problems"] if p["label"] == "B")
    assert problem_a["status"] == "solved" and problem_a["attempts"] == 0
    assert problem_b["status"] == "failed" and problem_b["attempts"] == 3
    assert problem_b["penalty_seconds"] == 0


async def test_admin_test_submission_is_not_official(admin, users):
    p1 = await publish_flow(admin, slug="p5-admin-sub")
    contest = await make_contest(
        admin, [p1], start_delta=timedelta(minutes=-5), end_delta=timedelta(minutes=25)
    )
    r = await contest_submit(admin, contest["id"], "A", key="admin-test")
    assert r.status_code == 202, r.text
    async with session_scope() as db:
        submission = await db.get(Submission, int(r.json()["submission_id"]))
        assert submission is not None and submission.is_official is False


# ---------- ACM 计分、待判、SE 与重判 ----------


async def seed_scoring(admin, users) -> dict:
    problems = [await publish_flow(admin, slug=f"p5-score-{i}") for i in range(3)]
    contest = await make_contest(
        admin,
        problems,
        start_delta=timedelta(minutes=-60),
        end_delta=timedelta(minutes=60),
    )
    await register_all(contest["id"], ["alice", "bob", "dave", "erin"])
    # alice：A WA+5 AC+10；B CE+20 AC+30；C AC+50 WA+55
    await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="WA", minute=5
    )
    await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="AC", minute=10
    )
    await seed_contest_submission(
        contest=contest, label="B", username="alice", verdict="CE", minute=20
    )
    await seed_contest_submission(
        contest=contest, label="B", username="alice", verdict="AC", minute=30
    )
    await seed_contest_submission(
        contest=contest, label="C", username="alice", verdict="AC", minute=50
    )
    await seed_contest_submission(
        contest=contest, label="C", username="alice", verdict="WA", minute=55
    )
    # bob 与 dave 完全同分
    for name in ("bob", "dave"):
        await seed_contest_submission(
            contest=contest, label="A", username=name, verdict="AC", minute=15
        )
        await seed_contest_submission(
            contest=contest, label="B", username=name, verdict="AC", minute=40
        )
    # carol 未报名：A SE+8，WA+12；B 待判
    await register_all(contest["id"], ["carol"])
    await seed_contest_submission(
        contest=contest, label="A", username="carol", verdict="SE", minute=8, effective=False
    )
    await seed_contest_submission(
        contest=contest, label="A", username="carol", verdict="WA", minute=12
    )
    await seed_contest_submission(
        contest=contest,
        label="B",
        username="carol",
        verdict=None,
        minute=20,
        state="QUEUED",
        effective=False,
    )
    # 管理员测试提交
    await seed_contest_submission(
        contest=contest,
        label="A",
        username="root",
        verdict="AC",
        minute=3,
        official=False,
    )
    return contest


async def test_acm_standings_scoring_pending_and_se(admin, users):
    contest = await seed_scoring(admin, users)
    data = await standings(users["alice"], contest["id"])
    items = {e["user"]["username"]: e for e in data["items"]}
    assert items["alice"]["solved"] == 3
    assert items["alice"]["penalty_seconds"] == 6600
    assert items["alice"]["last_ac_at"] is not None
    assert items["bob"]["solved"] == 2 and items["bob"]["penalty_seconds"] == 3300
    assert items["dave"]["penalty_seconds"] == 3300
    assert items["carol"]["solved"] == 0
    assert items["carol"]["pending_count"] == 1
    assert items["carol"]["se_count"] == 1
    assert items["erin"]["solved"] == 0 and items["erin"]["status"] == "active"
    assert "root" not in items
    ranks = [(e["user"]["username"], e["rank"]) for e in data["items"]]
    assert ranks[0] == ("alice", 1)
    bob_rank = items["bob"]["rank"]
    assert items["dave"]["rank"] == bob_rank
    assert data["provisional"] is True
    assert data["pending_count"] == 1
    assert data["unresolved_system_errors"] == 1
    assert data["rule_version"] == "acm-v1"

    # SE 确认后 unresolved 归零；pending 仍使 provisional=true
    run_id = None
    async with session_scope() as db:
        run_id = (
            await db.execute(
                text(
                    "SELECT jr.id FROM judge_runs jr JOIN submissions s ON s.id = jr.submission_id "
                    "WHERE s.contest_id = :cid AND jr.verdict = 'SE'"
                ),
                {"cid": int(contest["id"])},
            )
        ).scalar_one()
    r = await write(
        admin,
        "POST",
        f"/api/v1/admin/judge-runs/{run_id}/acknowledge-system-error",
        json={"reason": "沙箱故障已处理"},
    )
    assert r.status_code == 200, r.text
    async with session_scope() as db:
        run = await db.get(JudgeRun, int(run_id))
        assert run is not None
        assert run.verdict == "SE"  # 原始 verdict 保留
        assert run.se_acknowledged_at is not None
        assert run.se_acknowledged_by is not None
        assert run.se_acknowledgement_reason == "沙箱故障已处理"
    data = await standings(users["alice"], contest["id"])
    assert data["unresolved_system_errors"] == 0
    assert data["provisional"] is True

    # 待判完成（WA）后榜单结算：provisional=false，pending=0
    async with session_scope() as db:
        pending_run = (
            await db.execute(
                text(
                    "SELECT jr.id FROM judge_runs jr JOIN submissions s ON s.id = jr.submission_id "
                    "WHERE s.contest_id = :cid AND jr.state = 'QUEUED'"
                ),
                {"cid": int(contest["id"])},
            )
        ).scalar_one()
        run = await db.get(JudgeRun, int(pending_run))
        assert run is not None
        run.state = "FINISHED"
        run.verdict = "WA"
        run.finished_at = contest["start_at"] + timedelta(minutes=20)
        submission = await db.get(Submission, run.submission_id)
        assert submission is not None
        submission.effective_run_id = run.id
    await contest_standings.invalidate_contest_standings(int(contest["id"]))
    data = await standings(users["alice"], contest["id"])
    assert data["provisional"] is False
    assert data["pending_count"] == 0
    carol = next(e for e in data["items"] if e["user"]["username"] == "carol")
    assert carol["wrong_count"] == 2


async def test_rejudge_changes_standings_and_cache_rebuild(admin, users):
    contest = await seed_scoring(admin, users)
    data = await standings(users["alice"], contest["id"])
    alice = next(e for e in data["items"] if e["user"]["username"] == "alice")
    assert alice["penalty_seconds"] == 6600

    # alice 的 A WA 重判为 AC（最早 AC 前移）
    async with session_scope() as db:
        submission_id = (
            await db.execute(
                text(
                    "SELECT s.id FROM submissions s JOIN judge_runs jr ON jr.id = s.current_run_id "
                    "WHERE s.contest_id = :cid AND s.user_id = "
                    "(SELECT id FROM users WHERE username='alice') "
                    "AND jr.verdict = 'WA' ORDER BY s.submitted_at LIMIT 1"
                ),
                {"cid": int(contest["id"])},
            )
        ).scalar_one()
    headers = await get_csrf(admin)
    headers["Idempotency-Key"] = uuid4().hex
    r = await admin.post(f"/api/v1/admin/submissions/{submission_id}/rejudge", headers=headers)
    assert r.status_code == 202, r.text
    new_run = r.json()["run_id"]

    # 完成新 run 为 AC @ +5，并切换 effective/current
    async with session_scope() as db:
        run = await db.get(JudgeRun, int(new_run))
        assert run is not None
        run.state = "FINISHED"
        run.verdict = "AC"
        run.finished_at = contest["start_at"] + timedelta(minutes=5)
        submission = await db.get(Submission, submission_id)
        assert submission is not None
        submission.effective_run_id = run.id
    await contest_standings.invalidate_contest_standings(int(contest["id"]))
    data = await standings(users["alice"], contest["id"])
    alice = next(e for e in data["items"] if e["user"]["username"] == "alice")
    assert alice["penalty_seconds"] == 5100

    # bob 的第一条 AC 重判为 WA：解题数与罚时下降
    async with session_scope() as db:
        bob_sub = (
            await db.execute(
                text(
                    "SELECT s.id FROM submissions s "
                    "JOIN judge_runs jr ON jr.id = s.effective_run_id "
                    "WHERE s.contest_id = :cid AND s.user_id = "
                    "(SELECT id FROM users WHERE username='bob') AND jr.verdict = 'AC' "
                    "AND s.contest_problem_id = (SELECT id FROM contest_problems "
                    "WHERE contest_id = :cid AND label = 'A')"
                ),
                {"cid": int(contest["id"])},
            )
        ).scalar_one()
    async with session_scope() as db:
        submission = await db.get(Submission, bob_sub)
        assert submission is not None
        run = JudgeRun(
            submission_id=submission.id,
            generation=2,
            problem_version_id=submission.problem_version_id,
            language_profile_id=submission.language_profile_id,
            state="FINISHED",
            verdict="WA",
            attempt_count=1,
            queued_at=submission.submitted_at,
            finished_at=submission.submitted_at,
        )
        db.add(run)
        await db.flush()
        submission.current_run_id = run.id
        submission.effective_run_id = run.id
    await contest_standings.invalidate_contest_standings(int(contest["id"]))
    data = await standings(users["alice"], contest["id"])
    bob = next(e for e in data["items"] if e["user"]["username"] == "bob")
    assert bob["solved"] == 1
    assert bob["penalty_seconds"] == 2400

    # 缓存重建、flush 后与 API 查询一致
    async with session_scope() as db:
        contest_row = await db.get(Contest, int(contest["id"]))
        assert contest_row is not None
        count = await contest_standings.rebuild_contest_standings(db, int(contest["id"]))
        assert count >= 4
        rebuilt = await contest_standings.get_standings(db, contest_row, page=1, page_size=20)
    assert [e.user.username for e in rebuilt.items] == [
        e["user"]["username"] for e in data["items"]
    ]
    await get_redis().flushdb()
    async with session_scope() as db:
        contest_row = await db.get(Contest, int(contest["id"]))
        assert contest_row is not None
        after_flush = await contest_standings.get_standings(db, contest_row, page=1, page_size=20)
    assert [e.user.username for e in after_flush.items] == [e.user.username for e in rebuilt.items]


# ---------- 读取权限 ----------


async def test_contest_submission_read_permissions_and_generic_404(admin, users):
    contest = await seed_scoring(admin, users)
    async with session_scope() as db:
        submission_id = (
            await db.execute(
                text(
                    "SELECT id FROM submissions WHERE contest_id = :cid AND user_id = "
                    "(SELECT id FROM users WHERE username='alice') ORDER BY submitted_at LIMIT 1"
                ),
                {"cid": int(contest["id"])},
            )
        ).scalar_one()
    # 通用提交列表与详情不暴露比赛提交
    r = await users["alice"].get("/api/v1/submissions")
    assert r.status_code == 200
    assert all(item["contest_id"] is None for item in r.json()["items"])
    r = await users["alice"].get(f"/api/v1/submissions/{submission_id}")
    assert r.status_code == 404
    for suffix in ("source", "runs"):
        cross_context = await users["alice"].get(f"/api/v1/submissions/{submission_id}/{suffix}")
        assert cross_context.status_code == 404
    own_url = f"/api/v1/contests/{contest['id']}/submissions"
    filtered = await users["alice"].get(own_url, params={"problem_label": "A", "page_size": 1})
    assert filtered.json()["total"] == 2
    assert len(filtered.json()["items"]) == 1
    assert filtered.json()["items"][0]["contest_label"] == "A"
    next_page = await users["alice"].get(
        own_url, params={"problem_label": "A", "page_size": 1, "page": 2}
    )
    assert next_page.json()["items"][0]["id"] == str(submission_id)
    empty = await users["alice"].get(own_url, params={"problem_label": "Z"})
    assert empty.json()["total"] == 0

    r = await users["alice"].get(f"/api/v1/contests/{contest['id']}/submissions/{submission_id}")
    assert r.status_code == 200
    assert r.json()["contest_id"] == contest["id"]
    r = await users["bob"].get(f"/api/v1/contests/{contest['id']}/submissions/{submission_id}")
    assert r.status_code == 404
    r = await users["alice"].get(
        f"/api/v1/contests/{contest['id']}/submissions/{submission_id}/source"
    )
    assert r.status_code == 200 and CPP_SOURCE in r.json()["source_code"]
    r = await users["bob"].get(
        f"/api/v1/contests/{contest['id']}/submissions/{submission_id}/source"
    )
    assert r.status_code == 404
    r = await admin.get(f"/api/v1/contests/{contest['id']}/submissions/{submission_id}")
    assert r.status_code == 200

    # 赛前提交列表 403
    upcoming = await make_contest(
        admin, [await publish_flow(admin, slug="p5-up")], start_delta=timedelta(minutes=10)
    )
    r = await users["alice"].get(f"/api/v1/contests/{upcoming['id']}/submissions")
    assert r.status_code == 403 and r.json()["code"] == "CONTEST_NOT_STARTED"


async def test_disabled_user_filtered_from_standings(admin, users):
    contest = await seed_scoring(admin, users)
    alice_id = None
    async with session_scope() as db:
        alice = (await db.execute(select(User).where(User.username == "alice"))).scalar_one()
        alice_id = alice.id
    r = await write(admin, "POST", f"/api/v1/admin/users/{alice_id}/disable")
    assert r.status_code == 200
    data = await standings(users["bob"], contest["id"])
    assert "alice" not in {e["user"]["username"] for e in data["items"]}


async def test_contest_list_and_detail_fields(admin, app):
    p1 = await publish_flow(admin, slug="p5-list")
    contest = await make_contest(admin, [p1], start_delta=timedelta(minutes=10))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as anon:
        r = await anon.get("/api/v1/contests")
    assert r.status_code == 200
    item = next(i for i in r.json()["items"] if i["id"] == contest["id"])
    assert item["problem_count"] == 1
    assert item["phase"] == "upcoming"
    assert item["registration"] is None
    assert item["server_time"].endswith("Z")


# ---------- A12：管理端选题与版本绑定 ----------

BIG_PROBLEM_ID = 9007199254740993
BIG_VERSION_ID = 9007199254740994
BIG_SUITE_ID = 9007199254740995


async def _seed_big_problem() -> None:
    """显式大编号题目/版本/测试集，验证跨 Number.MAX_SAFE_INTEGER 的精确读写。"""
    async with session_scope() as db:
        root = (await db.execute(select(User).where(User.username == "root"))).scalar_one()
        db.add(
            ContestTestSuite(
                id=BIG_SUITE_ID,
                content_hash="b" * 64,
                storage_key="p12-big-suite",
                manifest={"cases": []},
                case_count=1,
                file_count=1,
                total_bytes=1,
                created_by=root.id,
            )
        )
        problem = Problem(
            id=BIG_PROBLEM_ID,
            slug="p12-big",
            title="大编号题目",
            difficulty="easy",
            visibility="private",
            status="published",
            created_by=root.id,
        )
        db.add(problem)
        await db.flush()
        version = ProblemVersion(
            id=BIG_VERSION_ID,
            problem_id=BIG_PROBLEM_ID,
            version_no=1,
            status="published",
            statement_md="## 大编号",
            limits={},
            checker="tokens",
            allowed_languages=["cpp17"],
            samples=[],
            test_suite_id=BIG_SUITE_ID,
            published_at=BASE,
        )
        db.add(version)
        await db.flush()
        problem.published_version_id = version.id


def _contest_payload(problem_id, version_id, label: str = "A") -> dict:
    return {
        "title": f"P12 比赛 {uuid4().hex[:8]}",
        "start_at": (BASE + timedelta(minutes=28)).isoformat(),
        "end_at": (BASE + timedelta(minutes=88)).isoformat(),
        "registration_open_at": (BASE - timedelta(minutes=2)).isoformat(),
        "penalty_seconds": 1200,
        "allowed_languages": ["cpp17", "python3"],
        "problems": [{"problem_id": problem_id, "version_id": version_id, "label": label}],
    }


async def test_publish_rejects_archived_bound_problem_and_keeps_draft(admin):
    p1 = await publish_flow(admin, slug="p12-archive")
    contest = await make_contest(admin, [p1], publish=False)

    r = await write(admin, "DELETE", f"/api/v1/admin/problems/{p1[0]}")
    assert r.status_code == 204

    r = await write(admin, "POST", f"/api/v1/admin/contests/{contest['id']}/publish")
    assert r.status_code == 422, r.text
    assert r.json()["code"] == "VALIDATION_ERROR"
    assert "已归档" in r.text

    detail = (await admin.get(f"/api/v1/admin/contests/{contest['id']}")).json()
    assert detail["status"] == "draft"


async def test_contest_binding_ids_accept_strings_and_legacy_ints(admin):
    await _seed_big_problem()

    r = await write(
        admin,
        "POST",
        "/api/v1/admin/contests",
        json=_contest_payload(str(BIG_PROBLEM_ID), str(BIG_VERSION_ID)),
    )
    assert r.status_code == 201, r.text
    item = r.json()["problems"][0]
    assert item["problem_id"] == str(BIG_PROBLEM_ID)
    assert item["version_id"] == str(BIG_VERSION_ID)
    assert item["version_no"] == 1

    # 旧客户端的 JSON 整数仍可用
    r = await write(
        admin,
        "POST",
        "/api/v1/admin/contests",
        json=_contest_payload(BIG_PROBLEM_ID, BIG_VERSION_ID),
    )
    assert r.status_code == 201, r.text
    assert r.json()["problems"][0]["problem_id"] == str(BIG_PROBLEM_ID)

    for bad in ("0", "-1", "9223372036854775808", "abc", "1e3", "0x10", "01", 0):
        r = await write(
            admin,
            "POST",
            "/api/v1/admin/contests",
            json=_contest_payload(bad, str(BIG_VERSION_ID)),
        )
        assert r.status_code == 422, (bad, r.text)
        assert r.json()["code"] == "VALIDATION_ERROR", bad

    r = await write(
        admin,
        "POST",
        "/api/v1/admin/contests",
        json=_contest_payload(str(BIG_PROBLEM_ID), "not-a-number"),
    )
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"


async def test_contest_binding_order_and_historical_version(admin):
    p1 = await publish_flow(admin, slug="p12-order-a")
    p2 = await publish_flow(admin, slug="p12-order-b")
    contest = await make_contest(admin, [p1, p2], publish=False)
    r = await write(
        admin,
        "PATCH",
        f"/api/v1/admin/contests/{contest['id']}",
        json={
            "problems": [
                {"problem_id": p2[0], "version_id": p2[1], "label": "Z"},
                {"problem_id": p1[0], "version_id": p1[1], "label": "Y"},
            ]
        },
    )
    assert r.status_code == 200, r.text
    assert [(p["label"], p["ordinal"]) for p in r.json()["problems"]] == [("Z", 1), ("Y", 2)]

    r = await write(admin, "POST", f"/api/v1/admin/contests/{contest['id']}/publish")
    assert r.status_code == 200, r.text

    # 题库发布新版本不推进已绑定比赛
    created = await write(
        admin,
        "POST",
        f"/api/v1/admin/problems/{p1[0]}/versions",
        json={"change_note": "v2"},
    )
    assert created.status_code == 201, created.text
    new_version = created.json()["id"]
    suite = await upload_suite(admin, p1[0])
    r = await write(
        admin,
        "PATCH",
        f"/api/v1/admin/versions/{new_version}",
        json={"statement_md": STATEMENT, "test_suite_id": int(suite["test_suite_id"])},
    )
    assert r.status_code == 200, r.text
    r = await write(admin, "POST", f"/api/v1/admin/versions/{new_version}/publish")
    assert r.status_code == 200, r.text

    detail = (await admin.get(f"/api/v1/admin/contests/{contest['id']}")).json()
    assert [p["label"] for p in detail["problems"]] == ["Z", "Y"]
    assert detail["problems"][0]["version_id"] == p2[1]
    assert detail["problems"][1]["version_id"] == p1[1]
