"""P6-R 备份与恢复：真实脚本、真实 PostgreSQL 与隔离文件卷（A7R.1–A7R.3）。

这些用例直接调用 ``deploy/backup/*.sh``，通过独立进程验证：快照一致性、逐文件
校验、与 GC 的互斥、坏备份在目标落地前失败、同一目标安全重试、--force 覆盖，
以及连接失败时的凭据脱敏。需要 PostgreSQL 客户端工具（``pg_dump`` 等）。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import time
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from app.backup.create import prune_backups
from app.backup.pg import PgTarget
from app.backup.restore import DIR_MARKER, _dir_object_identity, _identity_matches
from app.core.db import session_scope
from app.models import Contest, Submission
from app.models import TestCase as CaseModel
from app.models import TestSuite as SuiteModel
from app.services import contest_standings
from tests.conftest import write
from tests.test_admin_problems import create_problem, publish_flow
from tests.test_contests import admin, make_contest, register_all, seed_contest_submission, users
from tests.test_package_validation import package

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
BACKUP_SH = REPO_ROOT / "deploy" / "backup" / "backup.sh"
RESTORE_SH = REPO_ROOT / "deploy" / "backup" / "restore.sh"
STATEMENT = "## 题目描述\n\n输出 A+B。\n"


def _resolve_bash() -> str:
    """优先使用 Git Bash：Windows 的 System32\bash.exe 会转发到 WSL。"""
    if os.name == "nt":
        git = shutil.which("git")
        if git:
            root = Path(git).resolve().parents[1]
            for candidate in (root / "bin" / "bash.exe", root / "usr" / "bin" / "bash.exe"):
                if candidate.is_file():
                    return str(candidate)
    return shutil.which("bash") or "bash"


BASH = _resolve_bash()


def _prepare_pg_tools() -> bool:
    extra = os.environ.get("OJ_PG_BIN")
    if extra:
        os.environ["PATH"] = extra + os.pathsep + os.environ["PATH"]
    return all(shutil.which(name) for name in ("pg_dump", "pg_restore", "psql", "pg_isready"))


PG_TOOLS = _prepare_pg_tools()
pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        not PG_TOOLS, reason="需要 PostgreSQL 客户端工具（pg_dump/pg_restore/psql）"
    ),
]


# ---------- 环境与命令 ----------


def script_env(**overrides: str) -> dict[str, str]:
    """备份/恢复子进程环境：沿用测试目标，清掉可能泄漏的故障注入变量。"""
    env = dict(os.environ)
    for key in ("BACKUP_STAMP", "OJ_BACKUP_FAULT_STAGE", "OJ_BACKUP_TEST_SYNC_DIR"):
        env.pop(key, None)
    env.update(
        {
            "APP_ENV": "test",
            "DATABASE_URL": os.environ["DATABASE_URL"],
            "TEST_DATA_DIR": os.environ["TEST_DATA_DIR"],
            "STORAGE_LOCK_NAMESPACE": os.environ["STORAGE_LOCK_NAMESPACE"],
            "PYTHON_BIN": sys.executable,
            "BACKUP_RETENTION_DAYS": "0",
        }
    )
    env.update(overrides)
    return env


async def run_script(
    script: Path, env: dict[str, str], *args: str, timeout: int = 300
) -> subprocess.CompletedProcess[str]:
    return await asyncio.to_thread(
        subprocess.run,
        [BASH, str(script), *args],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


async def run_module(
    args: list[str], env: dict[str, str], *, timeout: int = 300
) -> subprocess.CompletedProcess[str]:
    return await asyncio.to_thread(
        subprocess.run,
        [sys.executable, *args],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


async def wait_for(path: Path, timeout: float = 60.0) -> None:
    deadline = time.monotonic() + timeout
    while not path.exists():
        if time.monotonic() > deadline:
            raise AssertionError(f"等待超时：{path}")
        await asyncio.sleep(0.05)


def backup_dirs(root: Path) -> list[Path]:
    return sorted(p for p in root.iterdir() if p.is_dir() and p.name[:1].isdigit())


async def create_backup(root: Path, stamp: str, **overrides: str):
    env = script_env(BACKUP_ROOT=str(root), BACKUP_STAMP=stamp, **overrides)
    return await run_script(BACKUP_SH, env)


# ---------- 数据事实 ----------


async def db_counts() -> dict[str, int]:
    names = (
        ("users", "users"),
        ("problems", "problems"),
        ("problem_versions", "problem_versions"),
        ("submissions", "submissions"),
        ("contests", "contests"),
        ("test_suites", "test_suites"),
        ("test_cases", "test_cases"),
    )
    async with session_scope() as db:
        return {
            key: int((await db.execute(text(f"select count(*) from {table}"))).scalar_one())
            for key, table in names
        }


async def case_facts() -> list[dict[str, object]]:
    async with session_scope() as db:
        rows = (
            await db.execute(
                select(CaseModel, SuiteModel)
                .join(SuiteModel, SuiteModel.id == CaseModel.test_suite_id)
                .order_by(SuiteModel.id, CaseModel.ordinal)
            )
        ).all()
    return [
        {
            "storage_key": suite.storage_key,
            "case_key": case.case_key,
            "input_key": case.input_key,
            "answer_key": case.answer_key,
            "input_bytes": case.input_bytes,
            "answer_bytes": case.answer_bytes,
            "input_sha256": case.input_sha256,
            "answer_sha256": case.answer_sha256,
        }
        for case, suite in rows
    ]


def expected_files(facts: list[dict[str, object]], test_root: Path) -> dict[tuple, tuple[int, str]]:
    """按数据库事实计算每个测试点文件在私有卷中的 (字节, sha256)。"""
    expected: dict[tuple, tuple[int, str]] = {}
    for item in facts:
        suite_dir = test_root / str(item["storage_key"])
        for kind, key_field, bytes_field, sha_field in (
            ("input", "input_key", "input_bytes", "input_sha256"),
            ("answer", "answer_key", "answer_bytes", "answer_sha256"),
        ):
            relative = str(item[key_field])
            path = suite_dir / relative
            assert path.is_file(), f"测试数据缺失：{path}"
            assert path.stat().st_size == int(item[bytes_field])
            assert sha256_file(path) == str(item[sha_field])
            expected[(str(item["storage_key"]), str(item["case_key"]), kind, relative)] = (
                path.stat().st_size,
                sha256_file(path),
            )
    return expected


async def publish_with_empty_answer(admin) -> str:
    """上传一个含合法零字节答案的测试包并发布。"""
    detail = await create_problem(admin, slug=f"p6r-empty-{uuid4().hex[:6]}")
    problem_id = detail["id"]
    version_id = detail["versions"][0]["id"]
    response = await write(
        admin,
        "POST",
        f"/api/v1/admin/problems/{problem_id}/test-suites",
        files={"file": ("pkg.zip", package(files={"tests/002.out": b""}), "application/zip")},
    )
    assert response.status_code == 201, response.text
    suite_id = int(response.json()["test_suite_id"])
    patched = await write(
        admin,
        "PATCH",
        f"/api/v1/admin/versions/{version_id}",
        json={"statement_md": STATEMENT, "test_suite_id": suite_id},
    )
    assert patched.status_code == 200, patched.text
    published = await write(admin, "POST", f"/api/v1/admin/versions/{version_id}/publish")
    assert published.status_code == 200, published.text
    return problem_id


@pytest_asyncio.fixture
async def target_database():
    """按需创建独立空库，测试结束后强制删除。"""
    base = make_url(os.environ["TEST_DATABASE_URL"])
    created: list[str] = []

    async def factory(suffix: str = "t") -> tuple[str, str]:
        name = f"oj_test_p6r_{suffix}_{uuid4().hex[:8]}"
        engine = create_async_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
        try:
            async with engine.connect() as conn:
                await conn.execute(text(f'CREATE DATABASE "{name}"'))
        finally:
            await engine.dispose()
        created.append(name)
        return name, base.set(database=name).render_as_string(hide_password=False)

    yield factory

    for name in created:
        engine = create_async_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
        try:
            async with engine.connect() as conn:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        finally:
            await engine.dispose()


# ---------- 坏备份构造 ----------


def craft_bad_backup(source: Path, target: Path, mode: str, test_root: Path) -> None:
    """从正常备份派生坏备份，并保持 manifest 中归档 SHA256 自洽。"""
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target)
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    archive = target / "testdata.tar.gz"

    if mode == "missing-files":
        with tarfile.open(archive, "w:gz") as tar:
            for key in sorted({item["storage_key"] for item in manifest["testdata"]["files"]}):
                for name in (f"testdata/{key}", f"testdata/{key}/tests"):
                    info = tarfile.TarInfo(name)
                    info.type = tarfile.DIRTYPE
                    info.mode = 0o755
                    tar.addfile(info)
                tar.add(
                    str(test_root / key / "manifest.json"),
                    arcname=f"testdata/{key}/manifest.json",
                )
    elif mode == "truncated":
        raw = archive.read_bytes()
        archive.write_bytes(raw[: len(raw) // 2])
    elif mode == "hash-mismatch":
        work = target / "unpack"
        work.mkdir()
        with tarfile.open(archive, "r:gz") as tar:
            tar.extractall(work, filter="data")
        next(work.rglob("001.in")).write_bytes(b"tampered")
        with tarfile.open(archive, "w:gz") as tar:
            for path in sorted(work.rglob("*")):
                tar.add(path, arcname=path.relative_to(work).as_posix(), recursive=False)
        shutil.rmtree(work)
    else:  # pragma: no cover - 防御性分支
        raise AssertionError(mode)

    manifest["files"]["testdata.tar.gz"] = {
        "sha256": sha256_file(archive),
        "bytes": archive.stat().st_size,
    }
    (target / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


# ---------- A7R.1 备份 ----------


async def test_backup_uses_one_snapshot_and_verifies_each_file(admin, users, tmp_path):
    problem = await publish_flow(admin, slug="p6r-snapshot")
    await publish_with_empty_answer(admin)
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-10))
    await register_all(contest["id"], ["alice"])
    await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="AC", minute=1
    )
    counts = await db_counts()
    facts = await case_facts()

    root = tmp_path / "backups"
    result = await create_backup(root, "20260101T000000Z")
    assert result.returncode == 0, result.stdout + result.stderr

    directories = backup_dirs(root)
    assert [p.name for p in directories] == ["20260101T000000Z"]
    backup = directories[0]
    manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["format_version"] == 2
    assert manifest["snapshot"]["method"] == "pg_export_snapshot"
    assert manifest["snapshot"]["read_only"] is True
    assert manifest["counts"] == counts
    assert manifest["testdata"]["suites"] == counts["test_suites"]
    assert manifest["testdata"]["case_count"] == counts["test_cases"]

    # 清单、快照与文件三方一致（含零字节答案）
    test_root = Path(os.environ["TEST_DATA_DIR"]).resolve()
    expected = expected_files(facts, test_root)
    declared = {
        (item["storage_key"], item["case_key"], item["kind"], item["path"]): (
            int(item["bytes"]),
            str(item["sha256"]),
        )
        for item in manifest["testdata"]["files"]
    }
    assert declared == expected
    zero_byte = [value for value in expected.values() if value[0] == 0]
    assert zero_byte, "测试包应包含一个零字节答案"

    # 归档逐成员核对：集合、字节数与 SHA256
    with tarfile.open(backup / "testdata.tar.gz", "r:gz") as tar:
        members = {m.name: m for m in tar.getmembers() if m.isfile()}
        for item in manifest["testdata"]["files"]:
            name = f"testdata/{item['storage_key']}/{item['path']}"
            assert name in members, name
            handle = tar.extractfile(members[name])
            assert handle is not None
            payload = handle.read()
            assert len(payload) == item["bytes"]
            assert hashlib.sha256(payload).hexdigest() == item["sha256"]
        assert len(members) >= len(expected)

    # 清单不含凭据，只有安全目标标识
    raw_manifest = (backup / "manifest.json").read_text(encoding="utf-8")
    assert "oj:oj@" not in raw_manifest
    assert "database_url" not in raw_manifest
    assert manifest["target"]["database"] == os.environ["TEST_DATABASE_URL"].rsplit("/", 1)[-1]


async def test_backup_fails_on_missing_case_file_and_keeps_previous(admin, users, tmp_path):
    await publish_flow(admin, slug="p6r-missing")
    root = tmp_path / "backups"
    first = await create_backup(root, "20260101T000000Z")
    assert first.returncode == 0, first.stdout + first.stderr

    facts = await case_facts()
    test_root = Path(os.environ["TEST_DATA_DIR"]).resolve()
    victim = test_root / str(facts[0]["storage_key"]) / str(facts[0]["input_key"])
    payload = victim.read_bytes()
    victim.unlink()
    try:
        second = await create_backup(root, "20260101T000001Z")
        assert second.returncode != 0
        assert "stage=verify" in second.stderr
        assert "测试点文件缺失" in second.stderr
        assert not (root / "20260101T000001Z").exists()
        assert any(p.name.startswith(".incomplete-") for p in root.iterdir())
    finally:
        victim.write_bytes(payload)

    # 历史完成目录不受影响，产物校验仍通过
    manifest = json.loads((root / "20260101T000000Z" / "manifest.json").read_text(encoding="utf-8"))
    for name, meta in manifest["files"].items():
        path = root / "20260101T000000Z" / name
        assert path.stat().st_size == meta["bytes"]
        assert sha256_file(path) == meta["sha256"]


async def test_backup_blocks_gc_until_archive_is_published(admin, users, tmp_path):
    await publish_flow(admin, slug="p6r-gc-lock")
    # 一个未发布的测试集：GC 会删除其行与内容目录
    detail = await create_problem(admin, slug=f"p6r-orphan-{uuid4().hex[:6]}")
    uploaded = await write(
        admin,
        "POST",
        f"/api/v1/admin/problems/{detail['id']}/test-suites",
        files={
            "file": (
                "pkg.zip",
                package(files={"tests/001.in": b"3 4\n"}),
                "application/zip",
            )
        },
    )
    assert uploaded.status_code == 201, uploaded.text
    orphan_suite = int(uploaded.json()["test_suite_id"])
    async with session_scope() as db:
        suite = await db.get(SuiteModel, orphan_suite)
        assert suite is not None
        storage_key = suite.storage_key
        await db.execute(
            text("update test_suites set created_at = now() - interval '2 days' where id = :id"),
            {"id": orphan_suite},
        )
    test_root = Path(os.environ["TEST_DATA_DIR"]).resolve()
    old = time.time() - 2 * 86400
    os.utime(test_root / storage_key, (old, old))

    sync = tmp_path / "sync"
    sync.mkdir()
    root = tmp_path / "backups"
    env = script_env(
        BACKUP_ROOT=str(root),
        BACKUP_STAMP="20260101T000010Z",
        OJ_BACKUP_TEST_SYNC_DIR=str(sync),
    )
    backup_task = asyncio.create_task(run_script(BACKUP_SH, env, timeout=180))
    await wait_for(sync / "lock_acquired.ready")

    gc_task = asyncio.create_task(
        run_module(
            ["-m", "app.cli", "gc-test-data", "--grace-hours", "0"], script_env(), timeout=180
        )
    )
    await asyncio.sleep(1.5)
    assert not gc_task.done(), "GC 未被存储写锁阻塞"
    assert not backup_task.done()

    (sync / "lock_acquired.go").write_text("1", encoding="utf-8")
    (sync / "archive_verified.go").write_text("1", encoding="utf-8")
    backup_result = await backup_task
    gc_result = await gc_task
    assert backup_result.returncode == 0, backup_result.stdout + backup_result.stderr
    assert gc_result.returncode == 0, gc_result.stdout + gc_result.stderr
    assert "suites=1" in gc_result.stdout, gc_result.stdout
    assert "content=1" in gc_result.stdout, gc_result.stdout

    # 备份归档包含锁释放前仍存在的整套内容，GC 之后仍可完整读取
    manifest = json.loads((root / "20260101T000010Z" / "manifest.json").read_text(encoding="utf-8"))
    keys = {item["storage_key"] for item in manifest["testdata"]["files"]}
    assert storage_key in keys
    async with session_scope() as db:
        remaining = (
            await db.execute(
                select(func.count()).select_from(SuiteModel).where(SuiteModel.id == orphan_suite)
            )
        ).scalar_one()
    assert remaining == 0
    assert not (test_root / storage_key).exists()


# ---------- A7R.2 恢复 ----------


async def _prepared_backup(admin, users, tmp_path) -> tuple[Path, dict[str, int], list[dict]]:
    problem = await publish_flow(admin, slug=f"p6r-restore-{uuid4().hex[:6]}")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-10))
    await register_all(contest["id"], ["alice"])
    await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="AC", minute=2
    )
    counts = await db_counts()
    facts = await case_facts()
    root = tmp_path / "backups"
    result = await create_backup(root, "20260101T000020Z")
    assert result.returncode == 0, result.stdout + result.stderr
    return root / "20260101T000020Z", counts, facts


async def _target_state(name: str) -> int:
    url = make_url(os.environ["TEST_DATABASE_URL"]).set(database=name)
    engine = create_async_engine(url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            tables = (
                await conn.execute(
                    text(
                        "select count(*) from information_schema.tables where table_schema='public'"
                    )
                )
            ).scalar_one()
    finally:
        await engine.dispose()
    return int(tables)


async def _restore(backup: Path, db_url: str, target_dir: Path, *args: str, **overrides: str):
    env = script_env(
        BACKUP_DIR=str(backup),
        TARGET_DATABASE_URL=db_url,
        TARGET_TEST_DATA_DIR=str(target_dir),
        **overrides,
    )
    return await run_script(RESTORE_SH, env, *args, timeout=300)


async def test_restore_processes_exclude_same_database_or_directory(
    admin, users, tmp_path, target_database
):
    backup, counts, facts = await _prepared_backup(admin, users, tmp_path)
    db_name, url = await target_database("lock")
    other_db_name, other_url = await target_database("other")
    directory = tmp_path / "out"
    other_directory = tmp_path / "other-out"
    sync = tmp_path / "sync"
    first = asyncio.create_task(
        _restore(
            backup,
            url,
            directory,
            OJ_BACKUP_TEST_SYNC_DIR=str(sync),
            OJ_BACKUP_FAULT_STAGE="after_database_commit",
        )
    )
    try:
        await wait_for(sync / "restore_locks_acquired.ready")
        same_db = await _restore(backup, url, other_directory, "--force")
        assert same_db.returncode == 1 and "目标数据库已有恢复正在进行" in same_db.stderr
        same_directory = await _restore(backup, other_url, directory, "--force")
        assert same_directory.returncode == 1
        assert "目标测试数据目录已有恢复正在进行" in same_directory.stderr
        assert await _target_state(db_name) == await _target_state(other_db_name) == 0
        for path in (directory, other_directory):
            assert not path.exists()
            assert not path.with_name(path.name + ".restore-state.json").exists()
        independent = await _restore(backup, other_url, other_directory)
        assert independent.returncode == 0, independent.stderr
    finally:
        sync.mkdir(exist_ok=True)
        (sync / "restore_locks_acquired.go").touch()
        failed = await first
    assert failed.returncode == 1 and "stage=after_database_commit" in failed.stderr
    marker = await _marker_row(url)

    resumed = await _restore(backup, url, directory)
    assert resumed.returncode == 0, resumed.stderr
    assert "resumed from stage=database_restored" in resumed.stdout
    assert marker is not None and marker == await _marker_row(url)
    await _assert_restored(url, directory, counts, facts)


async def test_restore_rejects_missing_case_files_then_retry_succeeds(
    admin, users, tmp_path, target_database
):
    backup, counts, facts = await _prepared_backup(admin, users, tmp_path)
    bad = tmp_path / "bad-missing"
    craft_bad_backup(backup, bad, "missing-files", Path(os.environ["TEST_DATA_DIR"]).resolve())
    name, url = await target_database("missing")
    target_dir = tmp_path / "target-missing" / "testdata"

    failed = await _restore(bad, url, target_dir)
    assert failed.returncode != 0
    assert "stage=verify" in failed.stderr
    assert not target_dir.exists()
    tables = await _target_state(name)
    assert tables == 0

    retried = await _restore(backup, url, target_dir)
    assert retried.returncode == 0, retried.stdout + retried.stderr
    await _assert_restored(url, target_dir, counts, facts)
    state = json.loads((target_dir.parent / f"{target_dir.name}.restore-state.json").read_text())
    assert state["stage"] == "complete"


async def test_restore_rejects_unpackable_archive_before_target(
    admin, users, tmp_path, target_database
):
    backup, _, _ = await _prepared_backup(admin, users, tmp_path)
    bad = tmp_path / "bad-truncated"
    craft_bad_backup(backup, bad, "truncated", Path(os.environ["TEST_DATA_DIR"]).resolve())
    name, url = await target_database("trunc")
    target_dir = tmp_path / "target-trunc" / "testdata"

    failed = await _restore(bad, url, target_dir)
    assert failed.returncode != 0
    assert "stage=extract" in failed.stderr
    tables = await _target_state(name)
    assert tables == 0
    assert not target_dir.exists()

    retried = await _restore(backup, url, target_dir)
    assert retried.returncode == 0, retried.stdout + retried.stderr


async def test_restore_rejects_file_hash_mismatch_before_target(
    admin, users, tmp_path, target_database
):
    backup, _, _ = await _prepared_backup(admin, users, tmp_path)
    bad = tmp_path / "bad-hash"
    craft_bad_backup(backup, bad, "hash-mismatch", Path(os.environ["TEST_DATA_DIR"]).resolve())
    name, url = await target_database("hash")
    target_dir = tmp_path / "target-hash" / "testdata"

    failed = await _restore(bad, url, target_dir)
    assert failed.returncode != 0
    assert "stage=verify" in failed.stderr
    assert "字节数不符" in failed.stderr or "SHA256 不符" in failed.stderr
    tables = await _target_state(name)
    assert tables == 0
    assert not target_dir.exists()


async def test_restore_resumes_after_database_and_publish_failures(
    admin, users, tmp_path, target_database
):
    backup, counts, facts = await _prepared_backup(admin, users, tmp_path)

    # 1) 恢复前失败：目标库保持空，可按正常路径重试
    name, url = await target_database("db-fail")
    target_dir = tmp_path / "target-db-fail" / "testdata"
    failed = await _restore(backup, url, target_dir, OJ_BACKUP_FAULT_STAGE="database")
    assert failed.returncode != 0 and "stage=database" in failed.stderr
    tables = await _target_state(name)
    assert tables == 0
    ok = await _restore(backup, url, target_dir)
    assert ok.returncode == 0, ok.stdout + ok.stderr

    # 2) 数据库已恢复、文件未发布：同一目标直接续跑
    name, url = await target_database("resume-db")
    target_dir = tmp_path / "target-resume-db" / "testdata"
    failed = await _restore(backup, url, target_dir, OJ_BACKUP_FAULT_STAGE="database_restored")
    assert failed.returncode != 0 and "stage=database_restored" in failed.stderr
    tables = await _target_state(name)
    assert tables > 0
    assert not target_dir.exists()
    resumed = await _restore(backup, url, target_dir)
    assert resumed.returncode == 0, resumed.stdout + resumed.stderr
    assert "resumed from stage=database_restored" in resumed.stdout
    await _assert_restored(url, target_dir, counts, facts)

    # 3) 文件发布阶段失败：续跑跳过数据库恢复
    name, url = await target_database("resume-publish")
    target_dir = tmp_path / "target-resume-publish" / "testdata"
    failed = await _restore(backup, url, target_dir, OJ_BACKUP_FAULT_STAGE="publish")
    assert failed.returncode != 0 and "stage=publish" in failed.stderr
    assert not target_dir.exists()
    resumed = await _restore(backup, url, target_dir)
    assert resumed.returncode == 0, resumed.stdout + resumed.stderr
    assert "resumed from stage=database_restored" in resumed.stdout
    await _assert_restored(url, target_dir, counts, facts)


async def test_restore_completed_target_requires_force(admin, users, tmp_path, target_database):
    backup, counts, facts = await _prepared_backup(admin, users, tmp_path)
    name, url = await target_database("force")
    target_dir = tmp_path / "target-force" / "testdata"
    first = await _restore(backup, url, target_dir)
    assert first.returncode == 0, first.stdout + first.stderr

    again = await _restore(backup, url, target_dir)
    assert again.returncode != 0
    assert "已完成同一备份的恢复" in again.stderr

    forced = await _restore(backup, url, target_dir, "--force")
    assert forced.returncode == 0, forced.stdout + forced.stderr
    renamed = [p for p in target_dir.parent.iterdir() if ".replaced-" in p.name]
    assert renamed, "覆盖时应保留原测试数据目录"
    await _assert_restored(url, target_dir, counts, facts)


async def test_restore_rebuilds_cache_and_rejudges(admin, users, tmp_path, target_database):
    backup, _, _ = await _prepared_backup(admin, users, tmp_path)
    async with session_scope() as db:
        contest = (await db.execute(select(Contest).order_by(Contest.id))).scalars().first()
        submission = (
            (await db.execute(select(Submission).order_by(Submission.id))).scalars().first()
        )
        assert contest is not None and submission is not None
        source_entries = (await contest_standings.compute_entries(db, contest))["entries"]
        source_code = submission.source_code

    name, url = await target_database("rebuild")
    target_dir = tmp_path / "target-rebuild" / "testdata"
    restored = await _restore(backup, url, target_dir)
    assert restored.returncode == 0, restored.stdout + restored.stderr

    script = tmp_path / "check_restored.py"
    script.write_text(
        """
