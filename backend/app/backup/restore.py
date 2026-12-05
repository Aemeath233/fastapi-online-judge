"""恢复编排：隔离校验 -> 单库事务恢复 -> 文件发布 -> 引用核对（A7R.2/A7R.7）。

顺序刻意如此：清单、归档解包与逐文件校验都发生在**改动目标之前**。逐文件
校验依据是转储本身（先恢复到一次性暂存库取事实），因此旧版 v1 备份同样适用。

状态与断点（A7R.7）：

- 状态文件绑定「备份身份 + 目标身份 + 本次恢复尝试」，只有三者都匹配时才允许
  继承阶段；``--force`` 总是开始新尝试，不继承旧阶段。
- 数据库恢复与恢复标记在同一事务提交：``pg_restore`` 先生成 SQL，再由 ``psql -1``
  执行整份脚本，末尾写入 ``oj_restore_marker``。提交后即使状态文件未落盘，重试
  也能凭标记核实“这次尝试的数据库已提交”，从而跳过重复写库。
- 文件发布前把尝试标记写入暂存目录，随原子改名一起进入目标目录；目录已改名而
  状态未落盘时，凭该标记跳过重复发布。
"""

from __future__ import annotations

import asyncio
import errno
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypedDict
from uuid import uuid4

from psycopg import AsyncConnection
from psycopg import Error as PgError

from app.backup.archive import extract_archive
from app.backup.create import _test_sync
from app.backup.manifest import (
    PRODUCT_FILES,
    is_regular_file,
    load_manifest,
    sha256_file,
    verify_product_file,
)
from app.backup.pg import (
    BackupError,
    PgTarget,
    Redactor,
    psql,
    psql_json,
    quote_ident,
    require_tools,
    run_tool,
)
from app.core.config import get_settings

#: 状态文件版本；v1（P6-R 首版）没有尝试身份，只按安全路径处理
STATE_VERSION = 2
#: 恢复标记表：由恢复工具创建，应用不读取
MARKER_TABLE = "public.oj_restore_marker"
#: 发布目录内的尝试标记（不会进入测试数据归档）
DIR_MARKER = ".oj-restore-attempt"
# Pair-form advisory keys, scoped by PostgreSQL to the actual target database.
_RESTORE_LOCK_NAMESPACE = 0x4F4A5253
_RESTORE_COORDINATOR = 1
_RESTORE_WRITER = 2
_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class DirIdentity(TypedDict):
    """目录对象的文件系统身份（设备号 + inode/文件索引）。"""

    kind: str
    device: int
    inode: int


#: 状态文件中可持久化的阶段（只前进，不回退）
STAGE_ORDER = (
    "manifest",
    "extract",
    "verify",
    "precheck",
    "verified",
    "database_restored",
    "files_published",
    "complete",
)
_STAGE_RANK = {name: index for index, name in enumerate(STAGE_ORDER)}
_STAGE_RANK["start"] = -1

_FACTS_SQL = """
select json_build_object(
  'alembic_version', (select version_num from alembic_version limit 1),
  'counts', json_build_object(
    'users', (select count(*) from users),
    'problems', (select count(*) from problems),
    'problem_versions', (select count(*) from problem_versions),
    'submissions', (select count(*) from submissions),
    'contests', (select count(*) from contests),
    'test_suites', (select count(*) from test_suites),
    'test_cases', (select count(*) from test_cases)
  ),
  'suites', coalesce((
    select json_agg(json_build_object('id', id, 'storage_key', storage_key,
                                      'case_count', case_count)
                    order by id)
    from test_suites
  ), '[]'::json),
  'cases', coalesce((
    select json_agg(json_build_object(
      'suite_id', c.test_suite_id,
      'storage_key', s.storage_key,
      'case_key', c.case_key,
      'input_key', c.input_key,
      'answer_key', c.answer_key,
      'input_bytes', c.input_bytes,
      'answer_bytes', c.answer_bytes,
      'input_sha256', c.input_sha256,
      'answer_sha256', c.answer_sha256
    ) order by s.id, c.ordinal)
    from test_cases c join test_suites s on s.id = c.test_suite_id
  ), '[]'::json)
)::text
"""

