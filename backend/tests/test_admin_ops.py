"""P6 运维：概览、审计、评测运行查询、受限批量重判与榜单重建（A7/A7R）。"""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.core.db import session_scope
from app.core.redis_client import get_redis
from app.models import (
    AuditLog,
    JudgeRun,
    OutboxEvent,
    RejudgeBatch,
    RejudgeBatchItem,
    Submission,
    User,
)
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

MAX_BIGINT = 2**63 - 1


@pytest.fixture(autouse=True)
def relax_limits(monkeypatch):
    from app.services import submission_service

    monkeypatch.setattr(submission_service.settings, "submit_min_interval_ms", 0)
    monkeypatch.setattr(submission_service.settings, "submit_rate_per_minute", 10000)
    monkeypatch.setattr(submission_service.settings, "submit_pending_limit", 50)


async def _counts() -> tuple[int, int, int, int, int, int]:
    """提交、run、批次、批次项、outbox、审计的行数快照。"""
    async with session_scope() as db:
        values = []
        for model in (
            Submission,
            JudgeRun,
            RejudgeBatch,
            RejudgeBatchItem,
            OutboxEvent,
            AuditLog,
        ):
            values.append((await db.execute(select(func.count()).select_from(model))).scalar_one())
    return tuple(int(value) for value in values)  # type: ignore[return-value]


async def _admin_id() -> int:
    async with session_scope() as db:
        return (await db.execute(select(User.id).where(User.username == "root"))).scalar_one()


def _rate_key(actor_id: int) -> str:
    return f"rl:admin:batch-rejudge:{actor_id}"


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


# ---------- A7R.4 批量重判幂等与限流顺序 ----------


async def test_batch_replay_precedes_rate_limit(admin, users, monkeypatch):
    """限额用尽后：同键同内容仍返回原 200，异内容 409，新 key 才 429（A7R.4）。"""
    problem = await publish_flow(admin, slug="p6r-replay-limit")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-10))
    await register_all(contest["id"], ["alice"])
    submission, _ = await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="AC", minute=1
    )
    monkeypatch.setattr(ops.settings, "batch_rejudge_per_minute", 1)
    actor_id = await _admin_id()
    rate_key = _rate_key(actor_id)

    headers = await get_csrf(admin)
    headers["Idempotency-Key"] = "p6r-replay-key"
    payload = {"submission_ids": [str(submission)], "reason": "R4 回归"}
    first = await admin.post("/api/v1/admin/rejudge-batches", headers=headers, json=payload)
    assert first.status_code == 200, first.text
    assert await get_redis().get(rate_key) == "1"

    # 同键同内容：配额已用尽也不报 429，且不重复计数、不新增任何行。
    before = await _counts()
    replay = await admin.post("/api/v1/admin/rejudge-batches", headers=headers, json=payload)
    assert replay.status_code == 200, replay.text
    assert replay.json() == first.json()
    assert await _counts() == before
    assert await get_redis().get(rate_key) == "1"

    # 同键异内容：409，同样在限流之前判定。
    conflict = await admin.post(
        "/api/v1/admin/rejudge-batches",
        headers=headers,
        json={"submission_ids": [str(submission)], "reason": "不同内容"},
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_CONFLICT"
    assert await _counts() == before
    assert await get_redis().get(rate_key) == "1"

    # 新 key：429，且没有新批次、run、outbox 或审计记录。
    fresh = await get_csrf(admin)
    fresh["Idempotency-Key"] = "p6r-replay-key-new"
    limited = await admin.post(
        "/api/v1/admin/rejudge-batches",
        headers=fresh,
        json={"submission_ids": [str(submission)], "reason": "新请求"},
    )
    assert limited.status_code == 429
    assert limited.json()["code"] == "RATE_LIMITED"
    assert await _counts() == before


async def test_batch_concurrent_same_key_creates_one_batch(admin, users, monkeypatch):
    """两个并发的同键同内容请求：两次 200、同一批次，只落库一份（A7R.4）。"""
    problem = await publish_flow(admin, slug="p6r-concurrent")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-10))
    await register_all(contest["id"], ["alice"])
    submission, _ = await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="WA", minute=1
    )
    monkeypatch.setattr(ops.settings, "batch_rejudge_per_minute", 10)
    headers = await get_csrf(admin)
    headers["Idempotency-Key"] = "p6r-concurrent-key"
    payload = {"submission_ids": [str(submission)], "reason": "并发同键"}
    before = await _counts()

    url = "/api/v1/admin/rejudge-batches"
    first, second = await asyncio.gather(
        admin.post(url, headers=headers, json=payload),
        admin.post(url, headers=headers, json=payload),
    )
    assert (first.status_code, second.status_code) == (200, 200)
    assert first.json() == second.json()
    after = await _counts()
    # submissions 不变；新增 1 个 run、1 个批次、1 个批次项、1 个 outbox，
    # 审计为批次级 1 条 + 逐项 1 条。
    assert after[0] == before[0]
    assert after[1] == before[1] + 1
    assert after[2] == before[2] + 1
    assert after[3] == before[3] + 1
    assert after[4] == before[4] + 1
    assert after[5] == before[5] + 2