import asyncio, json
from sqlalchemy import select
from app.core.db import session_scope
from app.backup.create import prune_backups
from app.backup.pg import PgTarget
from app.backup.restore import DIR_MARKER
from app.models import Contest, Submission, User
from app.services import contest_standings, rankings
from app.services.submission_service import create_rejudge_run

async def main():
    async with session_scope() as db:
        submission = (
            await db.execute(select(Submission).order_by(Submission.id))
        ).scalars().first()
        contest = (await db.execute(select(Contest).order_by(Contest.id))).scalars().first()
        admin_id = (
            await db.execute(select(User.id).where(User.role == "admin"))
        ).scalars().first()
        entries = (await contest_standings.compute_entries(db, contest))["entries"]
        practice = await rankings.rebuild_practice_cache(db)
        contest_entries = await contest_standings.rebuild_contest_standings(db, contest.id)
        _, current, new_run = await create_rejudge_run(
            db, submission_id=submission.id, actor_id=admin_id,
            reason="restore rehearsal", request_id=None,
            audit_action="submission.rejudge",
        )
        await db.commit()
        print(json.dumps({
            "source_code": submission.source_code,
            "entries": entries,
            "practice": practice,
            "contest_entries": contest_entries,
            "current_generation": current.generation,
            "generation": new_run.generation,
            "version_match": new_run.problem_version_id == submission.problem_version_id,
        }, ensure_ascii=False))

