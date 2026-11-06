"""P2-R1/R2/R3 回归：文件空间隔离、跨进程存储写锁、GC 并发交错与版本不可变。

并发用例使用真实测试数据库、真实事务与文件操作，以 Event/Barrier 控制交错并设超时；
跨进程锁使用独立 Python 子进程持有 PostgreSQL 会话级 advisory lock。
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import storage
from app.core.config import get_settings
from app.core.db import session_factory, session_scope
from app.core.errors import AppError
from app.models.problem import (
    AuditLog,
    Problem,
    ProblemVersion,
)
from app.models.problem import (
    TestCase as CaseModel,
)
from app.models.problem import (
    TestSuite as SuiteModel,
)
from app.services import problem_service
from app.services.problem_service import (
    CreateVersionRequest,
    UpdateVersionRequest,
)
from tests import conftest as cf
from tests.conftest import login, write
from tests.test_admin_accounts import make_admin
from tests.test_admin_problems import create_problem, publish_flow, upload_suite
from tests.test_package_validation import BASE_MANIFEST, package, validate_package

ADMIN_PASSWORD = "admin-password-1"


@pytest_asyncio.fixture
async def admin(app):
    await make_admin()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        r = await login(c, "root", ADMIN_PASSWORD)
        assert r.status_code == 200, r.text
        yield c


def _old_mtime(path: Path, hours: int = 72) -> None:
    old = time.time() - hours * 3600
    os.utime(path, (old, old))


def _content_dir(name: str) -> Path:
    path = storage.root_dir() / "content" / name
    path.mkdir(parents=True, exist_ok=True)
    (path / "manifest.json").write_bytes(b"{}")
    _old_mtime(path)
    return path


# ---------- P2-R1 文件空间隔离 ----------


async def test_test_storage_is_isolated():
    """测试存储目录与应用业务目录解析后互不相等、互不包含，且带本轮运行标识。"""
    settings_dir = Path(get_settings().test_data_dir).resolve()
    assert settings_dir == Path(cf.TEST_DATA_DIR).resolve()
    business = Path(cf.BUSINESS_DATA_DIR).resolve()
    assert settings_dir != business
    assert business not in settings_dir.parents
    assert settings_dir not in business.parents
    marker = Path(cf.TEST_DATA_PARENT) / "run.json"
    data = json.loads(marker.read_text(encoding="utf-8"))
    assert data["purpose"] == "fastapi-oj-tests"
    assert data["run_id"] == cf.TEST_RUN_ID
    assert os.environ["OJ_TEST_RUN_ID"] == cf.TEST_RUN_ID
    assert os.environ["STORAGE_LOCK_NAMESPACE"] == f"oj-test-{cf.TEST_RUN_ID}"


async def test_business_storage_marker_survives_test_gc(tmp_path: Path):
    """另一个独立目录模拟业务标记：测试内 GC 后标记与内容摘要不变。"""
    business_marker = tmp_path / "business" / "manifest.json"
    business_marker.parent.mkdir(parents=True, exist_ok=True)
    payload = b'{"business":"keep"}'
    business_marker.write_bytes(payload)
    digest_before = business_marker.read_bytes()

    stale = _content_dir("ff" * 32)
    async with session_scope() as db:
        counts = await storage.gc_test_data(db, grace_hours=24)
    assert counts["content_removed"] >= 1
    assert not stale.exists()

    assert business_marker.read_bytes() == digest_before
    assert Path(cf.BUSINESS_DATA_DIR).resolve() != Path(cf.TEST_DATA_DIR).resolve()


async def test_subprocess_inherits_storage_space(tmp_path: Path):
    """子进程（Celery/CLI 同类）继承本轮目录与运行标识。"""
    script = (
        "import json, os, pathlib\n"
        "root = os.environ.get('TEST_DATA_DIR', '')\n"
        "run = os.environ.get('OJ_TEST_RUN_ID', '')\n"
        "marker = pathlib.Path(root).parent / 'run.json'\n"
        "print(json.dumps({'root': root, 'run': run, "
        "'marker_ok': marker.is_file()}))\n"
    )
    env = dict(os.environ)
    proc = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, env=env, timeout=60
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout.strip())
    assert data["root"] == cf.TEST_DATA_DIR
    assert data["run"] == cf.TEST_RUN_ID
    assert data["marker_ok"] is True


async def test_cleanup_rejects_foreign_marker(tmp_path: Path):
    from tests.envcheck import cleanup_test_storage

    foreign = tmp_path / "foreign"
    foreign.mkdir()
    (foreign / "run.json").write_text(
        json.dumps({"purpose": "fastapi-oj-tests", "run_id": "another-run"}), encoding="utf-8"
    )
    ok, reason = cleanup_test_storage(str(foreign), cf.TEST_RUN_ID)
    assert ok is False and "不匹配" in reason
    assert foreign.exists()


# ---------- P2-R2 存储写锁与 GC 一致性 ----------


async def test_lock_released_after_exception():
    with pytest.raises(RuntimeError):
        async with storage.storage_write_lock():
            raise RuntimeError("boom")
    async with asyncio.timeout(5):
        async with storage.storage_write_lock():
            pass


async def test_lock_is_reentrant_in_same_task():
    async with storage.storage_write_lock():
        async with storage.storage_write_lock():
            pass


def _holder_process(seconds: float) -> subprocess.Popen[str]:
    script = (
        "import os, sys, time\n"
        "import psycopg\n"
        "url = os.environ['DATABASE_URL'].replace('+psycopg', '')\n"
        "conn = psycopg.connect(url, autocommit=True)\n"
        "key = os.environ['STORAGE_LOCK_NAMESPACE']\n"
        "conn.execute('select pg_advisory_lock(hashtext(%s))', (key,))\n"
        "print('LOCKED', flush=True)\n"
        "time.sleep(float(sys.argv[1]))\n"
        "conn.execute('select pg_advisory_unlock(hashtext(%s))', (key,))\n"
        "print('RELEASED', flush=True)\n"
    )
    return subprocess.Popen(
        [sys.executable, "-c", script, str(seconds)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=dict(os.environ),
    )


async def _read_line(proc: subprocess.Popen[str], timeout: float = 30) -> str:
    return await asyncio.wait_for(asyncio.to_thread(proc.stdout.readline), timeout)


async def test_cross_process_lock_mutual_exclusion_and_release():
    """独立进程持锁时本进程等待；对方释放后可立即取得，证明锁连接已归还。"""
    proc = _holder_process(1.5)
    try:
        line = (await _read_line(proc)).strip()
        assert line == "LOCKED", line
        started = time.perf_counter()
        async with asyncio.timeout(20):
            async with storage.storage_write_lock():
                waited = time.perf_counter() - started
        assert waited >= 1.0, f"未发生互斥等待：{waited:.2f}s"
        await asyncio.to_thread(proc.wait, 20)

        started = time.perf_counter()
        async with asyncio.timeout(5):
            async with storage.storage_write_lock():
                pass
        assert time.perf_counter() - started < 1.0
    finally:
        if proc.poll() is None:
            proc.kill()


async def test_cross_process_abnormal_exit_releases_lock():
    """持锁进程被强杀后，会话结束自动释放，另一进程可重新取得。"""
    proc = _holder_process(30)
    try:
        assert (await _read_line(proc)).strip() == "LOCKED"
        proc.kill()
        await asyncio.to_thread(proc.wait, 10)
        async with asyncio.timeout(10):
            async with storage.storage_write_lock():
                pass
    finally:
        if proc.poll() is None:
            proc.kill()


async def test_gc_waits_for_upload_reuses_stale_content(admin: httpx.AsyncClient, tmp_path: Path):
    """GC 取得候选快照后上传复用超期内容：锁串行化，最终套件与文件一致。"""
    detail = await create_problem(admin, slug="gc-race")
    url = f"/api/v1/admin/problems/{detail['id']}/test-suites"

    payload = package(manifest={**BASE_MANIFEST, "name": f"race-{uuid4().hex}"})
    zip_path = tmp_path / "race.zip"
    zip_path.write_bytes(payload)
    outcome = validate_package(zip_path, tmp_path / "probe")
    content_hash = outcome["content_hash"]
    key = content_hash.removeprefix("sha256:")
    orphan_dir = _content_dir(key)

    old_dt = datetime.now(UTC) - timedelta(hours=72)
    async with session_scope() as db:
        stale = SuiteModel(
            content_hash=content_hash,
            storage_key=f"content/{key}",
            manifest={"format_version": 1},
            case_count=2,
            file_count=4,
            total_bytes=10,
            created_at=old_dt,
        )
        db.add(stale)
        await db.flush()
        stale_id = stale.id

    snapshot = asyncio.Event()
    resume = asyncio.Event()

    async def hook():
        snapshot.set()
        await asyncio.wait_for(resume.wait(), 15)

    async def run_gc() -> dict[str, int]:
        async with session_scope() as db:
            return await storage.gc_test_data(db, grace_hours=24, _snapshot_hook=hook)

    gc_task = asyncio.create_task(run_gc())
    await asyncio.wait_for(snapshot.wait(), 15)
    try:
        upload_task = asyncio.create_task(
            write(admin, "POST", url, files={"file": ("race.zip", payload, "application/zip")})
        )
        await asyncio.sleep(0.3)
        assert not upload_task.done(), "上传未被存储写锁阻塞（GC 未持有锁）"
        resume.set()
        counts = await asyncio.wait_for(gc_task, 30)
        assert counts["suites_removed"] == 1
        resp = await asyncio.wait_for(upload_task, 60)
    finally:
        resume.set()
        if not gc_task.done():
            gc_task.cancel()

    assert resp.status_code == 201, resp.text
    assert orphan_dir.exists() and (orphan_dir / "manifest.json").is_file()
    async with session_scope() as db:
        rows = (await db.execute(select(SuiteModel.id, SuiteModel.content_hash))).all()
        ids = [r[0] for r in rows]
        assert stale_id not in ids
        assert any(r[1] == content_hash for r in rows)
        cases = (await db.execute(select(func.count()).select_from(CaseModel))).scalar_one()
    assert cases == 2
    assert storage.read_test_file(f"content/{key}", "tests/001.in") == b"1 2\n"


async def test_concurrent_uploads_same_content_share_key(admin: httpx.AsyncClient):
    detail = await create_problem(admin, slug="double-upload")
    url = f"/api/v1/admin/problems/{detail['id']}/test-suites"
    payload = package(manifest={**BASE_MANIFEST, "name": f"dup-{uuid4().hex}"})
    results = await asyncio.gather(
        write(admin, "POST", url, files={"file": ("a.zip", payload, "application/zip")}),
        write(admin, "POST", url, files={"file": ("b.zip", payload, "application/zip")}),
    )
    assert [r.status_code for r in results] == [201, 201]
    ids = {r.json()["test_suite_id"] for r in results}
    assert len(ids) == 2
    async with session_scope() as db:
        keys = list(
            (
                await db.execute(
                    select(SuiteModel.storage_key).where(SuiteModel.id.in_([int(i) for i in ids]))
                )
            ).scalars()
        )
        assert len(set(keys)) == 1
        key = keys[0]
    assert (storage.root_dir() / key / "manifest.json").is_file()
    leftovers = [
        p.name for p in storage.tmp_dir().iterdir() if p.name.startswith(("upload_", "extract_"))
    ]
    assert leftovers == []


async def test_shared_content_partial_gc_keeps_referenced(tmp_path: Path):
    """多套件共享 storage_key：仅无引用的套件行被回收，内容因剩余引用保留。"""
    key = "ab" * 32
    content = _content_dir(key)
    old_dt = datetime.now(UTC) - timedelta(hours=72)
    async with session_scope() as db:
        problem = Problem(slug="shared", title="s", difficulty="easy", visibility="private")
        db.add(problem)
        await db.flush()
        keep = SuiteModel(
            content_hash="sha256:" + key,
            storage_key=f"content/{key}",
            manifest={"format_version": 1},
            case_count=1,
            file_count=1,
            total_bytes=1,
            created_at=old_dt,
        )
        drop = SuiteModel(
            content_hash="sha256:" + key,
            storage_key=f"content/{key}",
            manifest={"format_version": 1},
            case_count=1,
            file_count=1,
            total_bytes=1,
            created_at=old_dt,
        )
        db.add_all([keep, drop])
        await db.flush()
        version = ProblemVersion(
            problem_id=problem.id,
            version_no=1,
            status="published",
            statement_md="s",
            test_suite_id=keep.id,
            published_at=datetime.now(UTC),
        )
        db.add(version)
        await db.flush()
        problem.published_version_id = version.id

    async with session_scope() as db:
        counts = await storage.gc_test_data(db, grace_hours=24)
    assert counts["suites_removed"] == 1
    assert counts["content_removed"] == 0
    assert content.exists()
    async with session_scope() as db:
        rows = (await db.execute(select(SuiteModel.id))).scalars().all()
        assert len(rows) == 1


async def test_gc_commit_failure_keeps_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    key = "cd" * 32
    content = _content_dir(key)
    old_dt = datetime.now(UTC) - timedelta(hours=72)
    async with session_scope() as db:
        db.add(
            SuiteModel(
                content_hash="sha256:" + key,
                storage_key=f"content/{key}",
                manifest={"format_version": 1},
                case_count=1,
                file_count=1,
                total_bytes=1,
                created_at=old_dt,
            )
        )

    async def boom(self):
        raise RuntimeError("commit boom")

    db = session_factory()
    monkeypatch.setattr(AsyncSession, "commit", boom)
    try:
        counts = await storage.gc_test_data(db, grace_hours=24)
    finally:
        monkeypatch.undo()
        await db.rollback()
        await db.close()
    assert counts["commit_failed"] == 1 and counts["suites_removed"] == 0
    assert content.exists()
    async with session_scope() as db2:
        rows = (await db2.execute(select(func.count()).select_from(SuiteModel))).scalar_one()
    assert rows == 1

    async with session_scope() as db3:
        counts = await storage.gc_test_data(db3, grace_hours=24)
    assert counts["suites_removed"] == 1 and counts["content_removed"] >= 1
    assert not content.exists()


async def test_active_tmp_lease_protected():
    leaked = storage.tmp_dir() / f"lease_{uuid4().hex}.zip"
    leaked.write_bytes(b"zip")
    _old_mtime(leaked, hours=72)
    async with storage.tmp_lease(leaked):
        async with session_scope() as db:
            counts = await storage.gc_test_data(db, grace_hours=0)
        assert counts["tmp_removed"] == 0
        assert leaked.exists()
    async with session_scope() as db:
        counts = await storage.gc_test_data(db, grace_hours=0)
    assert counts["tmp_removed"] >= 1
    assert not leaked.exists()


_LEASE_SCRIPT = """
import asyncio, sys
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
from pathlib import Path
from app import storage

