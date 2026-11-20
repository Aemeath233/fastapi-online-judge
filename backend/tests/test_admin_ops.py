"""P6 运维：概览、审计、评测运行查询、受限批量重判与榜单重建（A7）。"""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.core.db import session_scope
from app.models import AuditLog, JudgeRun, RejudgeBatch, RejudgeBatchItem, Submission
from app.schemas.ops import JudgeProbe
from app.services import ops
from tests.conftest import get_csrf, write
from tests.test_admin_problems import publish_flow
from tests.test_contests import (
    admin,
    contest_submit,
    make_contest,
    register_all,
    seed_contest_submission,
    standings,
    users,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def relax_limits(monkeypatch):
    from app.services import submission_service

    monkeypatch.setattr(submission_service.settings, "submit_min_interval_ms", 0)
    monkeypatch.setattr(submission_service.settings, "submit_rate_per_minute", 10000)
    monkeypatch.setattr(submission_service.settings, "submit_pending_limit", 50)


async def _counts() -> tuple[int, int, int, int]:
    async with session_scope() as db:
        submissions = (await db.execute(select(func.count()).select_from(Submission))).scalar_one()
        runs = (await db.execute(select(func.count()).select_from(JudgeRun))).scalar_one()
        batches = (await db.execute(select(func.count()).select_from(RejudgeBatch))).scalar_one()
        items = (await db.execute(select(func.count()).select_from(RejudgeBatchItem))).scalar_one()
    return int(submissions), int(runs), int(batches), int(items)


async def test_overview_reports_queue_se_and_judge(admin, users, monkeypatch):
    problem = await publish_flow(admin, slug="p6-overview")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-5))
    await register_all(contest["id"], ["alice"])
    accepted = await contest_submit(users["alice"], contest["id"], "A")
    assert accepted.status_code == 202
    _, run_id = await seed_contest_submission(
        contest=contest, label="A", username="bob", verdict=None, minute=1, state="QUEUED"
    )
    async with session_scope() as db:
        run = await db.get(JudgeRun, run_id)
        assert run is not None
        run.attempt_count = 1
        se_submission, se_run = await seed_contest_submission(
            contest=contest, label="A", username="alice", verdict="SE", minute=2
        )
        _ = se_submission

    async def fake_probe():
        return JudgeProbe(status="ok", version="1.14.0", latency_ms=3, error=None)

    monkeypatch.setattr(ops, "_judge_probe", fake_probe)
    response = await admin.get("/api/v1/admin/overview")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["queue"]["queued_runs"] == 2
    assert body["queue"]["pending_runs"] == 2
    assert body["queue"]["retrying_runs"] == 1
    assert body["queue"]["unacknowledged_system_errors"] == 1
    assert body["judge"]["status"] == "ok"
    assert any(item["run_id"] == str(se_run) for item in body["recent_system_errors"])


async def test_audit_logs_and_judge_runs_filters(admin, users):
    problem = await publish_flow(admin, slug="p6-audit")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-5))
    audit_response = await admin.get(
        "/api/v1/admin/audit-logs",
        params={"action": "contest.publish", "object_type": "contest"},
    )
    assert audit_response.status_code == 200, audit_response.text
    body = audit_response.json()
    assert body["total"] >= 1
    assert all(item["action"] == "contest.publish" for item in body["items"])
    assert body["items"][0]["actor_username"] == "root"

    _, run_id = await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="SE", minute=1
    )
    runs = await admin.get(
        "/api/v1/admin/judge-runs", params={"verdict": "SE", "contest_id": contest["id"]}
    )
    assert runs.status_code == 200, runs.text
    items = runs.json()["items"]
    assert any(item["id"] == str(run_id) and item["contest_id"] == contest["id"] for item in items)


