"""``python -m app.backup``：备份与恢复命令入口。

退出码：0 成功；1 失败（阶段与脱敏后的原因写 stderr）；2 参数或环境缺失。
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from typing import Any

from app.backup.create import create_backup
from app.backup.pg import BackupError
from app.backup.restore import restore_backup
from app.core.db import engine


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.backup", description="一致性备份与可重试恢复"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    create = sub.add_parser("create", help="创建与数据库快照一致的备份")
    create.add_argument(
        "--backup-root", default=os.environ.get("BACKUP_ROOT") or "backups", help="备份根目录"
    )
    create.add_argument(
        "--retention-days",
        type=int,
        default=None,
        help="完成备份的保留天数（默认取 BACKUP_RETENTION_DAYS）",
    )
    create.add_argument("--stamp", default=None, help="备份目录名（默认 UTC 时间戳）")

    restore = sub.add_parser("restore", help="从备份恢复到空目标")
    restore.add_argument("--backup-dir", default=os.environ.get("BACKUP_DIR"))
    restore.add_argument("--target-database-url", default=os.environ.get("TARGET_DATABASE_URL"))
    restore.add_argument("--target-test-data-dir", default=os.environ.get("TARGET_TEST_DATA_DIR"))
    restore.add_argument("--force", action="store_true", help="覆盖非空目标（先在暂存区完成校验）")
    return parser


async def _dispatch(args: argparse.Namespace) -> dict[str, Any]:
    try:
        if args.command == "create":
            return await create_backup(
                backup_root=args.backup_root,
                retention_days=args.retention_days,
                stamp=args.stamp,
            )
        return await restore_backup(
            backup_dir=args.backup_dir,
            target_database_url=args.target_database_url,
            target_test_data_dir=args.target_test_data_dir,
            force=args.force,
        )
    finally:
        await engine.dispose()


def _print_create(result: dict[str, Any]) -> None:
    manifest = result["manifest"]
    testdata = manifest["testdata"]
    print(f"[backup] target={result['target']} snapshot=repeatable-read/read-only")
    print(
        f"[backup] done in {result['duration_seconds']}s -> {result['directory']}"
        f" (suites={testdata['suites']} cases={testdata['case_count']}"
        f" verified_files={testdata['verified_files']})"
    )
    if result["pruned"]:
        print(f"[backup] pruned {result['pruned']} expired backup(s)")


def _print_restore(result: dict[str, Any]) -> None:
    counts = result["counts"]
    print(f"[restore] target={result['target']} dir={result['target_dir']}")
    if result["resumed_from"]:
        print(f"[restore] resumed from stage={result['resumed_from']}")
    print(
        "[restore] done in {}s: users={} problems={} submissions={} contests={}"
        " suites={} cases={} verified_files={}".format(
            result["duration_seconds"],
            counts.get("users"),
            counts.get("problems"),
            counts.get("submissions"),
            counts.get("contests"),
            result["test_suites"],
            result["test_cases"],
            result["verified_files"],
        )
    )
    if result.get("replaced_dir"):
        print(f"[restore] 原测试数据目录已保留：{result['replaced_dir']}")
    print(
        "[restore] next: 清空并重建缓存（DATABASE_URL/TEST_DATA_DIR/REDIS_URL 指向恢复目标后执行"
        " app.cli rebuild-rankings 与 app.cli rebuild-contest-standings）"
    )


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "restore":
        missing = [
            name
            for name, value in (
                ("BACKUP_DIR", args.backup_dir),
                ("TARGET_DATABASE_URL", args.target_database_url),
                ("TARGET_TEST_DATA_DIR", args.target_test_data_dir),
            )
            if not value
        ]
        if missing:
            parser.error(f"缺少参数或环境变量：{', '.join(missing)}")

    try:
        result = asyncio.run(_dispatch(args))
    except BackupError as exc:
        label = "backup" if args.command == "create" else "restore"
        print(f"[{label}] FAILED stage={exc.stage}: {exc.message}", file=sys.stderr)
        if exc.hint:
            print(f"[{label}] hint: {exc.hint}", file=sys.stderr)
        return 1
    if args.command == "create":
        _print_create(result)
    else:
        _print_restore(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
