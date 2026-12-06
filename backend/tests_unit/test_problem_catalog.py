"""Execute catalogue queries against an isolated in-memory database."""
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from starlette.requests import Request
from starlette.responses import Response

from app.api import problems


@pytest.fixture
def catalog():
    engine = create_engine("sqlite://")
    with Session(engine) as db:
        for ddl in (
            "CREATE TABLE problems (id INTEGER PRIMARY KEY, title TEXT, slug TEXT, "
            "difficulty TEXT, "
            "visibility TEXT, status TEXT, published_version_id INTEGER, created_by INTEGER, "
            "created_at DATETIME, updated_at DATETIME)",
            "CREATE TABLE submissions (id INTEGER PRIMARY KEY, problem_id INTEGER, "
            "user_id INTEGER, "
            "effective_run_id INTEGER, context TEXT)",
            "CREATE TABLE judge_runs (id INTEGER PRIMARY KEY, verdict TEXT)",
            "CREATE TABLE users (id INTEGER PRIMARY KEY, role TEXT, status TEXT)",
            "CREATE TABLE tags (id INTEGER PRIMARY KEY, name TEXT)",
            "CREATE TABLE problem_tags (problem_id INTEGER, tag_id INTEGER)",
            "INSERT INTO problems VALUES "
            "(1,'one','one','hard','public','published',10,NULL,NULL,NULL),"
            "(2,'two','two','easy','public','published',20,NULL,NULL,NULL),"
            "(3,'three','three','medium','public','published',30,NULL,NULL,NULL),"
            "(4,'private','private','easy','private','published',40,NULL,NULL,NULL),"
            "(5,'five','five','medium','public','published',50,NULL,NULL,NULL)",
            "INSERT INTO users VALUES (1,'user','active'),(2,'user','active'),(3,'admin','active')",
            "INSERT INTO judge_runs VALUES (1,'AC'),(2,'WA'),(3,'AC'),(4,'AC'),(5,'AC')",
            "INSERT INTO submissions VALUES (1,1,1,1,'practice'),(2,2,1,2,'practice'),"
            "(3,2,2,3,'practice'),(4,3,1,4,'contest'),(5,5,3,5,'practice')",
            "INSERT INTO tags VALUES (90,'算法')",
            "INSERT INTO problem_tags VALUES (1,90),(2,90),(4,90)",
        ):
            db.execute(text(ddl))
        db.commit()

        class Adapter:
            in_transaction = staticmethod(db.in_transaction)

            async def commit(self):
                db.commit()

            async def execute(self, stmt):
                # SQLite has a single local snapshot; SET TRANSACTION is PostgreSQL-specific.
                if str(stmt).startswith("SET TRANSACTION"):
                    return None
                return db.execute(stmt)

        yield Adapter()
    engine.dispose()


async def listing(catalog, **kwargs):
    request = Request({"type": "http", "headers": []})
    return await problems.list_problems(
        catalog, request, Response(), kwargs.pop("user", None), **kwargs
    )


@pytest.mark.asyncio
async def test_global_sort_covers_pages_and_excludes_nonpublic(catalog):
    first = await listing(catalog, sort="difficulty_asc", page_size=2)
    second = await listing(catalog, sort="difficulty_asc", page=2, page_size=2)
    assert [str(row.id) for row in first.items + second.items] == ["2", "3", "5", "1"]
    assert first.total == second.total == 4
    assert [str(row.id) for row in (await listing(catalog, sort="id_desc")).items] == [
        "5", "3", "2", "1"
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(("order", "expected"), [
    ("acceptance_desc", ["1", "2", "3", "5"]),
    ("acceptance_asc", ["2", "1", "3", "5"]),
])
async def test_acceptance_sort_effective_public_practice_only(catalog, order, expected):
    rows = (await listing(catalog, sort=order, page_size=10)).items
    assert [str(row.id) for row in rows] == expected
    totals = [1, 2, 0, 0] if order.endswith("desc") else [2, 1, 0, 0]
    assert [row.submission_count for row in rows] == totals


@pytest.mark.asyncio
async def test_random_pool_respects_tag_solved_and_visibility(catalog):
    viewer = SimpleNamespace(id=1)
    chosen = await listing(catalog, pick=True, tag=[90], user=viewer, page=8, page_size=2)
    assert (chosen.page, chosen.page_size, chosen.total) == (1, 1, 1)
    assert [str(row.id) for row in chosen.items] == ["2"]
    assert chosen.items[0].my_practice_status == "attempted"
    empty = await listing(catalog, pick=True, tag=[90], practice_status="solved", user=viewer)
    assert empty.total == 0 and empty.items == []
    public_pick = await listing(catalog, pick=True, tag=[90])
    assert public_pick.total == 2
    assert str(public_pick.items[0].id) in {"1", "2"}