async def test_batch_rejudge_success_partial_idempotency_and_progress(admin, users, monkeypatch):
    problem = await publish_flow(admin, slug="p6-batch")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-10))
    await register_all(contest["id"], ["alice"])
    first, first_run = await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="AC", minute=1
    )
    second, second_run = await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="WA", minute=2
    )
    monkeypatch.setattr(ops.settings, "batch_rejudge_max_items", 3)
    payload = {"submission_ids": [str(first), str(second), "999999"], "reason": "P6 批量回归"}
    headers = await get_csrf(admin)
    headers["Idempotency-Key"] = "batch-rejudge-key"
    response = await admin.post("/api/v1/admin/rejudge-batches", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["total"], body["succeeded"], body["failed"]) == (3, 2, 1)
    assert [item["status"] for item in body["items"]] == ["accepted", "accepted", "failed"]
    assert body["items"][2]["error_code"] == "NOT_FOUND"
    accepted = {item["submission_id"]: item for item in body["items"][:2]}
    assert accepted[str(first)]["generation"] == 2
    assert accepted[str(second)]["generation"] == 2

    async with session_scope() as db:
        submission = await db.get(Submission, first)
        assert submission is not None
        run = await db.get(JudgeRun, int(accepted[str(first)]["run_id"]))
        assert run is not None and run.state == "QUEUED"
        assert submission.current_run_id == run.id
        batch = await db.get(RejudgeBatch, int(body["batch_id"]))
        assert batch is not None and batch.status == "completed"
        assert (
            await db.execute(
                select(func.count())
                .select_from(RejudgeBatchItem)
                .where(RejudgeBatchItem.batch_id == batch.id)
            )
        ).scalar_one() == 3

    # 同键同哈希重放返回同一批次，不新增 run/outbox。
    before = await _counts()
    replay = await admin.post("/api/v1/admin/rejudge-batches", headers=headers, json=payload)
    assert replay.status_code == 200 and replay.json() == body
    assert await _counts() == before

    # 同键不同内容冲突。
    conflict_headers = await get_csrf(admin)
    conflict_headers["Idempotency-Key"] = "batch-rejudge-key"
    conflict = await admin.post(
        "/api/v1/admin/rejudge-batches",
        headers=conflict_headers,
        json={"submission_ids": [str(first)], "reason": "不同内容"},
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_CONFLICT"

    progress = await admin.get(f"/api/v1/admin/rejudge-batches/{body['batch_id']}")
    assert progress.status_code == 200 and progress.json() == body
    audit_rows = await admin.get("/api/v1/admin/audit-logs", params={"action": "rejudge.batch"})
    assert audit_rows.status_code == 200
    assert any(item["object_id"] == str(body["batch_id"]) for item in audit_rows.json()["items"])


async def test_batch_rejudge_limit_and_duplicate_validation(admin, users, monkeypatch):
    monkeypatch.setattr(ops.settings, "batch_rejudge_max_items", 2)
    headers = await get_csrf(admin)
    headers["Idempotency-Key"] = "batch-limit-key"
    too_many = await admin.post(
        "/api/v1/admin/rejudge-batches",
        headers=headers,
        json={"submission_ids": ["1", "2", "3"]},
    )
    assert too_many.status_code == 422
    duplicate_headers = await get_csrf(admin)
    duplicate_headers["Idempotency-Key"] = "batch-dup-key"
    duplicate = await admin.post(
        "/api/v1/admin/rejudge-batches",
        headers=duplicate_headers,
        json={"submission_ids": ["1", "1"]},
    )
    assert duplicate.status_code == 422


async def test_rebuild_practice_and_contest_standings(admin, users):
    practice = await write(admin, "POST", "/api/v1/admin/rankings/practice/rebuild")
    assert practice.status_code == 200, practice.text
    assert practice.json()["scope"] == "practice"

    problem = await publish_flow(admin, slug="p6-rebuild")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-5))
    await register_all(contest["id"], ["alice"])
    await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="AC", minute=1
    )
    await standings(users["alice"], contest["id"])
    rebuild = await write(
        admin, "POST", f"/api/v1/admin/contests/{contest['id']}/standings/rebuild"
    )
    assert rebuild.status_code == 200, rebuild.text
    body = rebuild.json()
    assert (body["scope"], body["contest_id"], body["entries"]) == ("contest", contest["id"], 1)
    missing = await write(admin, "POST", "/api/v1/admin/contests/999999/standings/rebuild")
    assert missing.status_code == 404

    async with session_scope() as db:
        actions = (
            (await db.execute(select(AuditLog.action).where(AuditLog.action == "rankings.rebuild")))
            .scalars()
            .all()
        )
        assert len(actions) == 2