#: 读取本次尝试的数据库标记；表不存在时返回空对象（不报错）
_MARKER_SQL = """
select case
  when to_regclass('public.oj_restore_marker') is null then '{}'
  else coalesce((
    select json_build_object(
      'attempt_id', attempt_id::text,
      'dump', backup_dump_sha256,
      'archive', backup_archive_sha256,
      'restored_at', restored_at
    )::text
    from public.oj_restore_marker
    limit 1
  ), '{}')
end
"""


@contextmanager
def _directory_lock(target_dir: Path) -> Iterator[None]:
    """Lock the directory name in its parent, outside the tree replaced at publish."""
    name = hashlib.sha256(os.fsencode(os.path.normcase(target_dir.name))).hexdigest()
    lock_path = target_dir.parent / f".oj-restore-{name}.lock"
    try:
        target_dir.parent.mkdir(parents=True, exist_ok=True)
        # Keep the inode after closing. Removing it would let a third process lock a
        # different file while another restore already holds the original inode.
        flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(lock_path, flags, 0o600)
    except OSError:
        raise BackupError("precheck", "无法打开目标目录的恢复锁") from None
    with os.fdopen(fd, "r+b", buffering=0) as handle:
        try:
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN):
                raise BackupError("precheck", "目标测试数据目录已有恢复正在进行") from None
            raise BackupError("precheck", "无法锁定目标测试数据目录") from None
        yield


@asynccontextmanager
async def _database_lock(target: PgTarget, redactor: Redactor) -> AsyncIterator[AsyncConnection]:
    try:
        conn = await AsyncConnection.connect(
            host=target.host,
            port=target.port,
            user=target.user,
            dbname=target.database,
            password=target.password,
            connect_timeout=10,
            autocommit=True,
            sslmode=target.sslmode,
        )
        async with conn:
            cursor = await conn.execute(
                "select pg_try_advisory_lock(%s, %s)",
                (_RESTORE_LOCK_NAMESPACE, _RESTORE_COORDINATOR),
            )
            row = await cursor.fetchone()
            if row is None or not row[0]:
                raise BackupError("precheck", "目标数据库已有恢复正在进行")
            cursor = await conn.execute(
                "select pg_try_advisory_xact_lock(%s, %s)",
                (_RESTORE_LOCK_NAMESPACE, _RESTORE_WRITER),
            )
            row = await cursor.fetchone()
            if row is None or not row[0]:
                raise BackupError("precheck", "上一恢复的数据库写入尚未结束")
            yield conn
    except PgError as exc:
        raise BackupError("precheck", f"目标数据库恢复锁不可用：{redactor(str(exc))}") from None


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _state_path(target_dir: Path) -> Path:
    return Path(str(target_dir) + ".restore-state.json")


def _read_state(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _write_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _maybe_fail(stage: str) -> None:
    """测试用故障注入：仅在 APP_ENV=test 且显式设置时生效。"""
    if os.environ.get("OJ_BACKUP_FAULT_STAGE") == stage and get_settings().app_env == "test":
        raise BackupError(stage, f"故障注入：{stage}")


def _backup_identity(manifest: dict[str, Any]) -> dict[str, str]:
    """备份身份：两个已校验产物的 SHA256（归档变化即视为另一份备份）。"""
    files = manifest["files"]
    return {
        "db.dump": str(files["db.dump"]["sha256"]),
        "testdata.tar.gz": str(files["testdata.tar.gz"]["sha256"]),
    }


def _target_identity(target: PgTarget, target_dir: Path) -> dict[str, str]:
    return {"database": target.label, "dir": str(target_dir)}


def _state_matches(
    state: dict[str, Any] | None, backup_id: dict[str, str], target_id: dict[str, str]
) -> bool:
    if not isinstance(state, dict):
        return False
    if state.get("state_version") != STATE_VERSION:
        return False
    if state.get("backup") != backup_id or state.get("target") != target_id:
        return False
    attempt = state.get("attempt_id")
    return isinstance(attempt, str) and bool(_UUID_RE.match(attempt))


def _read_db_marker(target: PgTarget, *, redactor: Redactor) -> dict[str, Any] | None:
    """读取目标库的恢复标记；库不存在、无表或查询失败都按“无标记”处理。"""
    try:
        payload = psql_json(target, _MARKER_SQL, redactor=redactor, stage="precheck", timeout=120)
    except BackupError:
        return None
    if not isinstance(payload, dict) or not payload:
        return None
    attempt = payload.get("attempt_id")
    return payload if isinstance(attempt, str) and _UUID_RE.match(attempt) else None


def _read_dir_marker(target_dir: Path) -> dict[str, Any] | None:
    path = target_dir / DIR_MARKER
    if not is_regular_file(path):
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict) or payload.get("state_version") != STATE_VERSION:
        return None
    attempt = payload.get("attempt_id")
    return payload if isinstance(attempt, str) and _UUID_RE.match(attempt) else None


