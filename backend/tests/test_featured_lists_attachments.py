"""End-to-end ZIP, editor, and contest attachment boundaries."""

import base64
import io
import json
from datetime import UTC, datetime
from zipfile import ZipFile

from tests.conftest import write
from tests.test_admin_problems import IMPORT_EXAMPLE, IMPORT_URL, admin  # noqa: F401
from tests.test_contests import make_contest
from tests.test_stats_rankings import seed_submission, users  # noqa: F401

PUBLIC = "/api/v1/featured-lists"
MANAGE = "/api/v1/admin/featured-lists"
NOTE = "note.txt"


def package_for(slug, list_ids):
    data = io.BytesIO()
    with ZipFile(IMPORT_EXAMPLE) as source, ZipFile(data, "w") as archive:
        for name in source.namelist():
            payload = source.read(name)
            if name == "problem.json":
                values = json.loads(payload)
                values.update(slug=slug, featured_list_ids=list_ids)
                payload = json.dumps(values).encode()
            archive.writestr(name, payload)
    return {"file": ("featured.zip", data.getvalue(), "application/zip")}


async def test_featured_import_editor_and_contest_attachment_snapshot(admin, client, users):  # noqa: F811
    alice, bob = users["alice"], users["bob"]
    assert (await write(alice, "POST", MANAGE, json={"name": "普通用户"})).status_code == 404
    lists = []
    for name in ("入门题", "第一周"):
        result = await write(admin, "POST", MANAGE, json={"name": name})
        assert result.status_code == 201, result.text
        lists.append(result.json()["id"])
    first, second = lists
    assert (
        await write(admin, "PATCH", f"{MANAGE}/{second}", json={"name": "入门题"})
    ).status_code == 409

    invalid = await write(
        admin, "POST", IMPORT_URL, files=package_for("missing-list", [first, "9223372036854775807"])
    )
    assert invalid.status_code == 422, invalid.text
    assert invalid.json()["details"]["errors"][0]["path"] == "problem.json.featured_list_ids"
    assert (await admin.get("/api/v1/admin/problems", params={"q": "missing-list"})).json()[
        "total"
    ] == 0

    result = await write(admin, "POST", IMPORT_URL, files=package_for("curated", lists))
    assert result.status_code == 201, result.text
    response = result.json()
    problem = response["problem"]
    problem_id, version = problem["id"], problem["published_version"]["id"]
    assert problem["featured_list_ids"] == lists
    assert response["report"]["file_count"] == 6
    assert (await client.get(PUBLIC)).json()["items"] == [
        {"id": first, "name": "入门题", "total": 1},
        {"id": second, "name": "第一周", "total": 1},
    ]
    detail = await client.get(f"{PUBLIC}/{first}")
    assert detail.json()["items"][0]["practice_status"] is None
    assert detail.headers["cache-control"] == "private, no-store"
    assert (await alice.get(f"{PUBLIC}/{first}")).json()["next_problem"]["id"] == problem_id
    await seed_submission(
        username="alice",
        problem=(problem_id, version, ""),
        verdict="AC",
        submitted_at=datetime.now(UTC),
    )
    assert (await alice.get(f"{PUBLIC}/{first}")).json()["solved"] == 1

    practice_base = "/api/v1/problems/curated/attachments"
    before = await client.get(f"{practice_base}/{version}/{NOTE}")
    assert before.status_code == 200
    assert before.headers["content-disposition"].startswith("attachment;")
    assert before.headers["x-content-type-options"] == "nosniff"
    assert (
        await client.get(f"/api/v1/admin/versions/{version}/attachments/{NOTE}")
    ).status_code == 404

    private_list = await write(
        alice,
        "POST",
        "/api/v1/users/me/problem-lists",
        json={"name": "我的复习", "problem_id": problem_id},
    )
    assert private_list.status_code == 201, private_list.text
    assert (
        await bob.get(f"/api/v1/users/me/problem-lists/{private_list.json()['id']}")
    ).status_code == 404

    contest = await make_contest(admin, [(problem_id, version, "")])
    contest_base = f"/api/v1/contests/{contest['id']}/problems/A/attachments"
    assert (await client.get(f"{contest_base}/{version}/{NOTE}")).status_code == 404
    editor = f"/api/v1/admin/problems/{problem_id}/publish"
    body = {
        "base_version_id": version,
        "base_version_status": "published",
        "problem": {"visibility": "private"},
        "version": {"statement_md": "[材料](attachment:note.txt)"},
        "featured_list_ids": [second],
        "attachments": {
            "remove": [NOTE],
            "add": [
                {"filename": NOTE, "content_base64": base64.b64encode(b"new example").decode()}
            ],
        },
    }
    result = await write(admin, "POST", editor, json=body)
    assert result.status_code == 200, result.text
    updated = result.json()["version"]["id"]
    assert result.json()["problem"]["featured_list_ids"] == [second]
    assert (await admin.get(f"{contest_base}/{version}/{NOTE}")).content == before.content
    assert (await admin.get(f"{contest_base}/{updated}/{NOTE}")).status_code == 404
    assert (
        await admin.get(f"/api/v1/admin/versions/{updated}/attachments/{NOTE}")
    ).content == b"new example"
    assert (await client.get(f"{practice_base}/{updated}/{NOTE}")).status_code == 404
    assert (await client.get(f"{practice_base}/{version}/{NOTE}")).status_code == 404
    assert all(item["total"] == 0 for item in (await client.get(PUBLIC)).json()["items"])

    assert (await write(admin, "DELETE", f"{MANAGE}/{second}")).status_code == 204
    assert (await client.get(f"{PUBLIC}/{second}")).status_code == 404
    assert (await admin.get(f"/api/v1/admin/problems/{problem_id}")).json()[
        "featured_list_ids"
    ] == []
