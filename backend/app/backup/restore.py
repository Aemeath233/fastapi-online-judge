"""恢复编排：隔离校验 -> 单库事务恢复 -> 文件发布 -> 引用核对（A7R.2）。

顺序刻意如此：清单、归档解包与逐文件校验都发生在**改动目标之前**。逐文件
校验依据是转储本身（先恢复到一次性暂存库取事实），因此旧版 v1 备份同样适用。

每个阶段成功后写入目标旁的状态文件；数据库恢复与文件发布之间失败时，可用同一
备份对同一目标直接重试（``db.dump`` 事务已回滚），也可换用另一份备份。
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.backup.archive import extract_archive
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


def _publish_dir(staging_root: Path, target_dir: Path, *, force: bool) -> Path | None:
    """把已校验的测试数据目录发布到目标位置（同卷原子改名）。"""
    target_dir.parent.mkdir(parents=True, exist_ok=True)
    replaced: Path | None = None
    if target_dir.exists():
        if any(target_dir.iterdir()):
            if not force:
                raise BackupError("publish", "目标测试数据目录非空", hint="确认覆盖请加 --force")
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
    state_path = _state_path(target_dir)
    timings: dict[str, float] = {}
    marks: dict[str, str] = {}
    started = time.perf_counter()
    staging = target_dir.parent / f".oj-restore-{uuid4().hex[:8]}"
    manifest_sha = ""
    last_stage = "start"
    # 命中"另一份备份未完成/已完成"而拒绝时不得覆盖原状态记录
    persist_allowed = False

    def mark(stage: str) -> None:
        nonlocal last_stage
        timings[stage] = round(time.perf_counter() - started, 2)
        marks[stage] = _now()
        last_stage = stage

    def persist(stage: str | None, error: BackupError | None = None) -> None:
        """记录进度；阶段只前进不回退（以状态文件为准），失败原因始终写入。

        ``stage=None`` 表示只更新错误信息，保留已到达的阶段。
        """
        current = _read_state(state_path) or {}
        current_stage = str(current.get("stage") or "start")
        if stage is None or _STAGE_RANK.get(stage, -1) <= _STAGE_RANK.get(current_stage, -1):
            stage = current_stage
        _write_state(
            state_path,
            {
                "backup_id": manifest_sha,
                "backup_dir": str(backup_path),
                "target": target.label,
                "target_dir": str(target_dir),
                "stage": stage,
                "staging_dir": None if stage == "complete" else str(staging),
                "updated_at": _now(),
                "error": None
                if error is None
                else {"stage": error.stage, "message": error.message, "hint": error.hint},
            },
        )

    try:
        manifest = load_manifest(backup_path)
        manifest_sha = str(manifest["files"]["db.dump"]["sha256"])
        require_tools(("pg_restore", "psql"), "precheck")
        for name in PRODUCT_FILES:
            verify_product_file(backup_path, name, manifest["files"][name], stage="manifest")
        mark("manifest")

        state = _read_state(state_path)
        resume = _resume_stage(state, manifest_sha, target.label, target_dir, force)
        persist_allowed = True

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

        if resume is None:
            tables = await asyncio.to_thread(_target_tables, target, redactor=redactor)
            if tables and not force:
                raise BackupError(
                    "precheck",
                    f"目标库非空（{tables} 张表）",
                    hint="确认覆盖请加 --force",
                )
            if target_dir.exists() and any(target_dir.iterdir()) and not force:
                raise BackupError("precheck", "目标测试数据目录非空", hint="确认覆盖请加 --force")
        mark("precheck")
        persist("verified")
        _maybe_fail("verified")

        if resume in (None, "verified"):
            _maybe_fail("database")
            args = ["pg_restore", *target.client_args(), "--single-transaction", "--exit-on-error"]
            args += ["--no-owner", "--no-privileges"]
            if force:
                args += ["--clean", "--if-exists"]
            args.append(str(backup_path / "db.dump"))
            await asyncio.to_thread(
                run_tool,
                args,
                target=target,
                redactor=redactor,
                stage="database",
                timeout=7200,
            )
        mark("database")
        persist("database_restored")
        _maybe_fail("database_restored")

        if resume != "files_published":
            _maybe_fail("publish")
            replaced = await asyncio.to_thread(_publish_dir, root, target_dir, force=force)
            if replaced is not None:
                marks["replaced_dir"] = str(replaced)
        mark("publish")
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
        if persist_allowed:
            persist(None, exc)
        raise
    except Exception as exc:  # 非预期异常：保留阶段状态，便于安全重试
        wrapped = BackupError(last_stage or "internal", redactor(f"{type(exc).__name__}: {exc}"))
        if persist_allowed:
            persist(None, wrapped)
        raise wrapped from None


def _resume_stage(
    state: dict[str, Any] | None,
    manifest_sha: str,
    target_label: str,
    target_dir: Path,
    force: bool,
) -> str | None:
    if force or not state:
        return None
    same_target = state.get("target") == target_label and state.get("target_dir") == str(target_dir)
    if not same_target:
        return None
    stage = str(state.get("stage"))
    if state.get("backup_id") != manifest_sha:
        if stage in ("database_restored", "files_published"):
            raise BackupError(
                "precheck",
                "目标存在另一份备份的未完成恢复",
                hint="确认覆盖请加 --force，或按状态文件中的阶段说明先清理",
            )
        return None
    if stage == "complete":
        raise BackupError(
            "precheck",
            "该目标已完成同一备份的恢复",
            hint="如需重做请加 --force",
        )
    if stage in ("database_restored", "files_published"):
        return stage
    return None
