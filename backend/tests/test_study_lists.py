"""Private membership, effective practice progress, and list lifecycle."""

from datetime import UTC, datetime

from tests.conftest import write
from tests.test_stats_rankings import admin, problems, seed_submission, users  # noqa: F401

ROOT = "/api/v1/users/me/problem-lists"


async def test_study_list_membership_and_progress(admin, problems, users, client):  # noqa: F811
    alice, bob = users["alice"], users["bob"]
    first, second = (item[0] for item in problems[:2])
    assert (await client.get(ROOT)).status_code == 401
    initial = await alice.get(ROOT)
    assert initial.headers["cache-control"] == "private, no-store"
    assert initial.json()["items"] == [
        {"id": "favorites", "name": "我的收藏", "total": 0, "solved": 0}
    ]
    star = f"{ROOT}/favorites/problems/{first}"
    assert (await alice.put(star)).status_code == 403
    assert (await write(alice, "PUT", star)).status_code == 204
    assert (await write(alice, "PUT", star)).status_code == 204
    created = await write(alice, "POST", ROOT, json={"name": "复习题", "problem_id": first})
    assert created.status_code == 201, created.text
    list_id = created.json()["id"]
    url = f"{ROOT}/{list_id}"
    assert (await bob.get(url)).status_code == 404
    assert (await write(bob, "DELETE", url)).status_code == 404
    assert (await write(alice, "POST", ROOT, json={"name": "复习题"})).status_code == 409
    assert (await write(alice, "DELETE", star)).status_code == 204
    assert (await write(alice, "DELETE", star)).status_code == 204
    members = (await alice.get(f"{ROOT}/membership/{first}")).json()["items"]
    assert [(item["id"], item["added"]) for item in members] == [
        ("favorites", False),
        (list_id, True),
    ]
    assert (await write(alice, "PUT", f"{url}/problems/{second}")).status_code == 204
    now = datetime.now(UTC)
    await seed_submission(
        username="alice", problem=problems[0], verdict="WA", submitted_at=now, superseded_by="AC"
    )
    await seed_submission(
        username="alice", problem=problems[1], verdict="AC", submitted_at=now, context="contest"
    )
    result = (await alice.get(url, params={"page": 2, "page_size": 1})).json()
    assert result["list"]["solved"] == 1
    assert result["total"] == 2
    assert result["items"][0]["practice_status"] == "solved"
    assert result["next_problem"]["id"] == second
    assert (await write(alice, "PATCH", url, json={"name": "面试复刷"})).status_code == 204
    assert (await alice.get(url)).json()["list"]["name"] == "面试复刷"
    assert (await write(alice, "DELETE", f"{ROOT}/favorites")).status_code == 409
    assert (
        await write(
            admin, "PATCH", f"/api/v1/admin/problems/{second}", json={"visibility": "private"}
        )
    ).status_code == 200
    assert (await write(alice, "PUT", f"{url}/problems/{second}")).status_code == 404
    result = (await alice.get(url)).json()
    assert result["total"] == 1 and result["next_problem"] is None
    assert (await write(alice, "DELETE", url)).status_code == 204
    assert (await alice.get(url)).status_code == 404
