"""SSE route checks: isolated SQL storage and simulated Redis, no service connections."""

from contextlib import asynccontextmanager
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.api import submission_stream as stream
from app.main import app


@pytest.fixture
def storage(monkeypatch):
    engine = create_engine("sqlite://")
    with Session(engine) as db:
        for ddl in (
            "CREATE TABLE submissions (id INTEGER, current_run_id INTEGER, "
            "user_id INTEGER, context TEXT)",
            "CREATE TABLE judge_runs (id INTEGER, state TEXT, generation INTEGER, "
            "attempt_token TEXT, problem_version_id INTEGER)",
            "CREATE TABLE problem_versions (id INTEGER, test_suite_id INTEGER)",
            "CREATE TABLE test_suites (id INTEGER, case_count INTEGER)",
            "CREATE TABLE judge_case_results (id INTEGER, run_id INTEGER, "
            "verdict TEXT, attempt_token TEXT)",
            "INSERT INTO submissions VALUES (11,21,1,'practice'),(12,22,1,'contest')",
            "INSERT INTO judge_runs VALUES (21,'RUNNING',2,'active',31),(22,'FINISHED',1,NULL,31)",
            "INSERT INTO problem_versions VALUES (31,41)",
            "INSERT INTO test_suites VALUES (41,3)",
            "INSERT INTO judge_case_results VALUES "
            "(1,21,'AC','active'),(2,21,'AC','old'),(3,21,'SKIPPED','active')",
        ):
            db.execute(text(ddl))

        class Adapter:
            async def execute(self, stmt):
                return db.execute(stmt)

        @asynccontextmanager
        async def session():
            yield Adapter()

        async def viewer(request, _db):
            known = {
                "author": SimpleNamespace(id=1, role="user"),
                "other": SimpleNamespace(id=2, role="user"),
                "admin": SimpleNamespace(id=3, role="admin"),
            }
            return known.get(request.cookies.get("fixture_session"))

        monkeypatch.setattr(stream, "session_factory", session)
        monkeypatch.setattr(stream, "get_optional_user", viewer)
        yield db
    engine.dispose()


def client(identity=None):
    cookies = {"fixture_session": identity} if identity else {}
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver", cookies=cookies,
    )


@pytest.mark.asyncio
async def test_other_users_and_contest_cannot_open_stream(storage):
    for identity, sid in ((None, 11), ("other", 11), ("author", 12), ("author", 99)):
        async with client(identity) as http:
            result = await http.get(f"/api/v1/submissions/{sid}/stream")
        assert result.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("identity", ["author", "admin"])
async def test_terminal_event_has_only_sanitized_fields(storage, identity):
    storage.execute(text("UPDATE judge_runs SET state='FINISHED' WHERE id=21"))
    async with client(identity) as http:
        result = await http.get("/api/v1/submissions/11/stream")
    assert result.status_code == 200
    assert result.headers["Content-Type"].startswith("text/event-stream")
    assert result.headers["Cache-Control"] == "private, no-store"
    assert result.text == (
        'event: progress\ndata: {"state":"FINISHED","generation":2,"completed":2,"total":3}\n\n'
    )


@pytest.mark.asyncio
async def test_commit_wakeup_refreshes_snapshot(storage, monkeypatch):
    class PubSub:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return None

        async def subscribe(self, channel):
            assert channel == stream.progress_channel(21)

        async def get_message(self, *, timeout):
            if timeout:
                storage.execute(text(
                    "DELETE FROM judge_case_results WHERE attempt_token='old'"
                ))
                storage.execute(text("UPDATE judge_runs SET state='FINISHED' WHERE id=21"))
                return {"data": "wake up"}
            return None

    fake_redis = SimpleNamespace(pubsub=lambda **_: PubSub())
    monkeypatch.setattr(stream, "get_redis", lambda: fake_redis)
    async with client("author") as http:
        progress = await http.get("/api/v1/submissions/11/stream")
    assert '"state":"RUNNING","generation":2,"completed":1,"total":3' in progress.text
    assert '"state":"FINISHED","generation":2,"completed":1,"total":3' in progress.text
    assert "wake up" not in progress.text
    assert not stream._open