def _write_dir_marker(root: Path, *, attempt_id: str, backup_id: dict[str, str]) -> None:
    payload = {
        "state_version": STATE_VERSION,
        "attempt_id": attempt_id,
        "backup": backup_id,
        "published_at": _now(),
    }
    (root / DIR_MARKER).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _dir_object_identity(path: Path) -> DirIdentity | None:
    """目录对象的文件系统身份：设备号 + inode / 文件索引（A7R.7）。

    用于 ``--force`` 覆盖授权：只有同一个目录对象才能在中断后自动替换。符号链接、
    读取失败，或文件系统不提供稳定标识（``st_dev``/``st_ino`` 为 0）时返回 ``None``，
    调用方不得据此授权自动替换。
    """
    try:
        info = path.lstat()
    except OSError:
        return None
    if not stat.S_ISDIR(info.st_mode):
        return None
    device, inode = int(info.st_dev), int(info.st_ino)
    if device <= 0 or inode <= 0:
        return None
    return {"kind": "fs-object", "device": device, "inode": inode}


def _stored_identity(value: Any) -> DirIdentity | None:
    """从状态文件还原身份；旧版字符串摘要与结构不符的值一律返回 ``None``。"""
    if not isinstance(value, dict) or value.get("kind") != "fs-object":
        return None
    device, inode = value.get("device"), value.get("inode")
    if not isinstance(device, int) or isinstance(device, bool):
        return None
    if not isinstance(inode, int) or isinstance(inode, bool):
        return None
    return {"kind": "fs-object", "device": device, "inode": inode}


def _identity_matches(stored: Any, current: DirIdentity | None) -> bool:
    """只有本版本记录的文件系统身份且与当前目录一致才算授权。"""
    identity = _stored_identity(stored)
    if identity is None or current is None:
        return False
    return identity["device"] == current["device"] and identity["inode"] == current["inode"]


def _within(root: Path, relative: str) -> Path:
    candidate = (root / relative).resolve()
    resolved_root = root.resolve()
    if candidate != resolved_root and resolved_root not in candidate.parents:
        raise BackupError("verify", f"测试数据路径越界：{relative[:120]}")
    return candidate