asyncio.run(main())
""",
        encoding="utf-8",
    )
    env = script_env(DATABASE_URL=url, TEST_DATA_DIR=str(target_dir))
    checked = await run_module([str(script)], env, timeout=180)
    assert checked.returncode == 0, checked.stdout + checked.stderr
    result = json.loads(checked.stdout.strip().splitlines()[-1])
    assert result["source_code"] == source_code
    assert result["entries"] == source_entries
    assert result["practice"] >= 1
    assert result["contest_entries"] == 1
    assert (result["current_generation"], result["generation"]) == (1, 2)
    assert result["version_match"] is True


# ---------- A7R.3 凭据 ----------


async def test_scripts_do_not_leak_credentials(tmp_path):
    secret = "p6r-SECRET-pw"
    fake = f"postgresql+psycopg://p6ruser:{secret}@127.0.0.1:1/oj"

    failed = await run_script(
        BACKUP_SH,
        script_env(DATABASE_URL=fake, BACKUP_ROOT=str(tmp_path / "creds")),
    )
    combined = failed.stdout + failed.stderr
    assert failed.returncode != 0
    assert secret not in combined
    assert "p6ruser" not in combined
    assert "postgresql://" not in combined and "postgresql+psycopg://" not in combined
    assert "stage=precheck" in combined

    restore = await run_script(
        RESTORE_SH,
        script_env(
            BACKUP_DIR=str(tmp_path / "none"),
            TARGET_DATABASE_URL=fake,
            TARGET_TEST_DATA_DIR=str(tmp_path / "target"),
        ),
    )
    combined = restore.stdout + restore.stderr
    assert restore.returncode != 0
    assert secret not in combined
    assert "postgresql://" not in combined


# ---------- 共用断言 ----------


async def _assert_restored(
    url: str, target_dir: Path, counts: dict[str, int], facts: list[dict]
) -> None:
    """恢复后的数据库与其文件必须和源快照一致。"""
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            for key, table in (
                ("users", "users"),
                ("problems", "problems"),
                ("submissions", "submissions"),
                ("contests", "contests"),
                ("test_suites", "test_suites"),
                ("test_cases", "test_cases"),
            ):
                actual = (await conn.execute(text(f"select count(*) from {table}"))).scalar_one()
                assert int(actual) == counts[key]
            rows = (
                await conn.execute(
                    text(
                        "select s.storage_key, c.input_key, c.answer_key, c.input_bytes,"
                        " c.answer_bytes, c.input_sha256, c.answer_sha256"
                        " from test_cases c join test_suites s on s.id = c.test_suite_id"
                    )
                )
            ).all()
    finally:
        await engine.dispose()
    assert len(rows) == len(facts)
    for (
        storage_key,
        input_key,
        answer_key,
        input_bytes,
        answer_bytes,
        input_sha,
        answer_sha,
    ) in rows:
        suite_dir = target_dir / storage_key
        for relative, size, digest in (
            (input_key, input_bytes, input_sha),
            (answer_key, answer_bytes, answer_sha),
        ):
            path = suite_dir / relative
            assert path.is_file(), path
            assert path.stat().st_size == size
            assert sha256_file(path) == digest


async def test_concurrent_backups_with_same_stamp_keep_one_completed_dir(admin, users, tmp_path):
    """并发或重用时间戳：只允许一个完成目录，另一个明确失败（A7R.1）。"""
    await publish_flow(admin, slug="p6r-same-stamp")
    root = tmp_path / "backups"
    env = script_env(BACKUP_ROOT=str(root), BACKUP_STAMP="20260101T000030Z")
    first, second = await asyncio.gather(
        run_script(BACKUP_SH, env, timeout=180),
        run_script(BACKUP_SH, env, timeout=180),
    )
    codes = sorted([first.returncode, second.returncode])
    assert codes == [0, 1], (first.stdout + first.stderr, second.stdout + second.stderr)
    completed = root / "20260101T000030Z"
    assert completed.is_dir()
    manifest = json.loads((completed / "manifest.json").read_text(encoding="utf-8"))
    for name, meta in manifest["files"].items():
        assert sha256_file(completed / name) == meta["sha256"]
    failed = first if first.returncode else second
    assert "备份目录已存在" in failed.stderr or "另一个备份正在进行" in failed.stderr


async def test_restore_fails_when_target_database_missing(admin, users, tmp_path):
    """目标库不存在时预检查询失败必须非零退出，且清理一次性暂存库（A7R.2）。"""
    backup, _, _ = await _prepared_backup(admin, users, tmp_path)
    base = make_url(os.environ["TEST_DATABASE_URL"])
    absent = f"oj_test_p6r_absent_{uuid4().hex[:8]}"
    url = base.set(database=absent).render_as_string(hide_password=False)
    target_dir = tmp_path / "target-absent" / "testdata"

    failed = await _restore(backup, url, target_dir)
    assert failed.returncode != 0
    assert "stage=precheck" in failed.stderr
    assert not target_dir.exists()

    engine = create_async_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            leftovers = (
                await conn.execute(
                    text("select count(*) from pg_database where datname like :pattern"),
                    {"pattern": f"{absent[:40]}_verify_%"},
                )
            ).scalar_one()
    finally:
        await engine.dispose()
    assert int(leftovers) == 0


async def test_restore_unverifiable_state_keeps_nonempty_guard(
    admin, users, tmp_path, target_database
):
    """旧版/身份不符的状态不得放宽非空保护，只能显式 --force 覆盖（A7R.7）。"""
    backup, counts, facts = await _prepared_backup(admin, users, tmp_path)
    name, url = await target_database("stale")
    target_dir = (tmp_path / "target-stale" / "testdata").resolve()
    target_dir.parent.mkdir(parents=True, exist_ok=True)
    state_path = Path(str(target_dir) + ".restore-state.json")
    # P6-R 首版状态：没有 state_version / attempt_id，无法核实任何阶段
    state_path.write_text(
        json.dumps(
            {
                "backup_id": "0" * 64,
                "target": PgTarget.parse(url).label,
                "target_dir": str(target_dir),
                "stage": "files_published",
                "error": None,
            }
        ),
        encoding="utf-8",
    )
    engine = create_async_engine(url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            await conn.execute(text("create table unrelated_business_row (id int)"))
    finally:
        await engine.dispose()

    refused = await _restore(backup, url, target_dir)
    assert refused.returncode != 0
    assert "目标库非空" in refused.stderr
    assert not target_dir.exists()
    # 旧状态没有被当成当前尝试的证据，也没有被静默放宽
    current = json.loads(state_path.read_text(encoding="utf-8"))
    assert current.get("state_version") != 2

    forced = await _restore(backup, url, target_dir, "--force")
    assert forced.returncode == 0, forced.stdout + forced.stderr
    await _assert_restored(url, target_dir, counts, facts)


async def test_restore_accepts_v1_manifest(admin, users, tmp_path, target_database):
    """P6 之前的 v1 清单（无逐文件元数据）仍可恢复，事实以转储为准（A7R.2）。"""
    backup, counts, facts = await _prepared_backup(admin, users, tmp_path)
    legacy = tmp_path / "v1-backup"
    shutil.copytree(backup, legacy)
    manifest = json.loads((legacy / "manifest.json").read_text(encoding="utf-8"))
    manifest["format_version"] = 1
    for key in ("testdata", "snapshot", "target", "tool"):
        manifest.pop(key, None)
    manifest["database_url_sanitized"] = "postgresql://***@127.0.0.1/oj"
    (legacy / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    _, url = await target_database("v1")
    target_dir = tmp_path / "target-v1" / "testdata"
    restored = await _restore(legacy, url, target_dir)
    assert restored.returncode == 0, restored.stdout + restored.stderr
    await _assert_restored(url, target_dir, counts, facts)


# ---------- A7R.7 R6 恢复身份 / R7 提交后断点 / R8 保留清理 ----------


async def _set_nickname(username: str, nickname: str) -> None:
    async with session_scope() as db:
        await db.execute(
            text("update users set nickname = :nickname where username = :username"),
            {"nickname": nickname, "username": username},
        )


async def _nickname(url: str, username: str) -> str:
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            return (
                await conn.execute(
                    text("select nickname from users where username = :username"),
                    {"username": username},
                )
            ).scalar_one()
    finally:
        await engine.dispose()


async def _marker_row(url: str) -> dict[str, str] | None:
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            row = (
                await conn.execute(
                    text(
                        "select attempt_id::text, restored_at::text "
                        "from public.oj_restore_marker limit 1"
                    )
                )
            ).first()
    finally:
        await engine.dispose()
    return {"attempt_id": row[0], "restored_at": row[1]} if row else None


def _state_of(target_dir: Path) -> dict:
    resolved = target_dir.resolve()
    return json.loads(Path(str(resolved) + ".restore-state.json").read_text(encoding="utf-8"))


async def _backup_pair(admin, users, tmp_path) -> tuple[Path, Path, dict, list]:
    """同计数、同测试文件、仅昵称不同的 A/B 两份真实备份（R6）。"""
    problem = await publish_flow(admin, slug=f"p6r-ab-{uuid4().hex[:6]}")
    contest = await make_contest(admin, [problem], start_delta=timedelta(minutes=-10))
    await register_all(contest["id"], ["alice"])
    await seed_contest_submission(
        contest=contest, label="A", username="alice", verdict="AC", minute=2
    )
    counts = await db_counts()
    facts = await case_facts()
    root = tmp_path / "backups"

    await _set_nickname("alice", "A 昵称")
    first = await create_backup(root, "20260103T000000Z")
    assert first.returncode == 0, first.stdout + first.stderr
    await _set_nickname("alice", "B 昵称")
    second = await create_backup(root, "20260103T000100Z")
    assert second.returncode == 0, second.stdout + second.stderr

    backup_a = root / "20260103T000000Z"
    backup_b = root / "20260103T000100Z"
    manifest_a = json.loads((backup_a / "manifest.json").read_text(encoding="utf-8"))
    manifest_b = json.loads((backup_b / "manifest.json").read_text(encoding="utf-8"))
    assert manifest_a["counts"] == manifest_b["counts"]
    assert manifest_a["testdata"]["files"] == manifest_b["testdata"]["files"]
    assert manifest_a["files"]["db.dump"]["sha256"] != manifest_b["files"]["db.dump"]["sha256"]
    return backup_a, backup_b, counts, facts


async def test_restore_state_isolated_between_attempts(admin, users, tmp_path, target_database):
    """A 已恢复后 B 以 --force 在写库前失败：状态归 B，普通重试保护 A 的数据（R6）。"""
    backup_a, backup_b, counts, facts = await _backup_pair(admin, users, tmp_path)
    _, url = await target_database("ab")
    target_dir = tmp_path / "target-ab" / "testdata"

    first = await _restore(backup_a, url, target_dir)
    assert first.returncode == 0, first.stdout + first.stderr
    assert await _nickname(url, "alice") == "A 昵称"
    marker_a = await _marker_row(url)
    assert marker_a is not None

    # B 明确覆盖，但在写库前失败：状态身份应切到 B，数据仍是 A
    failed = await _restore(backup_b, url, target_dir, "--force", OJ_BACKUP_FAULT_STAGE="database")
    assert failed.returncode != 0
    assert "stage=database" in failed.stderr
    state = _state_of(target_dir)
    assert state["state_version"] == 2
    assert (
        state["backup"]["db.dump"]
        == (
            json.loads((backup_b / "manifest.json").read_text(encoding="utf-8"))["files"][
                "db.dump"
            ]["sha256"]
        )
    )
    assert state["stage"] == "verified"
    assert await _nickname(url, "alice") == "A 昵称"
    assert await _marker_row(url) == marker_a

    # 普通重试：状态身份是 B，但数据库标记属于 A，不得跳过非空保护
    refused = await _restore(backup_b, url, target_dir)
    assert refused.returncode != 0
    assert "目标库非空" in refused.stderr
    assert await _nickname(url, "alice") == "A 昵称"
    assert await _marker_row(url) == marker_a

    # 再次显式覆盖：必须实际写入 B 的业务数据
    forced = await _restore(backup_b, url, target_dir, "--force")
    assert forced.returncode == 0, forced.stdout + forced.stderr
    assert await _nickname(url, "alice") == "B 昵称"
    assert (await _marker_row(url) or {}).get("attempt_id") != (marker_a or {}).get("attempt_id")
    await _assert_restored(url, target_dir, counts, facts)


async def test_restore_resumes_after_database_commit_without_state(
    admin, users, tmp_path, target_database
):
    """数据库已提交、状态未落盘：同一备份续跑且不重复写库（R7）。"""
    backup, counts, facts = await _prepared_backup(admin, users, tmp_path)
    _, url = await target_database("commit")
    target_dir = tmp_path / "target-commit" / "testdata"

    failed = await _restore(backup, url, target_dir, OJ_BACKUP_FAULT_STAGE="after_database_commit")
    assert failed.returncode != 0
    assert "stage=after_database_commit" in failed.stderr
    state = _state_of(target_dir)
    assert state["stage"] == "verified"
    marker = await _marker_row(url)
    assert marker is not None and marker["attempt_id"] == state["attempt_id"]
    assert not target_dir.exists()

    resumed = await _restore(backup, url, target_dir)
    assert resumed.returncode == 0, resumed.stdout + resumed.stderr
    assert "resumed from stage=database_restored" in resumed.stdout
    # 恢复标记未被重写：说明数据库恢复没有重复执行
    assert await _marker_row(url) == marker
    await _assert_restored(url, target_dir, counts, facts)


async def test_restore_resumes_after_publish_without_state(admin, users, tmp_path, target_database):
    """目录已改名、状态未落盘：识别已发布目录并跳过重复发布（R7）。"""
    backup, counts, facts = await _prepared_backup(admin, users, tmp_path)
    _, url = await target_database("publish2")
    target_dir = (tmp_path / "target-publish2" / "testdata").resolve()

    failed = await _restore(backup, url, target_dir, OJ_BACKUP_FAULT_STAGE="after_publish")
    assert failed.returncode != 0
    assert "stage=after_publish" in failed.stderr
    state = _state_of(target_dir)
    assert state["stage"] == "database_restored"
    assert target_dir.is_dir()
    dir_marker = (target_dir / DIR_MARKER).read_text(encoding="utf-8")
    assert json.loads(dir_marker)["attempt_id"] == state["attempt_id"]

    resumed = await _restore(backup, url, target_dir)
    assert resumed.returncode == 0, resumed.stdout + resumed.stderr
    assert "resumed from stage=files_published" in resumed.stdout
    # 已发布目录没有被再次改名或覆盖
    assert (target_dir / DIR_MARKER).read_text(encoding="utf-8") == dir_marker
    assert not [p for p in target_dir.parent.iterdir() if ".replaced-" in p.name]
    await _assert_restored(url, target_dir, counts, facts)


async def test_restore_refuses_unrelated_non_empty_target(admin, users, tmp_path, target_database):
    """无关非空目标按原规则拒绝，--force 才覆盖（R7 对照）。"""
    backup, counts, facts = await _prepared_backup(admin, users, tmp_path)
    _, url = await target_database("foreign")
    target_dir = tmp_path / "target-foreign" / "testdata"
    engine = create_async_engine(url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            await conn.execute(text("create table foreign_data (id int primary key)"))
            await conn.execute(text("insert into foreign_data values (1)"))
    finally:
        await engine.dispose()

    refused = await _restore(backup, url, target_dir)
    assert refused.returncode != 0
    assert "目标库非空" in refused.stderr
    assert not target_dir.exists()

    forced = await _restore(backup, url, target_dir, "--force")
    assert forced.returncode == 0, forced.stdout + forced.stderr
    await _assert_restored(url, target_dir, counts, facts)


async def test_prune_only_removes_owned_expired_backups(admin, users, tmp_path):
    """自动清理只删除归属可验证且到期的完成备份（R8）。"""
    current, _, _ = await _prepared_backup(admin, users, tmp_path)
    root = current.parent
    expired = "20251201T000000Z"
    old = root / expired
    shutil.copytree(current, old)

    junk = root / "20251202T000000Z"
    junk.mkdir()
    (junk / "manifest.json").write_text('{"hello": "not a backup"}', encoding="utf-8")
    (junk / "db.dump").write_bytes(b"x")
    (junk / "testdata.tar.gz").write_bytes(b"y")

    broken = root / "20251203T000000Z"
    shutil.copytree(current, broken)
    (broken / "manifest.json").write_text("not json", encoding="utf-8")

    missing = root / "20251204T000000Z"
    shutil.copytree(current, missing)
    (missing / "testdata.tar.gz").unlink()

    legacy = root / "20251205T000000Z"
    shutil.copytree(current, legacy)
    legacy_manifest = json.loads((legacy / "manifest.json").read_text(encoding="utf-8"))
    legacy_manifest["format_version"] = 1
    legacy_manifest.pop("tool", None)
    legacy_manifest.pop("snapshot", None)
    (legacy / "manifest.json").write_text(
        json.dumps(legacy_manifest, ensure_ascii=False), encoding="utf-8"
    )

    staging = root / ".incomplete-20251206T000000Z-deadbeef"
    staging.mkdir()
    (staging / "manifest.json").write_text("{}", encoding="utf-8")

    expired_at = time.time() - 10 * 86400
    for path in (old, junk, broken, missing, legacy, staging):
        os.utime(path, (expired_at, expired_at))

    removed = prune_backups(root, 7, keep=current)
    assert removed == 1
    assert not old.exists()
    for path in (junk, broken, missing, legacy, staging, current):
        assert path.exists(), path

    # 当前备份即使过期也受保护
    os.utime(current, (expired_at, expired_at))
    assert prune_backups(root, 7, keep=current) == 0
    assert current.exists()

    # 非正保留期不清理
    assert prune_backups(root, 0, keep=current) == 0
    assert prune_backups(root, -1, keep=current) == 0


async def test_prune_skips_linked_expired_backup(admin, users, tmp_path):
    """链接或目录联接不能被当成可清理的真实子目录（R8）。"""
    current, _, _ = await _prepared_backup(admin, users, tmp_path)
    root = current.parent
    link = root / "20251207T000000Z"
    try:
        if os.name == "nt":
            subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(link), str(current)],
                check=True,
                capture_output=True,
            )
        else:
            os.symlink(current, link, target_is_directory=True)
    except (OSError, subprocess.SubprocessError) as exc:
        pytest.skip(f"当前平台不允许创建链接或目录联接：{exc}")

    expired_at = time.time() - 10 * 86400
    os.utime(current, (expired_at, expired_at))
    assert prune_backups(root, 7, keep=current) == 0
    assert link.exists()


async def test_restore_forced_overwrite_resumes_after_database_commit(
    admin, users, tmp_path, target_database
):
    """--force 覆盖在提交后中断：普通重试凭本次尝试的目录授权继续发布（R6/R7）。"""
    backup_a, backup_b, counts, facts = await _backup_pair(admin, users, tmp_path)
    _, url = await target_database("overwrite")
    target_dir = (tmp_path / "target-overwrite" / "testdata").resolve()

    first = await _restore(backup_a, url, target_dir)
    assert first.returncode == 0, first.stdout + first.stderr
    assert await _nickname(url, "alice") == "A 昵称"
    marker_a = await _marker_row(url)
    dir_marker_a = json.loads((target_dir / DIR_MARKER).read_text(encoding="utf-8"))
    assert marker_a is not None

    failed = await _restore(
        backup_b, url, target_dir, "--force", OJ_BACKUP_FAULT_STAGE="after_database_commit"
    )
    assert failed.returncode != 0
    assert "stage=after_database_commit" in failed.stderr
    state = _state_of(target_dir)
    assert state["stage"] == "verified"
    assert _identity_matches(state["overwrite_dir"], _dir_object_identity(target_dir))
    assert await _nickname(url, "alice") == "B 昵称"
    marker_b = await _marker_row(url)
    assert marker_b is not None and marker_b["attempt_id"] != (marker_a or {}).get("attempt_id")
    # 数据库已是 B，目录仍是 A 的发布目录
    assert (
        json.loads((target_dir / DIR_MARKER).read_text(encoding="utf-8"))["attempt_id"]
        == (dir_marker_a["attempt_id"])
    )

    resumed = await _restore(backup_b, url, target_dir)
    assert resumed.returncode == 0, resumed.stdout + resumed.stderr
    assert "resumed from stage=database_restored" in resumed.stdout
    # 数据库未被重写：标记 attempt 与 restored_at 都不变
    assert await _marker_row(url) == marker_b
    assert await _nickname(url, "alice") == "B 昵称"
    # 新目录属于 B，旧目录按约定保留且仍是 A 的标记
    new_marker = json.loads((target_dir / DIR_MARKER).read_text(encoding="utf-8"))
    assert new_marker["attempt_id"] == marker_b["attempt_id"]
    replaced = [p for p in target_dir.parent.iterdir() if ".replaced-" in p.name]
    assert len(replaced) == 1
    old_marker = json.loads((replaced[0] / DIR_MARKER).read_text(encoding="utf-8"))
    assert old_marker["attempt_id"] == dir_marker_a["attempt_id"]
    await _assert_restored(url, target_dir, counts, facts)


async def test_restore_forced_overwrite_resume_rejects_changed_directory(
    admin, users, tmp_path, target_database
):
    """覆盖授权只对原目录有效：目录被换成无关目录后仍拒绝普通重试（R6）。"""
    backup_a, backup_b, _, _ = await _backup_pair(admin, users, tmp_path)
    _, url = await target_database("overwrite-x")
    target_dir = (tmp_path / "target-overwrite-x" / "testdata").resolve()

    first = await _restore(backup_a, url, target_dir)
    assert first.returncode == 0, first.stdout + first.stderr
    failed = await _restore(
        backup_b, url, target_dir, "--force", OJ_BACKUP_FAULT_STAGE="after_database_commit"
    )
    assert failed.returncode != 0
    marker_b = await _marker_row(url)

    # 模拟把发布目录换成一个无关目录
    old_dir = target_dir.parent / "moved-away"
    os.replace(target_dir, old_dir)
    target_dir.mkdir()
    (target_dir / "unrelated.txt").write_text("foreign", encoding="utf-8")

    refused = await _restore(backup_b, url, target_dir)
    assert refused.returncode != 0
    assert "覆盖授权" in refused.stderr
    # 无关目录未被覆盖，数据库标记未变
    assert (target_dir / "unrelated.txt").read_text(encoding="utf-8") == "foreign"
    assert await _marker_row(url) == marker_b


async def test_restore_forced_overwrite_resume_rejects_imposter_directory(
    admin, users, tmp_path, target_database
):
    """顶层文件同名同大小但目录对象不同：普通重试必须拒绝，不能授权替换（A7R.7）。"""
    _, backup_b, _, _ = await _backup_pair(admin, users, tmp_path)
    _, url = await target_database("imposter")
    target_dir = (tmp_path / "target-imposter" / "testdata").resolve()
    # 无本工具标记的外部目录：旧实现只能取顶层名称/类型/大小作为摘要
    target_dir.mkdir(parents=True)
    (target_dir / "alpha.bin").write_bytes(b"AAAA")
    (target_dir / "beta.bin").write_bytes(b"BBB")

    failed = await _restore(
        backup_b, url, target_dir, "--force", OJ_BACKUP_FAULT_STAGE="after_database_commit"
    )
    assert failed.returncode != 0
    assert "stage=after_database_commit" in failed.stderr
    state = _state_of(target_dir)
    assert state["stage"] == "verified"
    assert isinstance(state["overwrite_dir"], dict)
    assert state["overwrite_dir"]["kind"] == "fs-object"
    assert await _nickname(url, "alice") == "B 昵称"
    marker_b = await _marker_row(url)
    assert marker_b is not None

    # 原目录整体移走，放入无标记复制件：顶层文件同名同大小，内容不同
    original = target_dir.parent / "original-dir"
    os.replace(target_dir, original)
    shutil.copytree(original, target_dir)
    target_dir.joinpath("alpha.bin").write_bytes(b"ZZZZ")
    assert (target_dir / "alpha.bin").stat().st_size == (original / "alpha.bin").stat().st_size
    assert (target_dir / "beta.bin").read_bytes() == (original / "beta.bin").read_bytes()
    assert not (target_dir / DIR_MARKER).exists()
    # 旧版只比较顶层名称/类型/大小，两者完全一致，因此必须靠目录对象身份区分
    assert _legacy_dir_digest(original) == _legacy_dir_digest(target_dir)
    assert _dir_object_identity(original) != _dir_object_identity(target_dir)

    before = _tree_snapshot(target_dir)
    original_before = _tree_snapshot(original)

    refused = await _restore(backup_b, url, target_dir)
    assert refused.returncode != 0
    assert "覆盖授权" in refused.stderr, refused.stderr
    # 冒充目录、被移走的原目录、数据库标记都没有被改动
    assert _tree_snapshot(target_dir) == before
    assert _tree_snapshot(original) == original_before
    assert not any(".replaced-" in path.name for path in target_dir.parent.iterdir())
    assert await _marker_row(url) == marker_b
    assert await _nickname(url, "alice") == "B 昵称"


def _tree_snapshot(root: Path) -> dict[str, tuple[int, str]]:
    return {
        path.relative_to(root).as_posix(): (path.stat().st_size, sha256_file(path))
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _legacy_dir_digest(path: Path) -> str:
    """259c6b5 之前的顶层形态摘要，仅用于证明该摘要会被冒充目录命中。"""
    parts: list[str] = []
    for child in sorted(path.iterdir(), key=lambda item: item.name):
        info = child.lstat()
        if stat.S_ISDIR(info.st_mode):
            kind = "dir"
        elif stat.S_ISREG(info.st_mode):
            kind = "file"
        else:
            kind = "other"
        parts.append(f"{child.name}\x00{kind}\x00{info.st_size}")
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


async def test_backup_entry_keeps_trailing_newline_sha_manifest(admin, users, tmp_path):
    """64 位合法字符加尾随换行不是合法 SHA256，真实备份入口不得清理该目录（A7R.7）。"""
    old, _, _ = await _prepared_backup(admin, users, tmp_path)
    root = old.parent
    expired = time.time() - 10 * 86400
    os.utime(old, (expired, expired))
    manifest = json.loads((old / "manifest.json").read_text(encoding="utf-8"))

    trailing = root / "20251206T000000Z"
    shutil.copytree(old, trailing)
    trailing_manifest = json.loads(json.dumps(manifest))
    for entry in trailing_manifest["files"].values():
        value = entry["sha256"]
        assert len(value) == 64 and set(value) <= set("0123456789abcdef")
        entry["sha256"] = value + "\n"
    (trailing / "manifest.json").write_text(
        json.dumps(trailing_manifest, ensure_ascii=False), encoding="utf-8"
    )
    os.utime(trailing, (expired, expired))

    created = await create_backup(root, "20260202T000000Z", BACKUP_RETENTION_DAYS="1")
    assert created.returncode == 0, created.stdout + created.stderr
    assert "pruned 1 expired backup(s)" in created.stdout
    assert (root / "20260202T000000Z" / "manifest.json").is_file()
    assert not old.exists()
    assert trailing.exists(), "尾随换行的 SHA256 清单不应被视为可清理备份"


async def test_backup_entry_skips_bad_manifests_when_pruning(admin, users, tmp_path):
    """坏清单（缺/非法 SHA256、非 UTF-8）不影响新备份发布与保留清理（R8）。"""
    old, _, _ = await _prepared_backup(admin, users, tmp_path)
    root = old.parent
    os.utime(old, (time.time() - 10 * 86400,) * 2)
    manifest = json.loads((old / "manifest.json").read_text(encoding="utf-8"))

    missing = root / "20251202T000000Z"
    shutil.copytree(old, missing)
    missing_manifest = json.loads(json.dumps(manifest))
    for entry in missing_manifest["files"].values():
        entry.pop("sha256", None)
    (missing / "manifest.json").write_text(
        json.dumps(missing_manifest, ensure_ascii=False), encoding="utf-8"
    )

    invalid = root / "20251203T000000Z"
    shutil.copytree(old, invalid)
    invalid_manifest = json.loads(json.dumps(manifest))
    for entry in invalid_manifest["files"].values():
        entry["sha256"] = "zz"
    (invalid / "manifest.json").write_text(
        json.dumps(invalid_manifest, ensure_ascii=False), encoding="utf-8"
    )

    non_utf8 = root / "20251204T000000Z"
    shutil.copytree(old, non_utf8)
    (non_utf8 / "manifest.json").write_bytes(b'{"format_version": 2, "\xff\xfe": 1}')

    expired = time.time() - 10 * 86400
    for path in (missing, invalid, non_utf8):
        os.utime(path, (expired, expired))

    created = await create_backup(root, "20260201T000000Z", BACKUP_RETENTION_DAYS="1")
    assert created.returncode == 0, created.stdout + created.stderr
    assert "pruned 1 expired backup(s)" in created.stdout
    assert (root / "20260201T000000Z" / "manifest.json").is_file()
    assert not old.exists()
    for path in (missing, invalid, non_utf8):
        assert path.exists(), path
