"""P3 提交受理、发件箱、Worker 租约/恢复、重判代际与读取权限（测试替身）。"""

from __future__ import annotations

import asyncio
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError

from app.core.db import session_factory, session_scope
from app.judge import dispatcher, runner
from app.judge.client import JudgeUnavailable
from app.models import (
    IdempotencyRecord,
    JudgeCaseResult,
    JudgeRun,
    LanguageProfile,
    OutboxEvent,
    ProblemVersion,
    Submission,
    User,
)
from app.services import submission_service
from tests.conftest import get_csrf, login, register, write
from tests.fake_judge import CaseSpec, CompileSpec, FakeJudge
from tests.test_admin_accounts import make_admin
from tests.test_admin_problems import ADMIN_PASSWORD, publish_flow

CPP_SOURCE = "#include <iostream>\nint main(){int a,b;std::cin>>a>>b;std::cout<<a+b<<'\\n';}"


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
async def alice(app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        response = await register(client, "alice")
        assert response.status_code == 201, response.text
        yield client


@pytest.fixture(autouse=True)
def relax_submit_limits(monkeypatch):
    monkeypatch.setattr(submission_service.settings, "submit_min_interval_ms", 0)
    monkeypatch.setattr(submission_service.settings, "submit_rate_per_minute", 10000)
    monkeypatch.setattr(submission_service.settings, "submit_pending_limit", 50)
    monkeypatch.setattr(runner.settings, "judge_heartbeat_seconds", 30)


@pytest.fixture
def fake(monkeypatch) -> FakeJudge:
    instance = FakeJudge()
    monkeypatch.setattr(runner, "create_client", lambda: instance)
    return instance


async def submit(
    client: httpx.AsyncClient,
    problem_id: str,
    *,
    language: str = "cpp17",
    source: str = CPP_SOURCE,
    key: str | None = None,
) -> httpx.Response:
    headers = await get_csrf(client)
    headers["Idempotency-Key"] = key or uuid4().hex
    return await client.post(
        "/api/v1/submissions",
        headers=headers,
        json={"problem_id": problem_id, "language_key": language, "source_code": source},
    )


async def test_site_language_changes_apply_to_existing_practice_problem(admin, alice):
    problem_id, version_id, _ = await publish_flow(admin, slug="legacy-practice-language")
    async with session_scope() as db:
        version = await db.get(ProblemVersion, int(version_id))
        assert version is not None
        version.allowed_languages = ["cpp17"]
    accepted = await submit(alice, problem_id, language="python3", source="print(3)")
    assert accepted.status_code == 202, accepted.text

    async with session_scope() as db:
        profile = await db.scalar(
            select(LanguageProfile).where(LanguageProfile.language_key == "python3")
        )
        assert profile is not None
        profile.enabled = False
    try:
        rejected = await submit(alice, problem_id, language="python3", source="print(3)")
        assert rejected.status_code == 422
        assert rejected.json()["code"] == "LANGUAGE_NOT_ALLOWED"
        submission_id = accepted.json()["submission_id"]
        detail = await alice.get(f"/api/v1/submissions/{submission_id}")
        assert detail.status_code == 200, detail.text
        assert detail.json()["language_key"] == "python3"
    finally:
        async with session_scope() as db:
            profile = await db.merge(profile)
            profile.enabled = True


async def make_run_ready(run_id: int) -> None:
    async with session_scope() as db:
        await db.execute(
            text("UPDATE judge_runs SET next_attempt_at = clock_timestamp() WHERE id = :id"),
            {"id": run_id},
        )


async def expire_lease(run_id: int, **values) -> None:
    sets = "lease_expires_at = clock_timestamp() - interval '5 seconds'"
    if "attempt_count" in values:
        sets += ", attempt_count = :attempt_count"
    if values.get("state"):
        sets += ", state = :state"
    params = {k: v for k, v in values.items() if k in ("attempt_count", "state")}
    async with session_scope() as db:
        await db.execute(
            text(f"UPDATE judge_runs SET {sets} WHERE id = :id"), {**params, "id": run_id}
        )


async def fetch_run(run_id: int) -> JudgeRun:
    async with session_scope() as db:
        run = await db.get(JudgeRun, run_id)
        assert run is not None
        return run


# ---------- 受理事务与幂等 ----------


async def test_admin_test_submissions_stay_private_and_queryable(admin, alice, client):
    problem_id, _, _ = await publish_flow(admin, slug="p3-test-submission-privacy")
    public_response = await submit(alice, problem_id)
    test_response = await submit(admin, problem_id)
    assert public_response.status_code == test_response.status_code == 202
    public_id = public_response.json()["submission_id"]
    test_id = test_response.json()["submission_id"]
    base = "/api/v1/submissions"

    for actor in (client, alice, admin):
        listing = (await actor.get(base, params={"page_size": 1})).json()
        assert listing["total"] == 1
        assert [item["id"] for item in listing["items"]] == [public_id]
        filtered = await actor.get(base, params={"username": "root"})
        assert filtered.json()["total"] == 0

    assert (await client.get(base, params={"mine": "true"})).status_code == 401
    for actor in (client, alice):
        assert (await actor.get(f"{base}/{test_id}")).status_code == 404
        assert (await actor.get(f"{base}/{test_id}/source")).status_code == 404
    mine = (await admin.get(base, params={"mine": "true"})).json()
    assert mine["total"] == 1 and mine["items"][0]["id"] == test_id
    assert (await admin.get(f"{base}/{test_id}")).status_code == 200
    runs = await admin.get("/api/v1/admin/judge-runs", params={"submission_id": test_id})
    assert runs.status_code == 200 and runs.json()["total"] == 1


async def test_accept_creates_submission_run_outbox_atomically(admin, alice):
    problem_id, _, _ = await publish_flow(admin, slug="p3-atomic")
    response = await submit(alice, problem_id)
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["state"] == "QUEUED" and body["verdict"] is None
    assert body["generation"] == 1 and body["context"] == "practice"
    assert body["location"] == f"/submissions/{body['submission_id']}"

    async with session_scope() as db:
        submission = await db.get(Submission, int(body["submission_id"]))
        assert submission is not None and submission.current_run_id is not None
        run = await db.get(JudgeRun, submission.current_run_id)
        assert run is not None and run.state == "QUEUED" and run.generation == 1
        outbox = (
            await db.execute(select(OutboxEvent).where(OutboxEvent.run_id == run.id))
        ).scalar_one()
        assert outbox.dispatch_seq == 1 and outbox.published_at is None
        assert submission.effective_run_id is None


async def test_idempotent_replay_conflict_and_missing_key(admin, alice):
    problem_id, _, _ = await publish_flow(admin, slug="p3-idem")
    key = "fixed-key-1234"
    first = await submit(alice, problem_id, key=key)
    second = await submit(alice, problem_id, key=key)
    assert first.status_code == second.status_code == 202
    assert first.json()["submission_id"] == second.json()["submission_id"]
    assert first.json()["submitted_at"] == second.json()["submitted_at"]

    conflict = await submit(alice, problem_id, source=CPP_SOURCE + "\n// changed", key=key)
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_CONFLICT"

    headers = await get_csrf(alice)
    missing = await alice.post(
        "/api/v1/submissions",
        headers=headers,
        json={"problem_id": problem_id, "language_key": "cpp17", "source_code": CPP_SOURCE},
    )
    assert missing.status_code == 422
    assert missing.json()["code"] == "IDEMPOTENCY_KEY_REQUIRED"

    async with session_scope() as db:
        count = (await db.execute(select(func.count()).select_from(Submission))).scalar_one()
        records = (
            await db.execute(select(func.count()).select_from(IdempotencyRecord))
        ).scalar_one()
    assert count == 1 and records == 1


async def test_validation_permissions_and_pending_limit(admin, alice, monkeypatch):
    private_id, _, _ = await publish_flow(admin, slug="p3-private", visibility="private")
    hidden = await submit(alice, private_id)
    assert hidden.status_code == 404 and hidden.json()["code"] == "PROBLEM_NOT_PUBLISHED"

    problem_id, _, _ = await publish_flow(admin, slug="p3-validate")
    bad_language = await submit(alice, problem_id, language="java")
    assert bad_language.status_code == 422
    assert bad_language.json()["code"] == "LANGUAGE_NOT_ALLOWED"

    too_large = await submit(alice, problem_id, source="a" * 65537)
    assert too_large.status_code == 413
    assert too_large.json()["code"] == "SOURCE_TOO_LARGE"

    monkeypatch.setattr(submission_service.settings, "submit_pending_limit", 1)
    first = await submit(alice, problem_id)
    assert first.status_code == 202
    second = await submit(alice, problem_id)
    assert second.status_code == 429
    assert second.json()["code"] == "PENDING_LIMIT_REACHED"


# ---------- 读取权限 ----------


async def test_read_permissions_and_public_list(admin, alice, app):
    problem_id, _, _ = await publish_flow(admin, slug="p3-read")
    response = await submit(alice, problem_id)
    sid = response.json()["submission_id"]

    detail = await alice.get(f"/api/v1/submissions/{sid}")
    assert detail.status_code == 200
    assert "current_run" in detail.json() and "case_results" in detail.json()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as anon:
        summary = await anon.get(f"/api/v1/submissions/{sid}")
        assert summary.status_code == 200
        assert "case_results" not in summary.json()
        assert "compile_log" not in summary.json()
        source = await anon.get(f"/api/v1/submissions/{sid}/source")
        assert source.status_code == 404
        listing = await anon.get("/api/v1/submissions")
        assert listing.status_code == 200
        assert listing.json()["total"] == 1
        assert listing.json()["items"][0]["problem"]["slug"] == "p3-read"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as bob:
        assert (await register(bob, "bob")).status_code == 201
        assert (await bob.get(f"/api/v1/submissions/{sid}/source")).status_code == 404
        assert "case_results" not in (await bob.get(f"/api/v1/submissions/{sid}")).json()

    admin_source = await admin.get(f"/api/v1/submissions/{sid}/source")
    assert admin_source.status_code == 200
    assert admin_source.json()["source_code"] == CPP_SOURCE


# ---------- Worker 执行 ----------


async def test_worker_ac_publishes_effective(admin, alice, fake):
    problem_id, _, _ = await publish_flow(admin, slug="p3-ac")
    response = await submit(alice, problem_id)
    sid = response.json()["submission_id"]
    run_id = int(response.json()["current_run_id"])
    fake.case_specs = [
        CaseSpec(stdout=b"3\n"),
        CaseSpec(stdout=b"2\n"),
    ]
    outcome = await runner.execute_run(run_id)
    assert outcome == "published"

    run = await fetch_run(run_id)
    assert run.state == "FINISHED" and run.verdict == "AC"
    assert run.attempt_count == 1 and run.attempt_token is None
    assert run.max_cpu_ms == 1 and run.max_memory_bytes == 1024 and run.total_cpu_ms == 2

    detail = (await alice.get(f"/api/v1/submissions/{sid}")).json()
    assert detail["current_run"]["verdict"] == "AC"
    assert detail["effective_run"]["id"] == str(run_id)
    assert detail["rejudging"] is False
    assert [c["verdict"] for c in detail["case_results"]] == ["AC", "AC"]

    # 重复消息：终态幂等返回，不重复发布
    assert await runner.execute_run(run_id) == "skipped"
    assert (await fetch_run(run_id)).verdict == "AC"


@pytest.mark.parametrize(
    ("spec", "verdict"),
    [
        (CaseSpec(stdout=b"4\n"), "WA"),
        (CaseSpec(status="Time Limit Exceeded", exit_status=9), "TLE"),
        (CaseSpec(status="Memory Limit Exceeded", exit_status=9), "MLE"),
        (CaseSpec(size_error=True), "OLE"),
        (CaseSpec(status="Nonzero Exit Status", exit_status=3), "RE"),
        (CaseSpec(status="Signalled", exit_status=11), "RE"),
    ],
)
async def test_worker_verdicts_and_skip_remaining(admin, alice, fake, spec, verdict):
    problem_id, _, _ = await publish_flow(admin, slug=f"p3-{verdict.lower()}-{uuid4().hex[:6]}")
    response = await submit(alice, problem_id)
    run_id = int(response.json()["current_run_id"])
    fake.case_specs = [spec, CaseSpec(stdout=b"2\n")]
    assert await runner.execute_run(run_id) == "published"
    run = await fetch_run(run_id)
    assert run.verdict == verdict
    async with session_scope() as db:
        cases = list(
            (
                await db.execute(
                    select(JudgeCaseResult)
                    .where(JudgeCaseResult.run_id == run_id)
                    .order_by(JudgeCaseResult.ordinal)
                )
            )
            .scalars()
            .all()
        )
    assert [c.verdict for c in cases] == [verdict, "SKIPPED"]


async def test_worker_ce_has_no_case_results(admin, alice, fake):
    problem_id, _, _ = await publish_flow(admin, slug="p3-ce")
    response = await submit(alice, problem_id, source="int main(){ syntax error }")
    run_id = int(response.json()["current_run_id"])
    fake.compile_specs = [
        CompileSpec(
            status="Nonzero Exit Status",
            exit_status=1,
            stderr="main.cpp:1:13: error: expected",
            artifact=False,
        )
    ]
    assert await runner.execute_run(run_id) == "published"
    run = await fetch_run(run_id)
    assert run.verdict == "CE" and run.compile_log is not None
    assert "error" in run.compile_log
    async with session_scope() as db:
        count = (
            await db.execute(
                select(func.count())
                .select_from(JudgeCaseResult)
                .where(JudgeCaseResult.run_id == run_id)
            )
        ).scalar_one()
    assert count == 0


async def test_compile_log_truncated_marker(admin, alice, fake):
    problem_id, _, _ = await publish_flow(admin, slug="p3-ce-log")
    response = await submit(alice, problem_id, source="int main(){ syntax error }")
    run_id = int(response.json()["current_run_id"])
    fake.compile_specs = [
        CompileSpec(
            status="Nonzero Exit Status",
            exit_status=1,
            stderr="e" * 300_000,
            artifact=False,
        )
    ]
    assert await runner.execute_run(run_id) == "published"
    run = await fetch_run(run_id)
    assert run.verdict == "CE"
    assert run.compile_log_truncated is True
    assert run.compile_log is not None
    assert len(run.compile_log.encode("utf-8")) <= runner.settings.judge_compile_log_bytes


async def test_worker_infrastructure_retry_then_success(admin, alice, fake):
    problem_id, _, _ = await publish_flow(admin, slug="p3-retry")
    response = await submit(alice, problem_id)
    run_id = int(response.json()["current_run_id"])
    fake.run_errors = [JudgeUnavailable("sandbox down")]
    fake.case_specs = [CaseSpec(stdout=b"3\n"), CaseSpec(stdout=b"2\n")]

    assert await runner.execute_run(run_id) == "requeued"
    run = await fetch_run(run_id)
    assert run.state == "QUEUED" and run.attempt_count == 1 and run.attempt_token is None
    async with session_scope() as db:
        seqs = list(
            (
                await db.execute(
                    select(OutboxEvent.dispatch_seq).where(OutboxEvent.run_id == run_id)
                )
            ).scalars()
        )
    assert seqs == [1, 2]

    await make_run_ready(run_id)
    assert await runner.execute_run(run_id) == "published"
    run = await fetch_run(run_id)
    assert run.verdict == "AC" and run.attempt_count == 2


async def test_worker_attempts_exhausted_to_se(admin, alice, fake):
    problem_id, _, _ = await publish_flow(admin, slug="p3-exhaust")
    response = await submit(alice, problem_id)
    run_id = int(response.json()["current_run_id"])
    fake.run_errors = [
        JudgeUnavailable("down-1"),
        JudgeUnavailable("down-2"),
        JudgeUnavailable("down-3"),
    ]
    assert await runner.execute_run(run_id) == "requeued"
    await make_run_ready(run_id)
    assert await runner.execute_run(run_id) == "requeued"
    await make_run_ready(run_id)
    assert await runner.execute_run(run_id) == "se"

    run = await fetch_run(run_id)
    assert run.state == "FINISHED" and run.verdict == "SE"
    assert run.attempt_count == 3 and run.internal_error_code == "JUDGE_UNAVAILABLE"
    async with session_scope() as db:
        submission = await db.get(Submission, int(response.json()["submission_id"]))
        assert submission is not None and submission.effective_run_id is None


# ---------- 领取、租约与恢复 ----------


async def test_concurrent_claim_only_one_wins(admin, alice):
    problem_id, _, _ = await publish_flow(admin, slug="p3-claim")
    response = await submit(alice, problem_id)
    run_id = int(response.json()["current_run_id"])
    results = await asyncio.gather(runner.claim_run(run_id), runner.claim_run(run_id))
    assert sum(1 for item in results if item is not None) == 1
    run = await fetch_run(run_id)
    assert run.state == "COMPILING" and run.attempt_count == 1


async def test_heartbeat_renews_lease_and_detects_token_loss(admin, alice, monkeypatch):
    problem_id, _, _ = await publish_flow(admin, slug="p3-heartbeat")
    response = await submit(alice, problem_id)
    run_id = int(response.json()["current_run_id"])
    token, _ = await runner.claim_run(run_id)  # type: ignore[misc]
    first = await fetch_run(run_id)

    monkeypatch.setattr(runner.settings, "judge_heartbeat_seconds", 0.05)
    stop = asyncio.Event()
    lost = asyncio.Event()
    task = asyncio.create_task(runner._heartbeat_loop(run_id, token, stop, lost))
    await asyncio.sleep(0.25)
    after = await fetch_run(run_id)
    assert after.heartbeat_at is not None and after.lease_expires_at is not None
    assert after.heartbeat_at > first.heartbeat_at  # type: ignore[operator]

    async with session_scope() as db:
        await db.execute(
            text("UPDATE judge_runs SET attempt_token = 'stale-token' WHERE id = :id"),
            {"id": run_id},
        )
    await asyncio.sleep(0.15)
    assert lost.is_set()
    stop.set()
    await task


async def test_lease_expiry_recovery_requeues_and_reruns(admin, alice, fake):
    problem_id, _, _ = await publish_flow(admin, slug="p3-recover")
    response = await submit(alice, problem_id)
    run_id = int(response.json()["current_run_id"])
    claimed = await runner.claim_run(run_id)
    assert claimed is not None
    token, _ = claimed
    case = await _first_case(run_id)
    assert await runner._write_case_result(run_id, token, case, "AC", 1, 1, 1024, 0, None)
    await expire_lease(run_id)
    result = await dispatcher.recover_once()
    assert result["requeued"] == 1

    async with session_scope() as db:
        stale = (
            await db.execute(
                select(func.count())
                .select_from(JudgeCaseResult)
                .where(JudgeCaseResult.run_id == run_id)
            )
        ).scalar_one()
    assert stale == 0  # 旧 attempt 的逐点结果在重新入队时清理

    run = await fetch_run(run_id)
    assert run.state == "QUEUED" and run.attempt_count == 1 and run.attempt_token is None
    async with session_scope() as db:
        seqs = list(
            (
                await db.execute(
                    select(OutboxEvent.dispatch_seq).where(OutboxEvent.run_id == run_id)
                )
            ).scalars()
        )
    assert seqs == [1, 2]

    await make_run_ready(run_id)
    fake.case_specs = [CaseSpec(stdout=b"3\n"), CaseSpec(stdout=b"2\n")]
    assert await runner.execute_run(run_id) == "published"
    assert (await fetch_run(run_id)).verdict == "AC"


async def test_expired_lease_at_attempt_limit_becomes_se(admin, alice):
    problem_id, _, _ = await publish_flow(admin, slug="p3-lease-se")
    response = await submit(alice, problem_id)
    run_id = int(response.json()["current_run_id"])
    assert await runner.claim_run(run_id) is not None
    await expire_lease(run_id, attempt_count=3, state="RUNNING")
    result = await dispatcher.recover_once()
    assert result["exhausted"] == 1
    run = await fetch_run(run_id)
    assert run.state == "FINISHED" and run.verdict == "SE"
    assert run.internal_error_code == "LEASE_EXHAUSTED"


async def test_old_attempt_and_generation_cannot_publish(admin, alice, fake):
    problem_id, _, _ = await publish_flow(admin, slug="p3-stale")
    response = await submit(alice, problem_id)
    sid = int(response.json()["submission_id"])
    run_id = int(response.json()["current_run_id"])
    token1, _ = await runner.claim_run(run_id)  # type: ignore[misc]
    await expire_lease(run_id, state="QUEUED")
    token2, _ = await runner.claim_run(run_id)  # type: ignore[misc]

    case = await _first_case(run_id)
    assert not await runner._write_case_result(run_id, token1, case, "AC", 0, 0, 1024, 0, None)
    assert not await runner._finish(run_id, token1, "AC")
    assert await runner._finish(run_id, token2, "AC")
    assert (await fetch_run(run_id)).verdict == "AC"

    headers = await get_csrf(admin)
    headers["Idempotency-Key"] = "rejudge-stale-1"
    rejudged = await admin.post(
        f"/api/v1/admin/submissions/{sid}/rejudge", headers=headers, json={"reason": "stale"}
    )
    assert rejudged.status_code == 202
    assert rejudged.json()["generation"] == 2
    assert not await runner._finish(run_id, token2, "WA")


async def _first_case(run_id: int) -> object:
    async with session_scope() as db:
        run = await db.get(JudgeRun, run_id)
        assert run is not None
        from app.models import ProblemVersion, TestCase

        version = await db.get(ProblemVersion, run.problem_version_id)
        assert version is not None and version.test_suite_id is not None
        case = (
            (
                await db.execute(
                    select(TestCase)
                    .where(TestCase.test_suite_id == version.test_suite_id)
                    .order_by(TestCase.ordinal)
                )
            )
            .scalars()
            .first()
        )
        assert case is not None
        return case


async def test_publish_after_lock_wait_uses_current_state(admin, alice, fake, monkeypatch):
    """R1：发布锁等待期间 run 已完成，最终发布必须拒绝而非覆盖旧状态。"""
    problem_id, _, _ = await publish_flow(admin, slug="p3-publish-recheck")
    response = await submit(alice, problem_id)
    sid = int(response.json()["submission_id"])
    run_id = int(response.json()["current_run_id"])
    token, _ = await runner.claim_run(run_id)  # type: ignore[misc]

    async def concurrent_finish() -> None:
        async with session_scope() as db:
            await db.execute(
                text(
                    "UPDATE judge_runs SET state='FINISHED', verdict='AC', "
                    "finished_at=clock_timestamp() WHERE id = :id"
                ),
                {"id": run_id},
            )

    monkeypatch.setattr(runner, "_pre_publish_lock_hook", concurrent_finish)
    assert not await runner._finish(run_id, token, "WA")

    run = await fetch_run(run_id)
    assert run.state == "FINISHED" and run.verdict == "AC"
    async with session_scope() as db:
        submission = await db.get(Submission, sid)
        assert submission is not None and submission.effective_run_id is None


async def test_case_write_rejects_token_changed_before_lock(admin, alice, fake, monkeypatch):
    """R2：逐点写入在令牌变更后必须按锁后数据库当前值拒绝旧结果。"""
    problem_id, _, _ = await publish_flow(admin, slug="p3-case-stale")
    response = await submit(alice, problem_id)
    run_id = int(response.json()["current_run_id"])
    token, _ = await runner.claim_run(run_id)  # type: ignore[misc]
    case = await _first_case(run_id)

    async def replace_token() -> None:
        async with session_scope() as db:
            await db.execute(
                text(
                    "UPDATE judge_runs SET attempt_token='new-attempt', state='QUEUED' "
                    "WHERE id = :id"
                ),
                {"id": run_id},
            )

    monkeypatch.setattr(runner, "_pre_case_write_lock_hook", replace_token)
    assert not await runner._write_case_result(run_id, token, case, "AC", 1, 1, 1024, 0, None)
    run = await fetch_run(run_id)
    assert run.attempt_token == "new-attempt" and run.state == "QUEUED"
    async with session_scope() as db:
        count = (
            await db.execute(
                select(func.count())
                .select_from(JudgeCaseResult)
                .where(JudgeCaseResult.run_id == run_id)
            )
        ).scalar_one()
    assert count == 0


async def test_case_write_holds_locks_against_token_change(admin, alice, fake, monkeypatch):
    """R2：写入持锁期间令牌变更被阻塞；写入完成后恢复再清理旧结果。"""
    problem_id, _, _ = await publish_flow(admin, slug="p3-case-lock")
    response = await submit(alice, problem_id)
    run_id = int(response.json()["current_run_id"])
    token, _ = await runner.claim_run(run_id)  # type: ignore[misc]
    case = await _first_case(run_id)

    entered = asyncio.Event()
    release = asyncio.Event()

    async def pause_after_lock() -> None:
        entered.set()
        await asyncio.wait_for(release.wait(), 5)

    monkeypatch.setattr(runner, "_post_case_write_lock_hook", pause_after_lock)
    writer = asyncio.create_task(
        runner._write_case_result(run_id, token, case, "AC", 1, 1, 1024, 0, None)
    )
    try:
        assert await asyncio.wait_for(entered.wait(), 5)

        async def change_token() -> None:
            async with session_factory() as db:
                await db.execute(text("SET LOCAL lock_timeout = '200ms'"))
                await db.execute(
                    text("UPDATE judge_runs SET attempt_token='new-attempt' WHERE id = :id"),
                    {"id": run_id},
                )
                await db.commit()

        with pytest.raises(OperationalError):
            await asyncio.wait_for(change_token(), 3)

        release.set()
        assert await asyncio.wait_for(writer, 5) is True
    finally:
        release.set()
        if not writer.done():
            await asyncio.wait_for(writer, 5)

    async with session_scope() as db:
        written = (
            await db.execute(
                select(func.count())
                .select_from(JudgeCaseResult)
                .where(JudgeCaseResult.run_id == run_id)
            )
        ).scalar_one()
    assert written == 1

    async with session_scope() as db:
        await db.execute(
            text(
                "UPDATE judge_runs SET attempt_token='new-attempt', state='QUEUED' WHERE id = :id"
            ),
            {"id": run_id},
        )
        await db.execute(text("DELETE FROM judge_case_results WHERE run_id = :id"), {"id": run_id})
    async with session_scope() as db:
        count = (
            await db.execute(
                select(func.count())
                .select_from(JudgeCaseResult)
                .where(JudgeCaseResult.run_id == run_id)
            )
        ).scalar_one()
        run = await db.get(JudgeRun, run_id)
        assert run is not None and run.attempt_token == "new-attempt"
    assert count == 0


# ---------- 发件箱与 Redis ----------


async def test_dispatch_publish_failure_retry_and_success(admin, alice):
    problem_id, _, _ = await publish_flow(admin, slug="p3-outbox")
    response = await submit(alice, problem_id)
    run_id = int(response.json()["current_run_id"])

    def boom(_: int) -> None:
        raise ConnectionError("redis down")

    assert await dispatcher.dispatch_once(sender=boom) == 0
    async with session_scope() as db:
        event = (
            await db.execute(select(OutboxEvent).where(OutboxEvent.run_id == run_id))
        ).scalar_one()
        assert event.published_at is None and event.claim_token is None
        assert event.last_error and event.attempt_count == 1

    async with session_scope() as db:
        await db.execute(
            text("UPDATE outbox_events SET available_at = clock_timestamp() WHERE run_id = :id"),
            {"id": run_id},
        )
    sent: list[int] = []
    assert await dispatcher.dispatch_once(sender=sent.append) == 1
    assert sent == [run_id]
    async with session_scope() as db:
        event = (
            await db.execute(select(OutboxEvent).where(OutboxEvent.run_id == run_id))
        ).scalar_one()
        assert event.published_at is not None
    assert await dispatcher.dispatch_once(sender=sent.append) == 0


async def test_release_claim_backoff_and_superseded(admin, alice, monkeypatch):
    monkeypatch.setattr(dispatcher.settings, "outbox_backoff_jitter_seconds", 0.0)
    problem_id, _, _ = await publish_flow(admin, slug="p3-outbox-superseded")
    response = await submit(alice, problem_id)
    run_id = int(response.json()["current_run_id"])

    def boom(_: int) -> None:
        raise ConnectionError("redis down")

    assert await dispatcher.dispatch_once(sender=boom) == 0
    async with session_scope() as db:
        event = (
            await db.execute(select(OutboxEvent).where(OutboxEvent.run_id == run_id))
        ).scalar_one()
        delay = (
            await db.execute(
                select(func.extract("epoch", event.available_at - func.clock_timestamp()))
            )
        ).scalar_one()
        assert 0.5 <= float(delay) <= 2.0, delay
        event_id = event.id
        event.claim_token = "new-claim-token"
        event.claimed_until = func.clock_timestamp() + func.make_interval(0, 0, 0, 0, 0, 0, 30)
        await db.flush()

    assert not await dispatcher._release_claim(event_id, "stale-token", "stale failure", 1)
    async with session_scope() as db:
        event = await db.get(OutboxEvent, event_id)
        assert event is not None
        assert event.claim_token == "new-claim-token"
        assert event.claimed_until is not None


def test_dispatch_backoff_grows_and_caps(monkeypatch):
    monkeypatch.setattr(dispatcher.settings, "outbox_backoff_jitter_seconds", 0.0)
    monkeypatch.setattr(dispatcher.settings, "outbox_backoff_base_seconds", 1.0)
    monkeypatch.setattr(dispatcher.settings, "outbox_backoff_max_seconds", 30.0)
    delays = [dispatcher._dispatch_backoff_seconds(i) for i in range(1, 8)]
    assert delays == [1.0, 2.0, 4.0, 8.0, 16.0, 30.0, 30.0]

    monkeypatch.setattr(dispatcher.settings, "outbox_backoff_jitter_seconds", 1.0)
    for attempt in range(1, 7):
        value = dispatcher._dispatch_backoff_seconds(attempt)
        base = delays[attempt - 1]
        assert base <= value <= base + 1.0


def test_dispatch_backoff_large_attempt_counts_stay_finite(monkeypatch):
    """R3 补修：attempt_count ≥ 1025 不得因 2**exponent 溢出。"""
    import math

    monkeypatch.setattr(dispatcher.settings, "outbox_backoff_base_seconds", 1.0)
    monkeypatch.setattr(dispatcher.settings, "outbox_backoff_max_seconds", 30.0)
    monkeypatch.setattr(dispatcher.settings, "outbox_backoff_jitter_seconds", 0.0)
    for attempt in (1025, 10_000, 10**9):
        value = dispatcher._dispatch_backoff_seconds(attempt)
        assert math.isfinite(value)
        assert value == 30.0

    monkeypatch.setattr(dispatcher.settings, "outbox_backoff_jitter_seconds", 1.0)
    for attempt in (1025, 10_000, 10**9):
        value = dispatcher._dispatch_backoff_seconds(attempt)
        assert math.isfinite(value)
        assert 30.0 <= value <= 31.0

    # base/max 语义仍可配置：大次数同样封顶在 max + jitter 区间
    monkeypatch.setattr(dispatcher.settings, "outbox_backoff_base_seconds", 2.0)
    monkeypatch.setattr(dispatcher.settings, "outbox_backoff_max_seconds", 10.0)
    monkeypatch.setattr(dispatcher.settings, "outbox_backoff_jitter_seconds", 0.0)
    assert dispatcher._dispatch_backoff_seconds(1025) == 10.0


async def test_failed_dispatch_does_not_clear_new_claim(admin, alice, monkeypatch):
    """A 的失败分支不得覆盖 B 的新 claim（显式线程同步 + 超时）。"""
    import threading

    monkeypatch.setattr(dispatcher.settings, "dispatcher_claim_seconds", 0)
    monkeypatch.setattr(dispatcher.settings, "outbox_backoff_jitter_seconds", 0.0)
    problem_id, _, _ = await publish_flow(admin, slug="p3-outbox-race")
    response = await submit(alice, problem_id)
    run_id = int(response.json()["current_run_id"])

    a_sent = threading.Event()
    b_sent = threading.Event()
    release_a = threading.Event()
    release_b = threading.Event()

    def sender_a(_: int) -> None:
        a_sent.set()
        release_a.wait(timeout=10)
        raise ConnectionError("a-down")

    def sender_b(_: int) -> None:
        b_sent.set()
        release_b.wait(timeout=10)
        raise ConnectionError("b-down")

    task_a = asyncio.create_task(dispatcher.dispatch_once(sender=sender_a))
    task_b = None
    try:
        assert await asyncio.wait_for(asyncio.to_thread(a_sent.wait, 5), 6)
        task_b = asyncio.create_task(dispatcher.dispatch_once(sender=sender_b))
        assert await asyncio.wait_for(asyncio.to_thread(b_sent.wait, 5), 6)

        release_a.set()
        assert await asyncio.wait_for(task_a, 10) == 0
        async with session_scope() as db:
            event = (
                await db.execute(select(OutboxEvent).where(OutboxEvent.run_id == run_id))
            ).scalar_one()
            # A 的释放不得清空 B 仍有效的 claim
            assert event.claim_token is not None
            assert event.claimed_until is not None

        release_b.set()
        assert await asyncio.wait_for(task_b, 10) == 0
        async with session_scope() as db:
            event = (
                await db.execute(select(OutboxEvent).where(OutboxEvent.run_id == run_id))
            ).scalar_one()
            assert event.claim_token is None and event.claimed_until is None
            assert event.last_error == "b-down" and event.attempt_count == 2
    finally:
        release_a.set()
        release_b.set()
        if task_b is not None and not task_b.done():
            await asyncio.wait_for(task_b, 10)


async def test_message_loss_redelivery_for_long_queued(admin, alice):
    problem_id, _, _ = await publish_flow(admin, slug="p3-loss")
    response = await submit(alice, problem_id)
    run_id = int(response.json()["current_run_id"])
    await dispatcher.dispatch_once(sender=lambda _: None)
    async with session_scope() as db:
        await db.execute(
            text(
                "UPDATE outbox_events SET created_at = clock_timestamp() - interval '10 minutes', "
                "available_at = clock_timestamp() - interval '10 minutes' "
                "WHERE run_id = :id"
            ),
            {"id": run_id},
        )
    result = await dispatcher.recover_once()
    assert result["redelivered"] == 1
    async with session_scope() as db:
        seqs = list(
            (
                await db.execute(
                    select(OutboxEvent.dispatch_seq).where(OutboxEvent.run_id == run_id)
                )
            ).scalars()
        )
    assert seqs == [1, 2]
    assert (await fetch_run(run_id)).state == "QUEUED"


async def test_pending_outbox_prefix_cannot_starve_a_lost_message(admin, alice, monkeypatch):
    monkeypatch.setattr(submission_service.settings, "submit_pending_limit", 60)
    problem_id, _, _ = await publish_flow(admin, slug="p3-recovery-fairness")
    run_ids = []
    for _ in range(51):
        response = await submit(alice, problem_id)
        assert response.status_code == 202, response.text
        run_ids.append(int(response.json()["current_run_id"]))
    async with session_scope() as db:
        await db.execute(
            text(
                "UPDATE outbox_events SET created_at = clock_timestamp() - interval '10 minutes', "
                "published_at = clock_timestamp() - interval '10 minutes' WHERE run_id = :id"
            ),
            {"id": run_ids[-1]},
        )

    assert (await dispatcher.recover_once())["redelivered"] == 1
    assert (await dispatcher.recover_once())["redelivered"] == 0
    async with session_scope() as db:
        events = (
            (await db.execute(select(OutboxEvent).where(OutboxEvent.dispatch_seq == 2)))
            .scalars()
            .all()
        )
        assert [event.run_id for event in events] == [run_ids[-1]]


async def test_submission_survives_redis_outage(admin, alice, monkeypatch):
    import app.core.ratelimit as ratelimit

    class DownRedis:
        def pipeline(self) -> None:
            raise ConnectionError("redis down")

    monkeypatch.setattr(ratelimit, "get_redis", lambda: DownRedis())
    problem_id, _, _ = await publish_flow(admin, slug="p3-redis")
    response = await submit(alice, problem_id)
    assert response.status_code == 202, response.text

    sent: list[int] = []
    assert await dispatcher.dispatch_once(sender=sent.append) == 1
    assert sent == [int(response.json()["current_run_id"])]


# ---------- 重判 ----------


async def test_rejudge_generation_and_effective_switch(admin, alice, fake):
    problem_id, _, _ = await publish_flow(admin, slug="p3-rejudge")
    response = await submit(alice, problem_id)
    sid = int(response.json()["submission_id"])
    first_run = int(response.json()["current_run_id"])
    fake.case_specs = [CaseSpec(stdout=b"3\n"), CaseSpec(stdout=b"2\n")]
    assert await runner.execute_run(first_run) == "published"

    headers = await get_csrf(admin)
    headers["Idempotency-Key"] = "rejudge-key-1"
    rejudge = await admin.post(
        f"/api/v1/admin/submissions/{sid}/rejudge", headers=headers, json={"reason": "环境升级"}
    )
    assert rejudge.status_code == 202, rejudge.text
    body = rejudge.json()
    assert body["previous_generation"] == 1 and body["generation"] == 2
    assert body["effective_run_id"] == str(first_run)
    second_run = int(body["run_id"])

    detail = (await alice.get(f"/api/v1/submissions/{sid}")).json()
    assert detail["rejudging"] is True
    assert detail["effective_run"]["verdict"] == "AC"
    assert detail["current_run"]["state"] == "QUEUED"

    # 相同幂等键重放返回原响应；不同内容冲突
    replay = await admin.post(
        f"/api/v1/admin/submissions/{sid}/rejudge", headers=headers, json={"reason": "环境升级"}
    )
    assert replay.status_code == 202 and replay.json()["run_id"] == body["run_id"]
    headers2 = await get_csrf(admin)
    headers2["Idempotency-Key"] = "rejudge-key-1"
    conflict = await admin.post(
        f"/api/v1/admin/submissions/{sid}/rejudge", headers=headers2, json={"reason": "other"}
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_CONFLICT"

    # 当前目标未终态时再次重判 → 409
    headers3 = await get_csrf(admin)
    headers3["Idempotency-Key"] = "rejudge-key-2"
    in_progress = await admin.post(
        f"/api/v1/admin/submissions/{sid}/rejudge", headers=headers3, json={"reason": None}
    )
    assert in_progress.status_code == 409
    assert in_progress.json()["code"] == "REJUDGE_IN_PROGRESS"

    fake.case_specs = [CaseSpec(stdout=b"5\n"), CaseSpec(stdout=b"2\n")]
    assert await runner.execute_run(second_run) == "published"
    detail = (await alice.get(f"/api/v1/submissions/{sid}")).json()
    assert detail["current_run"]["verdict"] == "WA"
    assert detail["effective_run"]["id"] == str(second_run)
    assert detail["effective_verdict"] == "WA"
    assert detail["rejudging"] is False

    async with session_scope() as db:
        runs = list(
            (
                await db.execute(
                    select(JudgeRun)
                    .where(JudgeRun.submission_id == sid)
                    .order_by(JudgeRun.generation)
                )
            )
            .scalars()
            .all()
        )
        audits = (
            await db.execute(
                text(
                    "SELECT count(*) FROM audit_logs WHERE action='submission.rejudge' "
                    "AND object_id = :oid"
                ),
                {"oid": str(sid)},
            )
        ).scalar_one()
    assert [(r.generation, r.verdict) for r in runs] == [(1, "AC"), (2, "WA")]
    assert audits == 1


async def test_concurrent_rejudge_exactly_one_wins(admin, alice, fake):
    problem_id, _, _ = await publish_flow(admin, slug="p3-rejudge-race")
    response = await submit(alice, problem_id)
    sid = int(response.json()["submission_id"])
    first_run = int(response.json()["current_run_id"])
    fake.case_specs = [CaseSpec(stdout=b"3\n"), CaseSpec(stdout=b"2\n")]
    assert await runner.execute_run(first_run) == "published"

    async def call(reason: str, key: str) -> httpx.Response:
        headers = await get_csrf(admin)
        headers["Idempotency-Key"] = key
        return await admin.post(
            f"/api/v1/admin/submissions/{sid}/rejudge", headers=headers, json={"reason": reason}
        )

    results = await asyncio.gather(call("a", "race-key-a"), call("b", "race-key-b"))
    codes = sorted(r.status_code for r in results)
    assert codes == [202, 409]
    async with session_scope() as db:
        count = (
            await db.execute(
                select(func.count()).select_from(JudgeRun).where(JudgeRun.submission_id == sid)
            )
        ).scalar_one()
    assert count == 2


async def test_rejudge_final_se_keeps_previous_effective(admin, alice, fake):
    problem_id, _, _ = await publish_flow(admin, slug="p3-rejudge-se")
    response = await submit(alice, problem_id)
    sid = int(response.json()["submission_id"])
    first_run = int(response.json()["current_run_id"])
    fake.case_specs = [CaseSpec(stdout=b"3\n"), CaseSpec(stdout=b"2\n")]
    assert await runner.execute_run(first_run) == "published"

    headers = await get_csrf(admin)
    headers["Idempotency-Key"] = "rejudge-se-1"
    rejudge = await admin.post(
        f"/api/v1/admin/submissions/{sid}/rejudge", headers=headers, json={"reason": "故障"}
    )
    second_run = int(rejudge.json()["run_id"])
    fake.compile_specs = [CompileSpec(status="Internal Error", exit_status=0, artifact=False)]
    assert await runner.execute_run(second_run) == "se"

    detail = (await alice.get(f"/api/v1/submissions/{sid}")).json()
    assert detail["current_run"]["verdict"] == "SE"
    assert detail["effective_run"]["id"] == str(first_run)
    assert detail["effective_verdict"] == "AC"
    run = await fetch_run(second_run)
    assert run.internal_error_code == "COMPILE_ENVIRONMENT_ERROR"


# ---------- 管理接口、语言与健康 ----------


async def test_languages_and_admin_judge_health(admin, app, monkeypatch):
    languages = await admin.get("/api/v1/languages")
    assert languages.status_code == 200
    items = {item["language_key"]: item for item in languages.json()["items"]}
    assert items["cpp17"]["environment_version"] == "g++ 13.3.0"
    assert items["python3"]["environment_version"] == "Python 3.12.3"
    assert items["cpp17"]["defaults"]["cpu_ms"] == 1000

    import app.api.admin_judge as admin_judge

    monkeypatch.setattr(admin_judge, "create_client", lambda: FakeJudge())
    health = await admin.get("/api/v1/admin/judge-health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["version"] == "v1.14.0-fake"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as anon:
        assert (await anon.get("/api/v1/admin/judge-health")).status_code == 404
        assert (await anon.post("/api/v1/admin/submissions/1/rejudge")).status_code == 404


# ---------- 事务回滚 ----------


async def test_accept_rolls_back_all_rows_on_commit_failure(admin, alice):
    problem_id, _, _ = await publish_flow(admin, slug="p3-rollback")
    async with session_scope() as db:
        user = (await db.execute(select(User).where(User.username == "alice"))).scalar_one()
        user_id = user.id

    async with session_factory() as db:
        user = (await db.execute(select(User).where(User.id == user_id))).scalar_one()

        async def boom() -> None:
            raise RuntimeError("commit failed")

        db.commit = boom  # type: ignore[method-assign]
        with pytest.raises(RuntimeError):
            await submission_service.accept_practice_submission(
                db,
                user,
                problem_id=problem_id,
                language_key="cpp17",
                source_code=CPP_SOURCE,
                idempotency_key="rollback-key-1",
            )

    async with session_scope() as db:
        for model in (Submission, JudgeRun, OutboxEvent, IdempotencyRecord):
            count = (await db.execute(select(func.count()).select_from(model))).scalar_one()
            assert count == 0


async def test_language_profiles_are_seeded():
    async with session_scope() as db:
        profiles = list((await db.execute(select(LanguageProfile))).scalars().all())
    assert {p.language_key for p in profiles} == {"cpp17", "python3", "java21"}
    assert all(p.enabled for p in profiles)


async def test_practice_version_matches_open_statement_and_old_replay(admin, alice):
    slug = "practice-version-guard"
    problem_id, old, _ = await publish_flow(admin, slug=slug)
    body = {
        "problem_id": problem_id,
        "problem_version_id": old,
        "language_key": "cpp17",
        "source_code": CPP_SOURCE,
    }
    headers = {**await get_csrf(alice), "Idempotency-Key": uuid4().hex}
    accepted = await alice.post("/api/v1/submissions", headers=headers, json=body)
    assert accepted.status_code == 202
    draft = await write(admin, "POST", f"/api/v1/admin/problems/{problem_id}/versions", json={})
    assert draft.status_code == 201, draft.text
    new = draft.json()["id"]
    patch = await write(
        admin, "PATCH", f"/api/v1/admin/versions/{new}", json={"statement_md": "Updated."}
    )
    assert patch.status_code == 200, patch.text
    publish = await write(admin, "POST", f"/api/v1/admin/versions/{new}/publish")
    assert publish.status_code == 200, publish.text
    replay = await alice.post("/api/v1/submissions", headers=headers, json=body)
    assert replay.status_code == 202 and replay.json() == accepted.json()
    conflict = await alice.post(
        "/api/v1/submissions", headers=headers, json={**body, "problem_version_id": new}
    )
    assert conflict.status_code == 409 and conflict.json()["code"] == "IDEMPOTENCY_KEY_CONFLICT"
    stale = await alice.post(
        "/api/v1/submissions", headers={**headers, "Idempotency-Key": uuid4().hex}, json=body
    )
    assert stale.status_code == 409 and stale.json()["code"] == "PROBLEM_VERSION_CHANGED"
    trial = await write(
        alice,
        "POST",
        f"/api/v1/problems/{slug}/trial-runs",
        json={
            "problem_version_id": old,
            "language_key": "cpp17",
            "source_code": CPP_SOURCE,
            "mode": "custom",
        },
    )
    assert trial.status_code == 409 and trial.json()["code"] == "PROBLEM_VERSION_CHANGED"
    blank = await submit(alice, problem_id, source=" \n\t")
    assert blank.status_code == 422 and blank.json()["code"] == "VALIDATION_ERROR"
    oversized = await submit(alice, problem_id, source="界" * 21846)
    assert oversized.status_code == 413 and oversized.json()["code"] == "SOURCE_TOO_LARGE"
    async with session_scope() as db:
        for model in (Submission, JudgeRun, OutboxEvent):
            assert await db.scalar(select(func.count()).select_from(model)) == 1


async def test_bigint_route_and_filter_errors(client):
    invalid = "9223372036854775808"
    for path in (f"/api/v1/submissions/{invalid}", f"/api/v1/contests/{invalid}"):
        response = await client.get(path)
        assert response.status_code == 404, response.text
    for name in ("problem_id", "user_id"):
        response = await client.get("/api/v1/submissions", params={name: invalid})
        assert response.status_code == 422 and response.json()["code"] == "VALIDATION_ERROR"