async def main():
    path = Path(sys.argv[1])
    async with storage.tmp_lease(path):
        print("LOCKED", flush=True)
        await asyncio.sleep(float(sys.argv[2]))

asyncio.run(main())
"""


def _lease_holder(path: Path, seconds: float) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [sys.executable, "-c", _LEASE_SCRIPT, str(path), str(seconds)],
        cwd=cf.BACKEND_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=dict(os.environ),
    )


async def _gc_counts() -> dict[str, int]:
    async with session_scope() as db:
        return await storage.gc_test_data(db, grace_hours=0)


async def test_cross_process_tmp_lease_blocks_gc():
    """进程 A 持租约，进程 B（本测试）以 grace_hours=0 执行 GC：活动文件保留；
    对方正常结束后按回收规则清理。"""
    leaked = storage.tmp_dir() / f"xproc_{uuid4().hex}.zip"
    leaked.write_bytes(b"zip")
    _old_mtime(leaked, hours=72)
    proc = _lease_holder(leaked, 3)
    try:
        assert (await _read_line(proc)).strip() == "LOCKED"
        counts = await asyncio.wait_for(_gc_counts(), 30)
        assert counts["tmp_removed"] == 0, counts
        assert leaked.exists()
        await asyncio.to_thread(proc.wait, 20)  # 正常退出，会话级锁释放
        counts = await asyncio.wait_for(_gc_counts(), 30)
        assert counts["tmp_removed"] >= 1, counts
        assert not leaked.exists()
    finally:
        if proc.poll() is None:
            proc.kill()
            await asyncio.to_thread(proc.wait, 10)


async def test_cross_process_tmp_lease_abnormal_exit_cleanup():
    """持租约进程被强杀（异常退出）后锁随会话释放，GC 可正常回收。"""
    leaked = storage.tmp_dir() / f"xproc_kill_{uuid4().hex}.zip"
    leaked.write_bytes(b"zip")
    _old_mtime(leaked, hours=72)
    proc = _lease_holder(leaked, 30)
    try:
        assert (await _read_line(proc)).strip() == "LOCKED"
        counts = await asyncio.wait_for(_gc_counts(), 30)
        assert counts["tmp_removed"] == 0, counts
        assert leaked.exists()
        proc.kill()
        await asyncio.to_thread(proc.wait, 10)
        counts = await asyncio.wait_for(_gc_counts(), 30)
        assert counts["tmp_removed"] >= 1, counts
        assert not leaked.exists()
    finally:
        if proc.poll() is None:
            proc.kill()
            await asyncio.to_thread(proc.wait, 10)


# ---------- P2-R3 版本不可变 ----------


async def test_late_patch_after_publish_returns_409(admin: httpx.AsyncClient):
    """PATCH 已读取 draft、发布先提交：迟到编辑必须 409，发布内容保持提交值。"""
    detail = await create_problem(admin, slug="late-patch")
    version_id = int(detail["versions"][0]["id"])
    uploaded = await upload_suite(admin, detail["id"])
    r = await write(
        admin,
        "PATCH",
        f"/api/v1/admin/versions/{version_id}",
        json={"statement_md": "发布前的题面", "test_suite_id": int(uploaded["test_suite_id"])},
    )
    assert r.status_code == 200

    async with session_factory() as stale_session:
        stale = await stale_session.get(ProblemVersion, version_id)
        assert stale is not None and stale.status == "draft"
        r = await write(admin, "POST", f"/api/v1/admin/versions/{version_id}/publish")
        assert r.status_code == 200, r.text
        # 复用已读取的旧对象（identity map 中 status 仍是 draft）
        with pytest.raises(AppError) as excinfo:
            await problem_service.patch_version(
                stale_session,
                version=stale,
                body=UpdateVersionRequest(statement_md="迟到编辑"),
                actor_id=None,
                request_id="test.late-patch",
            )
        await stale_session.rollback()
    err = excinfo.value
    assert err.status_code == 409 and err.code == "VERSION_NOT_DRAFT"

    async with session_scope() as db:
        current = await db.get(ProblemVersion, version_id)
        assert current is not None and current.statement_md == "发布前的题面"


async def test_publish_uses_edited_content(admin: httpx.AsyncClient):
    detail = await create_problem(admin, slug="edit-first")
    version_id = int(detail["versions"][0]["id"])
    uploaded = await upload_suite(admin, detail["id"])
    edited = "## 编辑后的题面\n\n`a < b` 与 `#include <iostream>`"
    r = await write(
        admin,
        "PATCH",
        f"/api/v1/admin/versions/{version_id}",
        json={"statement_md": edited, "test_suite_id": int(uploaded["test_suite_id"])},
    )
    assert r.status_code == 200
    r = await write(admin, "POST", f"/api/v1/admin/versions/{version_id}/publish")
    assert r.status_code == 200, r.text
    assert r.json()["statement_md"] == edited


async def test_concurrent_create_version_exactly_one(admin: httpx.AsyncClient):
    detail, _, _ = await publish_flow(admin, slug="draft-race")
    problem_id = int(detail)

    async def attempt() -> str:
        async with session_factory() as db:
            async with storage.storage_write_lock():
                problem = await db.get(Problem, problem_id)
                assert problem is not None
                try:
                    await problem_service.create_version(
                        db,
                        problem=problem,
                        body=CreateVersionRequest(change_note="并发"),
                        actor_id=None,
                        request_id="test.race",
                    )
                    await db.commit()
                    return "ok"
                except AppError as exc:
                    await db.rollback()
                    return exc.code

    results = await asyncio.gather(attempt(), attempt())
    assert sorted(results) == ["DRAFT_ALREADY_EXISTS", "ok"]


async def test_concurrent_publish_exactly_one(admin: httpx.AsyncClient):
    detail = await create_problem(admin, slug="publish-race")
    version_id = int(detail["versions"][0]["id"])
    uploaded = await upload_suite(admin, detail["id"])
    r = await write(
        admin,
        "PATCH",
        f"/api/v1/admin/versions/{version_id}",
        json={"statement_md": "并发发布", "test_suite_id": int(uploaded["test_suite_id"])},
    )
    assert r.status_code == 200

    async def attempt() -> str:
        async with session_factory() as db:
            async with storage.storage_write_lock():
                version = await db.get(ProblemVersion, version_id)
                assert version is not None
                try:
                    await problem_service.publish_version(
                        db, version=version, actor_id=None, request_id="test.publish-race"
                    )
                    await db.commit()
                    return "ok"
                except AppError as exc:
                    await db.rollback()
                    return exc.code

    results = await asyncio.gather(attempt(), attempt())
    assert sorted(results) == ["VERSION_NOT_DRAFT", "ok"]
    async with session_scope() as db:
        problem = await db.get(Problem, detail["id"])
        assert problem is not None and problem.published_version_id == version_id
        publishes = (
            await db.execute(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.action == "version.publish")
            )
        ).scalar_one()
    assert publishes == 1


async def test_publish_after_suite_cleared_fails_validation(admin: httpx.AsyncClient):
    detail = await create_problem(admin, slug="clear-suite")
    version_id = int(detail["versions"][0]["id"])
    uploaded = await upload_suite(admin, detail["id"])
    await write(
        admin,
        "PATCH",
        f"/api/v1/admin/versions/{version_id}",
        json={"statement_md": "题面", "test_suite_id": int(uploaded["test_suite_id"])},
    )
    r = await write(
        admin, "PATCH", f"/api/v1/admin/versions/{version_id}", json={"test_suite_id": None}
    )
    assert r.status_code == 200
    r = await write(admin, "POST", f"/api/v1/admin/versions/{version_id}/publish")
    assert r.status_code == 422
    assert [e["code"] for e in r.json()["details"]["errors"]] == ["TEST_SUITE_REQUIRED"]
