"""备份编排：快照一致的转储、逐测试点校验与原子发布（A7R.1）。

一致性来自三件事：

1. 先取得仓库既有的 ``storage_write_lock``（PostgreSQL advisory lock），与
   GC、测试集发布共用同一把锁，阻止备份期间内容目录被删除或替换；
2. 在 ``REPEATABLE READ READ ONLY`` 事务中导出快照，``pg_dump --snapshot``、
   计数、迁移版本与测试点清单都取自这一份快照；
3. 归档与逐文件校验全部在锁内完成，成功后一次 ``os.replace`` 发布完成目录，
   失败则留在 ``.incomplete-*`` 暂存目录，历史备份不受影响。
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.backup.archive import build_archive, verify_archive
from app.backup.manifest import (
    FORMAT_VERSION,
    file_meta,
    is_regular_file,
    load_manifest,
    sha256_file,
    write_manifest,
)
from app.backup.pg import BackupError, PgTarget, Redactor, require_tools, run_tool
from app.core.config import get_settings
from app.core.db import engine
from app.storage import storage_write_lock

STAMP_FORMAT = "%Y%m%dT%H%M%SZ"
_FACTS_SQL = """
select json_build_object(
  'users', (select count(*) from users),
  'problems', (select count(*) from problems),
  'problem_versions', (select count(*) from problem_versions),
  'submissions', (select count(*) from submissions),
  'contests', (select count(*) from contests),
  'test_suites', (select count(*) from test_suites),
  'test_cases', (select count(*) from test_cases),
  'alembic_version', (select version_num from alembic_version limit 1)
)::text
"""
_SUITES_SQL = """
select coalesce(
  json_agg(json_build_object('id', id, 'storage_key', storage_key, 'case_count', case_count)
           order by id),
  '[]'::json
)::text
from test_suites
"""
_CASES_SQL = """
select coalesce(
  json_agg(json_build_object(
    'suite_id', c.test_suite_id,
    'storage_key', s.storage_key,
    'case_key', c.case_key,
    'input_key', c.input_key,
    'answer_key', c.answer_key,
    'input_bytes', c.input_bytes,
    'answer_bytes', c.answer_bytes,
    'input_sha256', c.input_sha256,
    'answer_sha256', c.answer_sha256
  ) order by s.id, c.ordinal),
  '[]'::json
)::text
from test_cases c
join test_suites s on s.id = c.test_suite_id
"""


async def _test_sync(point: str) -> None:
    """并发回归的同步点（仅当 OJ_BACKUP_TEST_SYNC_DIR 设置时生效）。"""
    sync_dir = os.environ.get("OJ_BACKUP_TEST_SYNC_DIR")
    if not sync_dir:
        return
    base = Path(sync_dir)
    base.mkdir(parents=True, exist_ok=True)
    (base / f"{point}.ready").write_text("1", encoding="utf-8")
    deadline = time.monotonic() + 120
    while not (base / f"{point}.go").exists():
        if time.monotonic() > deadline:
            raise BackupError("sync", f"同步点等待超时：{point}")
        await asyncio.sleep(0.05)


def _within(root: Path, relative: str) -> Path:
    candidate = (root / relative).resolve()
    resolved_root = root.resolve()
    if candidate != resolved_root and resolved_root not in candidate.parents:
        raise BackupError("verify", f"测试数据路径越界：{relative[:120]}")
    return candidate


async def _snapshot_json(conn: AsyncConnection, sql: str) -> Any:
    raw = (await conn.execute(text(sql))).scalar_one()
    return json.loads(raw)


def _verify_case_files(
    test_root: Path, suites: list[dict[str, Any]], cases: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """逐测试点核对输入与答案：存在、普通文件、字节数与 SHA256。"""
    suite_dirs: dict[str, Path] = {}
    suite_keys = {int(suite["id"]): str(suite["storage_key"]) for suite in suites}
    for suite in suites:
        key = str(suite["storage_key"])
        suite_dir = _within(test_root, key)
        if not suite_dir.is_dir():
            raise BackupError("verify", f"缺少测试集内容目录：{key[:120]}")
        if not is_regular_file(suite_dir / "manifest.json"):
            raise BackupError("verify", f"测试集缺少清单文件：{key[:120]}")
        suite_dirs[key] = suite_dir

    # 内容目录按哈希去重：多个测试集行可共用同一 storage_key，因此按套件 ID 计数。
    per_suite: dict[int, int] = {}
    verified: list[dict[str, Any]] = []
    for case in cases:
        suite_id = int(case["suite_id"])
        current_key = suite_keys.get(suite_id)
        if current_key is None:
            raise BackupError("verify", f"测试点引用了未知测试集：{suite_id}")
        current_dir = suite_dirs[current_key]
        per_suite[suite_id] = per_suite.get(suite_id, 0) + 1
        for kind, field_key, field_bytes, field_sha in (
            ("input", "input_key", "input_bytes", "input_sha256"),
            ("answer", "answer_key", "answer_bytes", "answer_sha256"),
        ):
            rel = str(case[field_key])
            path = _within(current_dir, rel)
            if not is_regular_file(path):
                raise BackupError(
                    "verify",
                    f"测试点文件缺失或不是普通文件：{current_key[:80]}/{rel[:80]}（{kind}）",
                )
            size = path.stat().st_size
            if size != int(case[field_bytes]):
                raise BackupError(
                    "verify",
                    "测试点文件字节数不符："
                    f"{current_key[:80]}/{rel[:80]}（数据库 {case[field_bytes]}，实际 {size}）",
                )
            digest = sha256_file(path)
            if digest != str(case[field_sha]):
                raise BackupError(
                    "verify", f"测试点文件 SHA256 不符：{current_key[:80]}/{rel[:80]}（{kind}）"
                )
            verified.append(
                {
                    "storage_key": current_key,
                    "case_key": str(case["case_key"]),
                    "kind": kind,
                    "path": rel,
                    "bytes": size,
                    "sha256": digest,
                }
            )

    for suite in suites:
        suite_id = int(suite["id"])
        expected_cases = int(suite["case_count"])
        actual_cases = per_suite.get(suite_id, 0)
        if expected_cases != actual_cases:
            raise BackupError(
                "verify",
                "测试集行与测试点不一致："
                f"{str(suite['storage_key'])[:80]}（case_count={expected_cases}，"
                f"实际 {actual_cases}）",
            )
    return verified


def _git_commit() -> str:
    git = shutil.which("git")
    if git is None:
        return "unknown"
    try:
        import subprocess

        result = subprocess.run(  # noqa: S603 - 固定参数
            [git, "-C", str(Path(__file__).resolve().parents[3]), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def _write_failure(staging: Path, exc: BackupError) -> None:
    record = {
        "stage": exc.stage,
        "message": exc.message,
        "hint": exc.hint,
        "failed_at": datetime.now(UTC).isoformat(),
    }
    try:
        (staging / "FAILED.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    except OSError:
        pass


_BACKUP_NAME_RE = re.compile(r"^\d{8}T\d{6}Z$")


def _is_owned_completed_backup(path: Path, root: Path) -> bool:
    """只有能证明由本工具产出的完成备份才允许自动清理（A7R.7/R8）。

    识别依据：目录名形如时间戳、真实路径就在备份根下、非符号链接或目录联接、
    清单为 v2 且由 ``app.backup`` 写出、两个产物都是普通文件且字节数与清单一致。
    v1 与自定义目录只保证可恢复，不参与自动清理。
    """
    if not _BACKUP_NAME_RE.match(path.name):
        return False
    try:
        if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
            return False
        resolved = path.resolve()
        root_resolved = root.resolve()
        if resolved.parent != root_resolved or not resolved.is_dir():
            return False
    except OSError:
        return False

    manifest_path = resolved / "manifest.json"
    if not is_regular_file(manifest_path):
        return False
    try:
        # 复用恢复侧的清单结构校验：格式版本、产物条目、SHA256 与字节数。
        # 缺字段、非法 SHA256、非 UTF-8 或 JSON 损坏都会得到 BackupError。
        data = load_manifest(resolved)
    except BackupError:
        return False
    if data.get("format_version") != FORMAT_VERSION:
        return False
    tool = data.get("tool")
    if not isinstance(tool, dict) or tool.get("name") != "app.backup":
        return False
    if not isinstance(data.get("target"), dict) or not data["target"].get("database"):
        return False

    files = data.get("files")
    if not isinstance(files, dict):
        return False
    for name in ("db.dump", "testdata.tar.gz"):
        meta = files.get(name)
        if not isinstance(meta, dict) or not isinstance(meta.get("bytes"), int):
            return False
        artifact = resolved / name
        if not is_regular_file(artifact):
            return False
        try:
            if artifact.stat().st_size != meta["bytes"]:
                return False
        except OSError:
            return False
    return True


def prune_backups(
    root: Path,
    retention_days: int,
    keep: Path,
    *,
    same_target_only: bool = False,
    minimum_to_keep: int = 0,
) -> int:
    """只清理归属可验证且到期的完成备份；保留显式指定及近期备份。"""
    if retention_days <= 0 or not root.is_dir():
        return 0
    target = load_manifest(keep)["target"] if same_target_only else None
    cutoff = time.time() - retention_days * 86400
    candidates = []
    for child in root.iterdir():
        if not _is_owned_completed_backup(child, root):
            continue
        try:
            if target is not None and load_manifest(child)["target"] != target:
                continue
            candidates.append((child.stat().st_mtime, child))
        except (OSError, BackupError, KeyError):
            continue
    removed = 0
    for modified_at, child in sorted(candidates, reverse=True)[minimum_to_keep:]:
        try:
            if child.resolve() == keep.resolve() or modified_at >= cutoff:
                continue
            shutil.rmtree(child)
            removed += 1
        except OSError:
            continue
    return removed


async def create_backup(
    *,
    backup_root: str | None = None,
    retention_days: int | None = None,
    stamp: str | None = None,
) -> dict[str, Any]:
    settings = get_settings()
    target = PgTarget.parse(settings.database_url)
    redactor = Redactor.for_target(target, settings.database_url)
    test_root = Path(settings.test_data_dir).resolve()
    root = Path(backup_root or "backups").resolve()
    retention = settings.backup_retention_days if retention_days is None else retention_days
    stamp = stamp or os.environ.get("BACKUP_STAMP") or datetime.now(UTC).strftime(STAMP_FORMAT)
    final_dir = root / stamp
    staging = root / f".incomplete-{stamp}-{uuid4().hex[:8]}"

    require_tools(("pg_isready", "pg_dump", "psql"), "precheck")
    if not test_root.is_dir():
        raise BackupError("precheck", f"测试数据目录不存在：{test_root}")
    root.mkdir(parents=True, exist_ok=True)
    if final_dir.exists():
        raise BackupError(
            "publish", f"备份目录已存在：{stamp}", hint="换一个 BACKUP_STAMP 或先移走旧目录"
        )

    started = time.perf_counter()
    ready = run_tool(
        ["pg_isready", *target.client_args()],
        target=target,
        redactor=redactor,
        stage="precheck",
        timeout=30,
        check=False,
    )
    if ready.returncode != 0:
        detail = redactor((ready.stderr or ready.stdout or "").strip())[:200]
        raise BackupError("precheck", f"数据库不可达：{target.label}（{detail}）")

    lock_key = f"{settings.storage_lock_namespace}:backup"
    async with engine.connect() as serial_conn:
        acquired = (
            await serial_conn.execute(
                text("select pg_try_advisory_lock(hashtextextended(:key, 0))"), {"key": lock_key}
            )
        ).scalar_one()
        if not acquired:
            raise BackupError("precheck", "另一个备份正在进行", hint="等待其完成后再试")
        try:
            async with storage_write_lock():
                staging.mkdir(parents=True, exist_ok=False)
                try:
                    manifest = await _capture_snapshot(
                        staging=staging,
                        test_root=test_root,
                        target=target,
                        redactor=redactor,
                        started=started,
                    )
                except BackupError as exc:
                    _write_failure(staging, exc)
                    raise
                except Exception as exc:  # 非预期异常也要留下可识别的失败状态
                    wrapped = BackupError("internal", redactor(f"{type(exc).__name__}: {exc}"))
                    _write_failure(staging, wrapped)
                    raise wrapped from None
        finally:
            try:
                await serial_conn.execute(
                    text("select pg_advisory_unlock(hashtextextended(:key, 0))"), {"key": lock_key}
                )
            except Exception:
                pass

    if final_dir.exists():  # 并发备份或人工创建：不覆盖已完成目录
        raise BackupError("publish", f"备份目录已存在：{stamp}")
    os.replace(staging, final_dir)
    pruned = prune_backups(root, retention, final_dir)
    duration = time.perf_counter() - started
    return {
        "directory": str(final_dir),
        "duration_seconds": round(duration, 2),
        "pruned": pruned,
        "manifest": manifest,
        "target": target.label,
    }


async def _capture_snapshot(
    *,
    staging: Path,
    test_root: Path,
    target: PgTarget,
    redactor: Redactor,
    started: float,
) -> dict[str, Any]:
    dump_path = staging / "db.dump"
    archive_path = staging / "testdata.tar.gz"

    async with engine.connect() as conn:
        await conn.execution_options(isolation_level="REPEATABLE READ")
        async with conn.begin():
            await conn.execute(text("SET TRANSACTION READ ONLY"))
            snapshot = (await conn.execute(text("SELECT pg_export_snapshot()"))).scalar_one()
            await _test_sync("lock_acquired")

            facts = await _snapshot_json(conn, _FACTS_SQL)
            suites = await _snapshot_json(conn, _SUITES_SQL)
            cases = await _snapshot_json(conn, _CASES_SQL)

            await asyncio.to_thread(
                run_tool,
                [
                    "pg_dump",
                    *target.client_args(),
                    f"--snapshot={snapshot}",
                    "--format=custom",
                    "--no-owner",
                    "--no-privileges",
                    "--file",
                    str(dump_path),
                ],
                target=target,
                redactor=redactor,
                stage="dump",
                timeout=7200,
            )

            verified_files = _verify_case_files(test_root, suites, cases)
            storage_keys = [str(suite["storage_key"]) for suite in suites]
            expected = await asyncio.to_thread(build_archive, archive_path, test_root, storage_keys)
            await asyncio.to_thread(verify_archive, archive_path, expected)
            await _test_sync("archive_verified")

    db_meta = file_meta(dump_path)
    archive_meta = file_meta(archive_path)
    duration = time.perf_counter() - started
    manifest: dict[str, Any] = {
        "format_version": FORMAT_VERSION,
        "created_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tool": {"name": "app.backup", "version": FORMAT_VERSION},
        "target": {"host": target.host, "port": target.port, "database": target.database},
        "snapshot": {
            "method": "pg_export_snapshot",
            "isolation": "repeatable read",
            "read_only": True,
            "dump_flag": "--snapshot",
        },
        "alembic_version": facts["alembic_version"],
        "git_commit": _git_commit(),
        "counts": {name: int(value) for name, value in facts.items() if name != "alembic_version"},
        "testdata": {
            "suites": len(suites),
            "case_count": len(cases),
            "verified_files": len(verified_files),
            "bytes": sum(item["bytes"] for item in verified_files),
            "files": verified_files,
        },
        "files": {
            "db.dump": db_meta,
            "testdata.tar.gz": archive_meta,
        },
        "duration_seconds": round(duration, 2),
    }
    write_manifest(staging / "manifest.json", manifest)
    return manifest