def _verify_files(root: Path, facts: dict[str, Any], *, stage: str) -> list[dict[str, Any]]:
    """按数据库事实核对解包结果：存在、普通文件、字节数与 SHA256。"""
    suites = facts["suites"]
    cases = facts["cases"]
    suite_dirs: dict[str, Path] = {}
    suite_keys = {int(suite["id"]): str(suite["storage_key"]) for suite in suites}
    for suite in suites:
        key = str(suite["storage_key"])
        suite_dir = _within(root, key)
        if not suite_dir.is_dir():
            raise BackupError(stage, f"缺少测试集内容目录：{key[:120]}")
        if not is_regular_file(suite_dir / "manifest.json"):
            raise BackupError(stage, f"测试集缺少清单文件：{key[:120]}")
        suite_dirs[key] = suite_dir

    # 内容目录按哈希去重：多个测试集行可共用同一 storage_key，因此按套件 ID 计数。
    per_suite: dict[int, int] = {}
    verified: list[dict[str, Any]] = []
    for case in cases:
        suite_id = int(case["suite_id"])
        current_key = suite_keys.get(suite_id)
        if current_key is None:
            raise BackupError(stage, f"测试点引用了未知测试集：{suite_id}")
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
                    stage, f"测试点文件缺失或不是普通文件：{current_key[:80]}/{rel[:80]}（{kind}）"
                )
            size = path.stat().st_size
            if size != int(case[field_bytes]):
                raise BackupError(
                    stage,
                    "测试点文件字节数不符："
                    f"{current_key[:80]}/{rel[:80]}（数据库 {case[field_bytes]}，实际 {size}）",
                )
            digest = sha256_file(path)
            if digest != str(case[field_sha]):
                raise BackupError(
                    stage, f"测试点文件 SHA256 不符：{current_key[:80]}/{rel[:80]}（{kind}）"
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
        if int(suite["case_count"]) != per_suite.get(suite_id, 0):
            raise BackupError(
                stage,
                "测试集行与测试点不一致："
                f"{str(suite['storage_key'])[:80]}（case_count={suite['case_count']}，"
                f"实际 {per_suite.get(suite_id, 0)}）",
            )
    return verified


def _check_manifest_files(manifest: dict[str, Any], verified: list[dict[str, Any]]) -> None:
    """v2 清单带逐文件元数据时，与转储事实交叉核对。"""
    declared = (manifest.get("testdata") or {}).get("files")
    if not declared:
        return
    expected = {
        (str(item["storage_key"]), str(item["kind"]), str(item["path"])): (
            int(item["bytes"]),
            str(item["sha256"]),
        )
        for item in declared
    }
    actual = {
        (item["storage_key"], item["kind"], item["path"]): (item["bytes"], item["sha256"])
        for item in verified
    }
    if expected != actual:
        raise BackupError("verify", "备份清单的逐文件元数据与数据库转储不一致")


def _scratch_facts(
    target: PgTarget,
    dump_path: Path,
    *,
    redactor: Redactor,
) -> dict[str, Any]:
    """把转储恢复到一次性暂存库，取得测试点事实后立即删除。"""
    token = uuid4().hex[:8]
    scratch_name = f"{target.database[:40]}_verify_{token}"
    admin = target.with_database("postgres")
    scratch = target.with_database(scratch_name)
    psql(admin, f"CREATE DATABASE {quote_ident(scratch_name)}", redactor=redactor, stage="verify")
    try:
        run_tool(
            [
                "pg_restore",
                *scratch.client_args(),
                "--single-transaction",
                "--exit-on-error",
                "--no-owner",
                "--no-privileges",
                str(dump_path),
            ],
            target=scratch,
            redactor=redactor,
            stage="verify",
            timeout=7200,
        )
        return psql_json(scratch, _FACTS_SQL, redactor=redactor, stage="verify", timeout=600)
    finally:
        try:
            psql(
                admin,
                f"DROP DATABASE IF EXISTS {quote_ident(scratch_name)} WITH (FORCE)",
                redactor=redactor,
                stage="verify",
                timeout=120,
                check=False,
            )
        except BackupError:
            pass


def _target_tables(target: PgTarget, *, redactor: Redactor) -> int:
    raw = psql(
        target,
        "select count(*) from information_schema.tables where table_schema='public'",
        redactor=redactor,
        stage="precheck",
    )
    try:
        return int(raw)
    except ValueError:
        raise BackupError("precheck", "目标库表数量查询结果无效") from None


def _restore_database(
    target: PgTarget,
    dump_path: Path,
    *,
    attempt_id: str,
    backup_id: dict[str, str],
    redactor: Redactor,
    force: bool,
    workdir: Path,
    coordinator_pid: int,
) -> None:
    """在单库事务内恢复并写入尝试标记（A7R.7）。

    ``pg_restore`` 先生成 SQL 脚本，再把标记 SQL 追加到末尾，由 ``psql -1``
    整份执行；任何语句失败都回滚，包括标记。这样“数据库已提交”与“标记可见”
    是同一个原子事实，可供中断后的重试核实。
    """
    if not _UUID_RE.match(attempt_id):
        raise BackupError("database", "恢复尝试标识格式无效")
    script = workdir / "restore.sql"
    args = ["pg_restore", "--no-owner", "--no-privileges"]
    if force:
        args += ["--clean", "--if-exists"]
    args += ["--file", str(script), str(dump_path)]
    run_tool(args, target=target, redactor=redactor, stage="database", timeout=7200)

    # The writer's transaction holds its own fence if the coordinating process dies.
    # A subprocess which has not started by then must not execute a late overwrite.
    guard_sql = f"""
DO $restore_guard$
BEGIN
  IF NOT pg_try_advisory_xact_lock({_RESTORE_LOCK_NAMESPACE}, {_RESTORE_WRITER})
     OR NOT EXISTS (
       SELECT 1 FROM pg_locks
       WHERE locktype = 'advisory' AND granted AND pid = {coordinator_pid}
         AND database = (SELECT oid FROM pg_database WHERE datname = current_database())
         AND classid = {_RESTORE_LOCK_NAMESPACE} AND objid = {_RESTORE_COORDINATOR} AND objsubid = 2
     )
  THEN RAISE EXCEPTION 'restore coordinator or writer lock unavailable';
  END IF;
END
$restore_guard$;
"""
    marker_sql = f"""
-- P6-R 恢复标记：与本次数据库恢复同一事务提交
DROP TABLE IF EXISTS {MARKER_TABLE};
CREATE TABLE {MARKER_TABLE} (
    attempt_id uuid PRIMARY KEY,
    backup_dump_sha256 text NOT NULL,
    backup_archive_sha256 text NOT NULL,
    restored_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO {MARKER_TABLE} (attempt_id, backup_dump_sha256, backup_archive_sha256)
VALUES ('{attempt_id}', '{backup_id["db.dump"]}', '{backup_id["testdata.tar.gz"]}');
"""
    with script.open("a", encoding="utf-8") as handle:
        handle.write(marker_sql)

    run_tool(
        [
            "psql",
            *target.client_args(),
            "-X",
            "-q",
            "-v",
            "ON_ERROR_STOP=1",
            "-1",
            "-c",
            guard_sql,
            "-f",
            str(script),
        ],
        target=target,
        redactor=redactor,
        stage="database",
        timeout=7200,
        quiet=True,
    )


def _publish_dir(
    staging_root: Path,
    target_dir: Path,
    *,
    force: bool,
    expected_identity: DirIdentity | None = None,
) -> Path | None:
    """把已校验的测试数据目录发布到目标位置（同卷原子改名）。

    覆盖非空目录时必须在改名瞬间复核目录对象身份；身份不符或无法核实一律拒绝，
    避免把已被替换的目录当成获准覆盖的原目录（A7R.7）。
    """
    target_dir.parent.mkdir(parents=True, exist_ok=True)
    replaced: Path | None = None
    if target_dir.exists():
        if any(target_dir.iterdir()):
            if not force:
                raise BackupError("publish", "目标测试数据目录非空", hint="确认覆盖请加 --force")
            current = _dir_object_identity(target_dir)
            if expected_identity is None or not _identity_matches(expected_identity, current):
                raise BackupError(
                    "publish",
                    "目标测试数据目录与原覆盖授权不符",
                    hint="确认目录后重新 --force",
                )
            replaced = target_dir.with_name(f"{target_dir.name}.replaced-{uuid4().hex[:8]}")
            os.replace(target_dir, replaced)
        else:
            target_dir.rmdir()
    try:
        os.replace(staging_root, target_dir)
    except OSError as exc:
        if replaced is not None and not target_dir.exists():
            os.replace(replaced, target_dir)
        raise BackupError("publish", f"测试数据目录发布失败：{exc}") from None
    return replaced


def _resolve_resume(
    state: dict[str, Any] | None,
    backup_id: dict[str, str],
    target_id: dict[str, str],
    db_marker: dict[str, Any] | None,
    dir_marker: dict[str, Any] | None,
) -> str | None:
    """只有同一备份、同一目标、同一次尝试的持久证据才能续跑（A7R.7）。"""
    if not _state_matches(state, backup_id, target_id):
        return None
    assert state is not None  # _state_matches 已校验
    attempt = str(state["attempt_id"])
    if not db_marker or db_marker.get("attempt_id") != attempt:
        return None
    if dir_marker and dir_marker.get("attempt_id") == attempt:
        return "files_published"
    return "database_restored"


async def restore_backup(
    *,
    backup_dir: str,
    target_database_url: str,
    target_test_data_dir: str,
    force: bool = False,
) -> dict[str, Any]:
    backup_path = Path(backup_dir).resolve()
    target_dir = Path(target_test_data_dir).resolve()
    target = PgTarget.parse(target_database_url)
    redactor = Redactor.for_target(target, target_database_url)
    async with _database_lock(target, redactor) as coordinator:
        with _directory_lock(target_dir):
            if get_settings().app_env == "test":
                await _test_sync("restore_locks_acquired")
            return await _restore_locked(
                backup_path, target_dir, target, redactor, coordinator, force=force
            )


async def _restore_locked(
    backup_path: Path,
    target_dir: Path,
    target: PgTarget,
    redactor: Redactor,
    coordinator: AsyncConnection,
    *,
    force: bool,
) -> dict[str, Any]:
    state_path = _state_path(target_dir)
    timings: dict[str, float] = {}
    marks: dict[str, str] = {}
    started = time.perf_counter()
    staging = target_dir.parent / f".oj-restore-{uuid4().hex[:8]}"
    attempt_id = ""
    attempt_committed = False
    high_water = "start"
    created_at = _now()
    backup_id: dict[str, str] = {}
    target_id = _target_identity(target, target_dir)
    overwrite_dir: DirIdentity | None = None

    def mark(stage: str) -> None:
        timings[stage] = round(time.perf_counter() - started, 2)
        marks[stage] = _now()

    def persist(stage: str | None, error: BackupError | None = None) -> None:
        """写入本次尝试的状态；阶段只前进不回退，写后立即回读核对。"""
        nonlocal high_water
        write_stage = stage or high_water
        if _STAGE_RANK.get(write_stage, -1) < _STAGE_RANK.get(high_water, -1):
            write_stage = high_water
        else:
            high_water = write_stage
        payload = {
            "state_version": STATE_VERSION,
            "attempt_id": attempt_id,
            "backup": backup_id,
            "target": target_id,
            "backup_dir": str(backup_path),
            "stage": write_stage,
            "staging_dir": None if write_stage == "complete" else str(staging),
            "created_at": created_at,
            "updated_at": _now(),
            "overwrite_dir": overwrite_dir,
            "error": None
            if error is None
            else {"stage": error.stage, "message": error.message, "hint": error.hint},
        }
        _write_state(state_path, payload)
        written = _read_state(state_path)
        if (
            not written
            or written.get("attempt_id") != attempt_id
            or written.get("stage") != write_stage
        ):
            raise BackupError("state", "恢复状态写入后校验失败")

    try:
        manifest = load_manifest(backup_path)
        backup_id = _backup_identity(manifest)
        require_tools(("pg_restore", "psql"), "precheck")
        for name in PRODUCT_FILES:
            verify_product_file(backup_path, name, manifest["files"][name], stage="manifest")
        mark("manifest")

        state = _read_state(state_path)
        if (
            not force
            and _state_matches(state, backup_id, target_id)
            and str((state or {}).get("stage")) == "complete"
        ):
            raise BackupError("precheck", "该目标已完成同一备份的恢复", hint="如需重做请加 --force")

        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True, exist_ok=False)
        root = extract_archive(backup_path / "testdata.tar.gz", staging / "unpacked")
        mark("extract")

        facts = await asyncio.to_thread(
            _scratch_facts, target, backup_path / "db.dump", redactor=redactor
        )
        verified = _verify_files(root, facts, stage="verify")
        _check_manifest_files(manifest, verified)
        if manifest.get("alembic_version") and facts.get("alembic_version"):
            if str(manifest["alembic_version"]) != str(facts["alembic_version"]):
                raise BackupError("verify", "备份清单的迁移版本与转储不一致")
        mark("verify")

        db_marker = await asyncio.to_thread(_read_db_marker, target, redactor=redactor)
        dir_marker = _read_dir_marker(target_dir)
        resume = _resolve_resume(state, backup_id, target_id, db_marker, dir_marker)
        if force:
            resume = None

        # --force 覆盖非空目录时，记录“原目录对象”的文件系统身份；普通重试凭它继续发布。
        # 无法取得稳定身份（读取失败、符号链接、文件系统不提供 inode）时拒绝登记授权。
        overwrite_identity: DirIdentity | None = None
        if force and target_dir.exists() and any(target_dir.iterdir()):
            overwrite_identity = _dir_object_identity(target_dir)
            if overwrite_identity is None:
                raise BackupError(
                    "precheck",
                    "无法记录目标测试数据目录的文件系统身份，不能登记覆盖授权",
                    hint="请先手工移走目标目录后重试",
                )

        if resume is not None and state is not None:
            attempt_id = str(state["attempt_id"])
            created_at = str(state.get("created_at") or created_at)
            high_water = resume
            # 只继承本版本的文件系统身份；旧版字符串摘要不具备授权资格。
            stored = state.get("overwrite_dir")
            overwrite_dir = _stored_identity(stored)
        else:
            attempt_id = str(uuid4())
            high_water = "start"
            overwrite_dir = overwrite_identity

        if resume is None:
            tables = await asyncio.to_thread(_target_tables, target, redactor=redactor)
            if tables and not force:
                raise BackupError(
                    "precheck",
                    f"目标库非空（{tables} 张表）",
                    hint="确认覆盖请加 --force",
                )
        publish_force = force
        if resume != "files_published":
            dir_nonempty = target_dir.exists() and any(target_dir.iterdir())
            if dir_nonempty and not publish_force:
                authorized = (state or {}).get("overwrite_dir")
                if resume == "database_restored" and isinstance(authorized, dict):
                    if not _identity_matches(authorized, _dir_object_identity(target_dir)):
                        raise BackupError(
                            "precheck",
                            "目标测试数据目录与原覆盖授权不符",
                            hint="确认目录后重新 --force",
                        )
                    # 同一次 --force 尝试已获准覆盖这个目录对象：继续发布并保留旧目录
                    publish_force = True
                elif authorized is not None:
                    raise BackupError(
                        "precheck",
                        "目标测试数据目录的覆盖授权无法核实",
                        hint="确认目录后重新 --force",
                    )
                else:
                    raise BackupError(
                        "precheck", "目标测试数据目录非空", hint="确认覆盖请加 --force"
                    )
        mark("precheck")

        persist("verified")
        attempt_committed = True
        _maybe_fail("verified")

        if resume not in ("database_restored", "files_published"):
            _maybe_fail("database")
            await asyncio.to_thread(
                _restore_database,
                target,
                backup_path / "db.dump",
                attempt_id=attempt_id,
                backup_id=backup_id,
                redactor=redactor,
                force=force,
                workdir=staging,
                coordinator_pid=coordinator.info.backend_pid,
            )
        mark("database")
        _maybe_fail("after_database_commit")
        persist("database_restored")
        _maybe_fail("database_restored")

        replaced: Path | None = None
        if resume != "files_published":
            await coordinator.execute("select 1")
            _maybe_fail("publish")
            _write_dir_marker(root, attempt_id=attempt_id, backup_id=backup_id)
            replaced = await asyncio.to_thread(
                _publish_dir,
                root,
                target_dir,
                force=publish_force,
                expected_identity=overwrite_dir if publish_force else None,
            )
            if replaced is not None:
                marks["replaced_dir"] = str(replaced)
        mark("publish")
        _maybe_fail("after_publish")
        persist("files_published")

        final_facts = await asyncio.to_thread(
            psql_json, target, _FACTS_SQL, redactor=redactor, stage="verify_refs"
        )
        if manifest.get("counts"):
            for name, expected in manifest["counts"].items():
                actual = final_facts["counts"].get(name)
                if actual is None:
                    continue
                if int(actual) != int(expected):
                    raise BackupError(
                        "verify_refs", f"恢复后 {name} 计数不符（清单 {expected}，实际 {actual}）"
                    )
        if manifest.get("alembic_version") and final_facts.get("alembic_version"):
            if str(manifest["alembic_version"]) != str(final_facts["alembic_version"]):
                raise BackupError("verify_refs", "恢复后迁移版本与清单不一致")
        _verify_files(target_dir, final_facts, stage="verify_refs")
        mark("verify_refs")
        persist("complete")

        shutil.rmtree(staging, ignore_errors=True)
        return {
            "backup_dir": str(backup_path),
            "target": target.label,
            "target_dir": str(target_dir),
            "attempt_id": attempt_id,
            "counts": final_facts["counts"],
            "test_suites": len(final_facts["suites"]),
            "test_cases": len(final_facts["cases"]),
            "verified_files": len(verified),
            "resumed_from": resume,
            "stage_order": list(STAGE_ORDER),
            "stages": marks,
            "timings": timings,
            "duration_seconds": round(time.perf_counter() - started, 2),
            "replaced_dir": marks.get("replaced_dir"),
        }
    except BackupError as exc:
        if attempt_committed:
            try:
                persist(None, exc)
            except BackupError:
                pass
        raise
    except Exception as exc:  # 非预期异常：保留阶段状态，便于安全重试
        wrapped = BackupError("internal", redactor(f"{type(exc).__name__}: {exc}"))
        if attempt_committed:
            try:
                persist(None, wrapped)
            except BackupError:
                pass
        raise wrapped from None
