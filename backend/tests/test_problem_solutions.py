"""Public practice solution lifecycle and access rules."""

from datetime import UTC, datetime

from tests.conftest import write
from tests.test_admin_problems import audit_actions
from tests.test_stats_rankings import admin, problems, seed_submission, users  # noqa: F401

PATH = "/api/v1/problems/stats-a/solutions"
BODY = {"title": "线性解法", "body_md": "## 思路\n\n```python\nprint(3)\n```"}


async def test_solution_author_flow_and_moderation(admin, problems, users, client):  # noqa: F811
    alice, bob = users["alice"], users["bob"]
    anon = await client.get(PATH)
    assert anon.json()["items"] == [] and not anon.json()["can_write"]
    assert anon.headers["cache-control"] == "private, no-store"
    assert (await write(client, "PUT", PATH + "/me", json=BODY)).status_code == 401
    assert (await write(alice, "PUT", PATH + "/me", json=BODY)).status_code == 403

    now = datetime.now(UTC)
    await seed_submission(
        username="alice", problem=problems[0], context="contest", verdict="AC", submitted_at=now
    )
    assert (await write(alice, "PUT", PATH + "/me", json=BODY)).status_code == 403
    await seed_submission(
        username="alice", problem=problems[0], verdict="AC", superseded_by="WA", submitted_at=now
    )
    assert not (await alice.get(PATH)).json()["can_write"]
    await seed_submission(username="alice", problem=problems[0], verdict="AC", submitted_at=now)

    assert (await alice.put(PATH + "/me", json=BODY)).status_code == 403
    assert (
        await write(alice, "PUT", PATH + "/me", json={**BODY, "body_md": "  "})
    ).status_code == 422
    created = await write(alice, "PUT", PATH + "/me", json=BODY)
    assert created.status_code == 200
    solution = created.json()
    identity = solution["id"]
    assert isinstance(identity, str)
    assert solution["body_md"] == BODY["body_md"]
    assert set(solution["author"]) == {"id", "username", "nickname", "role"}
    assert solution["author"]["username"] == "alice"

    updated = await write(alice, "PUT", PATH + "/me", json={**BODY, "title": "更新题解"})
    assert updated.json()["id"] == identity
    own = (await alice.get(PATH, params={"page": 2, "page_size": 1})).json()
    assert own["total"] == 1 and own["items"] == [] and own["can_write"]
    assert own["my_solution"]["id"] == identity
    public = (await client.get(PATH)).json()
    assert public["items"][0]["title"] == "更新题解"
    assert public["my_solution"] is None and not public["can_write"]
    target = f"{PATH}/{identity}"
    assert (await write(bob, "DELETE", target)).status_code == 404
    assert (
        await write(alice, "DELETE", f"/api/v1/problems/stats-b/solutions/{identity}")
    ).status_code == 404
    assert (await write(alice, "DELETE", target)).status_code == 204

    second = await write(alice, "PUT", PATH + "/me", json=BODY)
    assert (await write(admin, "DELETE", f"{PATH}/{second.json()['id']}")).status_code == 204
    assert "problem_solution.delete" in await audit_actions()
    assert (await client.get(PATH)).json()["total"] == 0


async def test_solution_hidden_with_author_and_problem(admin, problems, users, client):  # noqa: F811
    alice = users["alice"]
    await seed_submission(
        username="alice", problem=problems[0], verdict="AC", submitted_at=datetime.now(UTC)
    )
    response = await write(alice, "PUT", PATH + "/me", json=BODY)
    assert response.status_code == 200
    author_id = response.json()["author"]["id"]
    assert (
        await write(admin, "POST", f"/api/v1/admin/users/{author_id}/disable")
    ).status_code == 200
    assert (await client.get(PATH)).json()["total"] == 0
    problem_id = problems[0][0]
    assert (
        await write(
            admin, "PATCH", f"/api/v1/admin/problems/{problem_id}", json={"visibility": "private"}
        )
    ).status_code == 200
    assert (await client.get(PATH)).status_code == 404
    assert (await write(admin, "PUT", PATH + "/me", json=BODY)).status_code == 404
