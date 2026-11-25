"""Trial requests are bounded, private and absent from the submission journal."""

from uuid import UUID

from sqlalchemy import func, select

from app.core.db import session_scope
from app.models import JudgeRun, OutboxEvent, Submission
from app.tasks.celery_app import celery_app
from tests.conftest import write
from tests.test_stats_rankings import admin, problems, users  # noqa: F401


async def test_trial_boundary_and_no_formal_submission(admin, problems, users, monkeypatch):  # noqa: F811
    alice, bob = users["alice"], users["bob"]
    problem_id, _, _ = problems[0]
    url = "/api/v1/problems/stats-a/trial-runs"
    body = {"language_key": "cpp17", "source_code": "int main() {}", "mode": "custom"}
    messages: list[tuple[str, list[str]]] = []

    def send(name: str, *, args: list[str], **options: object) -> None:
        messages.append((name, args))

    monkeypatch.setattr(celery_app, "send_task", send)
    assert (await alice.post(url, json=body)).status_code == 403
    invalid = await write(alice, "POST", url, json={**body, "custom_input": "界" * 6000})
    assert invalid.status_code == 422
    invalid = await write(alice, "POST", url, json={**body, "language_key": "other"})
    assert invalid.status_code == 422

    for _ in range(6):
        response = await write(alice, "POST", url, json={**body, "custom_input": ""})
        assert response.status_code == 202, response.text
        assert response.headers["cache-control"] == "private, no-store"
        trial_id = str(UUID(response.json()["id"]))
        assert messages[-1] == ("oj.trial_run", [trial_id])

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