# ---------- A7R.5 批量提交编号边界 ----------


async def test_batch_ids_out_of_bigint_range_rejected_before_writes(admin, users, monkeypatch):
    """越界/0/负值在任何业务写入与限流计数前返回 422（A7R.5）。"""
    problem = await publish_flow(admin, slug="p6r-range")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-10))
    await register_all(contest["id"], ["alice"])
    submission, _ = await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="AC", minute=1
    )
    monkeypatch.setattr(ops.settings, "batch_rejudge_per_minute", 10)
    actor_id = await _admin_id()
    rate_key = _rate_key(actor_id)
    before = await _counts()

    url = "/api/v1/admin/rejudge-batches"
    headers = await get_csrf(admin)
    headers["Idempotency-Key"] = "p6r-range-invalid"
    for value in ("0", "-1", str(MAX_BIGINT + 1), "99999999999999999999999", "abc", "1.5"):
        response = await admin.post(url, headers=headers, json={"submission_ids": [value]})
        assert response.status_code == 422, (value, response.text)
        body = response.json()
        assert body["code"] == "VALIDATION_ERROR"
        assert body["details"]["fields"][0]["field"] == "submission_ids"

    # 合法与越界混排：整批拒绝，无部分落库、无限流消耗。
    mixed = await admin.post(
        url, headers=headers, json={"submission_ids": [str(submission), str(MAX_BIGINT + 1)]}
    )
    assert mixed.status_code == 422, mixed.text
    assert mixed.json()["code"] == "VALIDATION_ERROR"
    assert await _counts() == before
    assert await get_redis().get(rate_key) is None

    # 最大合法值本身仍按业务存在性处理（单项 NOT_FOUND），不是 422。
    max_headers = await get_csrf(admin)
    max_headers["Idempotency-Key"] = "p6r-range-max"
    max_valid = await admin.post(
        url, headers=max_headers, json={"submission_ids": [str(MAX_BIGINT)]}
    )
    assert max_valid.status_code == 200, max_valid.text
    assert max_valid.json()["items"][0]["error_code"] == "NOT_FOUND"
    assert await get_redis().get(rate_key) == "1"

    # 已存在的合法提交正常重判。
    ok_headers = await get_csrf(admin)
    ok_headers["Idempotency-Key"] = "p6r-range-ok"
    accepted = await admin.post(url, headers=ok_headers, json={"submission_ids": [str(submission)]})
    assert accepted.status_code == 200, accepted.text
    item = accepted.json()["items"][0]
    assert (item["status"], item["generation"]) == ("accepted", 2)
