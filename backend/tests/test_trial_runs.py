"""Trial requests are bounded, private and absent from the submission journal."""

import time
from uuid import UUID, uuid4

from sqlalchemy import func, select

from app.core.db import session_scope
from app.core.redis_client import get_redis
from app.models import JudgeRun, OutboxEvent, ProblemVersion, Submission
from app.schemas.trial_run import TrialRunResult
from app.services import trial_runs
from app.services.trial_runs import TrialJob, TrialRecord
from app.tasks.celery_app import celery_app
from tests.conftest import write
from tests.test_admin_problems import create_problem, upload_suite
from tests.test_stats_rankings import admin, users  # noqa: F401


async def test_trial_boundary_and_no_formal_submission(admin, users, monkeypatch):  # noqa: F811
    alice, bob = users["alice"], users["bob"]
    problem = await create_problem(admin, slug="trial-sample")
    problem_id = problem["id"]
    version_id = problem["versions"][0]["id"]
    suite = await upload_suite(admin, problem_id)
    draft = await write(
        admin,
        "PATCH",
        f"/api/v1/admin/versions/{version_id}",
        json={
            "statement_md": "Add two integers.",
            "test_suite_id": suite["test_suite_id"],
            "samples": [{"input": "1 2\n", "output": "3\n"}, {"input": "3 4\n", "output": "7\n"}],
        },
    )
    assert draft.status_code == 200, draft.text
    published = await write(admin, "POST", f"/api/v1/admin/versions/{version_id}/publish")
    assert published.status_code == 200, published.text
    async with session_scope() as db:
        legacy = await db.get(ProblemVersion, int(version_id))
        assert legacy is not None
        legacy.allowed_languages = ["cpp17"]
    url = "/api/v1/problems/trial-sample/trial-runs"
    body = {"language_key": "python3", "source_code": "print(3)", "mode": "custom"}
    messages: list[tuple[str, list[str]]] = []

    def send(name: str, *, args: list[str], **options: object) -> None:
        messages.append((name, args))

    monkeypatch.setattr(celery_app, "send_task", send)
    assert (await alice.post(url, json=body)).status_code == 403
    invalid = await write(alice, "POST", url, json={**body, "custom_input": "界" * 6000})
    assert invalid.status_code == 422
    invalid = await write(alice, "POST", url, json={**body, "language_key": "other"})
    assert invalid.status_code == 422

    for invalid_sample in (
        {"mode": "samples", "sample_ordinal": 999},
        {"mode": "samples", "sample_ordinal": "1"},
        {"mode": "custom", "sample_ordinal": 1},
    ):
        invalid = await write(alice, "POST", url, json={**body, **invalid_sample})
        assert invalid.status_code == 422

    requests = [
        {**body, "mode": "samples", "sample_ordinal": 2},
        {**body, "mode": "samples"},
        *[{**body, "custom_input": ""}] * 4,
    ]
    for request in requests:
        response = await write(alice, "POST", url, json=request)
        assert response.status_code == 202, response.text
        assert response.headers["cache-control"] == "private, no-store"
        trial_id = str(UUID(response.json()["id"]))
        assert messages[-1] == ("oj.trial_run", [trial_id])
        job = TrialJob.model_validate_json(await get_redis().get(f"trial:job:{trial_id}"))
        assert job.sample_ordinal == request.get("sample_ordinal")

    result_url = f"/api/v1/trial-runs/{trial_id}"
    result = await alice.get(result_url)
    assert result.headers["cache-control"] == "private, no-store"
    assert result.json()["state"] == "QUEUED"
    assert (await bob.get(result_url)).status_code == 404
    limited = await write(alice, "POST", url, json=body)
    assert limited.status_code == 429 and int(limited.headers["retry-after"]) > 0
    assert (
        await write(
            admin, "PATCH", f"/api/v1/admin/problems/{problem_id}", json={"visibility": "private"}
        )
    ).status_code == 200
    assert (await write(bob, "POST", url, json=body)).status_code == 404
    assert len(messages) == 6

    async with session_scope() as db:
        for model in (Submission, JudgeRun, OutboxEvent):
            assert await db.scalar(select(func.count()).select_from(model)) == 0


async def test_trial_deadlines_publish_terminal_state_once():
    redis = get_redis()
    for started, expected in ((None, "等待超时"), (time.time() - 91, "执行超时")):
        id_ = uuid4()
        record = TrialRecord(
            owner_id=1,
            queued_at=time.time() - 120,
            started_at=started,
            result=TrialRunResult(
                id=id_, mode="custom", state="QUEUED" if started is None else "RUNNING"
            ),
        )
        raw = record.model_dump_json()
        await redis.set(trial_runs._result_key(id_), raw, ex=600)
        await redis.set(trial_runs._job_key(id_), "stale job", ex=60)
        expired = await trial_runs.read_trial(id_, 1)
        assert expired.state == "FAILED" and expected in (expired.message or "")
        assert await redis.get(trial_runs._job_key(id_)) is None
        record.result.state = "FINISHED"
        assert not await trial_runs._replace_record(id_, raw, record)
        assert await trial_runs.read_trial(id_, 1) == expired
        assert await redis.ttl(trial_runs._result_key(id_)) > 0
