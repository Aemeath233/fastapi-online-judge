"""管理 CLI：管理员初始化、禁用/启用账号、发放一次性重置凭据、演示数据与存储回收。

用法：
    uv run python -m app.cli init-admin
    uv run python -m app.cli disable-user <username>
    uv run python -m app.cli enable-user <username>
    uv run python -m app.cli issue-reset-token <username>
    uv run python -m app.cli seed-demo
    uv run python -m app.cli rebuild-rankings
    uv run python -m app.cli gc-test-data [--grace-hours N] [--dry-run]
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import io
import json
import shutil
import sys
import zipfile
from datetime import timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app import storage
from app.core.config import get_settings
from app.core.db import session_scope
from app.core.errors import AppError
from app.core.security import PASSWORD_MIN_LENGTH
from app.judge.execution import supports_language
from app.models.judge import JudgeRun
from app.models.problem import AuditLog, Problem, ProblemVersion, TestCase, TestSuite
from app.models.user import User, UserSession
from app.services import auth_service, contest_standings, problem_service, rankings
from app.services.test_package import validate_package

DEMO_SLUG = "a-plus-b"
DEMO_TITLE = "A+B 问题"
DEMO_STATEMENT = """给定两个整数 A 和 B，输出 A+B。

输入与输出均在同一行内以空格分隔；结果可能为负数。
"""
DEMO_INPUT_SPEC = "一行两个整数 `A` 和 `B`（-1000 ≤ A, B ≤ 1000），以空格分隔。"
DEMO_OUTPUT_SPEC = "一行一个整数，表示 A+B。"
DEMO_HINT = "注意负数相加时的边界。"
DEMO_SAMPLES = [{"input": "1 2\n", "output": "3\n", "explanation": None}]
DEMO_CASE_FILES = {
    "tests/001.in": b"1 2\n",
    "tests/001.out": b"3\n",
    "tests/002.in": b"-5 7\n",
    "tests/002.out": b"2\n",
}
DEMO_MANIFEST = {
    "format_version": 1,
    "name": "A+B 样例包",
    "cases": [
        {"id": "001", "input": "tests/001.in", "answer": "tests/001.out"},
        {"id": "002", "input": "tests/002.in", "answer": "tests/002.out"},
    ],
}


def build_demo_zip() -> bytes:
    """按 §13.3 样例 1 结构生成演示 ZIP（可重复生成同构包）。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(DEMO_MANIFEST, ensure_ascii=False, indent=2))
        for name, payload in DEMO_CASE_FILES.items():
            zf.writestr(name, payload)
    return buf.getvalue()


async def _actor_id(db) -> int | None:
    admin = (
        await db.execute(select(User).where(User.role == "admin").order_by(User.id).limit(1))
    ).scalar_one_or_none()
    return admin.id if admin is not None else None


async def seed_demo() -> int:
    """幂等导入演示题目与样例数据包（走 validate→publish→绑定→发布 真实链路）。"""
    zip_path = storage.tmp_dir() / f"seed_{uuid4().hex}.zip"
    extract_dir = storage.tmp_dir() / f"seed_extract_{uuid4().hex}"
    async with storage.tmp_lease(zip_path, extract_dir):
        try:
            zip_path.write_bytes(build_demo_zip())
            async with session_scope() as db:
                actor_id = await _actor_id(db)
                problem = (
                    await db.execute(select(Problem).where(Problem.slug == DEMO_SLUG))
                ).scalar_one_or_none()
                if problem is None:
                    problem = await problem_service.create_problem(
                        db,
                        body=problem_service.CreateProblemRequest(
                            title=DEMO_TITLE,
                            slug=DEMO_SLUG,
                            difficulty="easy",
                            visibility="public",
                            tags=["入门", "模拟"],
                        ),
                        actor_id=actor_id,
                        request_id="cli.seed-demo",
                    )
                else:
                    await problem_service.patch_problem(
                        db,
                        problem=problem,
                        body=problem_service.UpdateProblemRequest(
                            title=DEMO_TITLE,
                            difficulty="easy",
                            visibility="public",
                            tags=["入门", "模拟"],
                        ),
                        actor_id=actor_id,
                        request_id="cli.seed-demo",
                    )

                # 校验（含 content_hash）在锁外完成
                outcome = validate_package(zip_path, extract_dir)
                async with storage.storage_write_lock():
                    message = await _seed_apply(db, problem, outcome, actor_id)
                    await db.commit()
                print(message)
            return 0
        finally:
            zip_path.unlink(missing_ok=True)
            shutil.rmtree(extract_dir, ignore_errors=True)


async def _seed_apply(
    db: AsyncSession, problem: Problem, outcome: dict[str, Any], actor_id: int | None
) -> str:
    """存储写锁内：复用/发布内容、绑定草稿并发布，返回结果说明。"""
    content_hash = outcome["content_hash"]
    published: ProblemVersion | None = None
    if problem.published_version_id is not None:
        published = await db.get(ProblemVersion, problem.published_version_id)
    if published is not None and published.statement_md == DEMO_STATEMENT:
        suite = (
            (await db.execute(select(TestSuite).where(TestSuite.content_hash == content_hash)))
            .scalars()
            .first()
        )
        if suite is not None and published.test_suite_id == suite.id:
            return f"演示题目 {DEMO_SLUG} 已是最新（v{published.version_no}，套件 {suite.id}）"

    suite = (
        (await db.execute(select(TestSuite).where(TestSuite.content_hash == content_hash)))
        .scalars()
        .first()
    )
    if suite is None:
        storage_key = storage.atomic_publish(outcome["extract_dir"], content_hash)
        suite = TestSuite(
            content_hash=content_hash,
            storage_key=storage_key,
            manifest=outcome["manifest"],
            case_count=outcome["report"]["case_count"],
            file_count=outcome["report"]["file_count"],
            total_bytes=outcome["report"]["total_bytes"],
            created_by=actor_id,
        )
        db.add(suite)
        await db.flush()
        for row in outcome["cases"]:
            db.add(TestCase(test_suite_id=suite.id, **row))
    else:
        storage.atomic_publish(outcome["extract_dir"], content_hash)

    draft = (
        await db.execute(
            select(ProblemVersion).where(
                ProblemVersion.problem_id == problem.id,
                ProblemVersion.status == "draft",
            )
        )
    ).scalar_one_or_none()
    if draft is None:
        draft = await problem_service.create_version(
            db,
            problem=problem,
            body=problem_service.CreateVersionRequest(change_note="演示数据导入"),
            actor_id=actor_id,
            request_id="cli.seed-demo",
        )
    await problem_service.patch_version(
        db,
        version=draft,
        body=problem_service.UpdateVersionRequest(
            statement_md=DEMO_STATEMENT,
            input_spec_md=DEMO_INPUT_SPEC,
            output_spec_md=DEMO_OUTPUT_SPEC,
            hint_md=DEMO_HINT,
            samples=[problem_service.SampleInput.model_validate(s) for s in DEMO_SAMPLES],
            checker="tokens",
            allowed_languages=[
                key for key in problem_service.AVAILABLE_LANGUAGES if supports_language(key)
            ],
            test_suite_id=suite.id,
            change_note="演示数据导入",
        ),
        actor_id=actor_id,
        request_id="cli.seed-demo",
    )
    await problem_service.publish_version(
        db, version=draft, actor_id=actor_id, request_id="cli.seed-demo"
    )
    return (
        f"演示题目已发布：slug={DEMO_SLUG} problem_id={problem.id} "
        f"version=v{draft.version_no}({draft.id}) suite={suite.id} "
        f"cases={suite.case_count}"
    )


async def gc_test_data(grace_hours: int | None, dry_run: bool) -> int:
    async with session_scope() as db:
        counts = await storage.gc_test_data(db, grace_hours=grace_hours, dry_run=dry_run)
    mode = "（dry-run）" if dry_run else ""
    print(
        f"GC{mode}: tmp={counts['tmp_removed']} "
        f"suites={counts['suites_removed']} content={counts['content_removed']}"
        f"{'（提交失败，文件保留待重试）' if counts.get('commit_failed') else ''}"
    )
    return 0


async def cleanup(dry_run: bool) -> int:
    """按保留期清理过期会话、编译日志与审计记录；可重复执行。"""
    settings = get_settings()
    async with session_scope() as db:
        now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
        session_cutoff = now - timedelta(days=settings.session_retention_days)
        log_cutoff = now - timedelta(days=settings.judge_log_retention_days)
        audit_cutoff = now - timedelta(days=settings.audit_retention_days)
        session_filter = UserSession.expires_at < session_cutoff
        log_filter = (JudgeRun.finished_at < log_cutoff) & JudgeRun.compile_log.is_not(None)
        audit_filter = AuditLog.created_at < audit_cutoff
        if dry_run:
            sessions = (
                await db.execute(
                    select(func.count()).select_from(UserSession).where(session_filter)
                )
            ).scalar_one()
            logs = (
                await db.execute(select(func.count()).select_from(JudgeRun).where(log_filter))
            ).scalar_one()
            audits = (
                await db.execute(select(func.count()).select_from(AuditLog).where(audit_filter))
            ).scalar_one()
            await db.rollback()
        else:
            sessions = int(
                getattr(await db.execute(delete(UserSession).where(session_filter)), "rowcount", 0)
                or 0
            )
            logs = int(
                getattr(
                    await db.execute(
                        update(JudgeRun)
                        .where(log_filter)
                        .values(compile_log=None, compile_log_truncated=True)
                    ),
                    "rowcount",
                    0,
                )
                or 0
            )
            audits = int(
                getattr(await db.execute(delete(AuditLog).where(audit_filter)), "rowcount", 0) or 0
            )
    mode = "（dry-run）" if dry_run else ""
    print(f"cleanup{mode}: sessions={sessions} compile_logs={logs} audit_logs={audits}")
    return 0


def _prompt_password(prompt: str = "密码: ") -> str:
    password = getpass.getpass(prompt)
    if len(password) < PASSWORD_MIN_LENGTH:
        raise SystemExit(f"密码至少 {PASSWORD_MIN_LENGTH} 位")
    return password


async def init_admin(force: bool) -> int:
    username = input("管理员用户名: ").strip()
    if not username:
        print("用户名不能为空", file=sys.stderr)
        return 1
    password = _prompt_password()
    confirm = _prompt_password("再次输入密码: ")
    if password != confirm:
        print("两次输入的密码不一致", file=sys.stderr)
        return 1

    async with session_scope() as db:
        existing = (
            await db.execute(select(User).where(User.username == username.lower()))
        ).scalar_one_or_none()
        if existing is not None:
            if existing.role == "admin" and not force:
                print(
                    f"用户 {existing.username} 已是管理员（如需重置密码请使用 issue-reset-token）"
                )
                return 0
            if force:
                await auth_service.set_password(db, existing, password)
                existing.role = "admin"
                existing.status = "active"
                await auth_service.revoke_all_sessions(db, existing.id)
                print(f"已重置管理员 {existing.username} 的密码并撤销其会话")
                return 0
            print(f"用户 {existing.username} 已存在且不是管理员，拒绝覆盖", file=sys.stderr)
            return 1
        user = await auth_service.create_user(
            db, username=username, password=password, nickname=username, role="admin"
        )
        print(f"已创建管理员 {user.username} (id={user.id})")
    return 0


async def set_status(username: str, status: str) -> int:
    async with session_scope() as db:
        user = (
            await db.execute(select(User).where(User.username == username.lower()))
        ).scalar_one_or_none()
        if user is None:
            print(f"用户 {username} 不存在", file=sys.stderr)
            return 1
        user.status = status
        if status == "disabled":
            await auth_service.revoke_all_sessions(db, user.id)
        print(f"{user.username} -> {status}" + ("（会话已撤销）" if status == "disabled" else ""))
    await contest_standings.invalidate_for_user(user.id)
    return 0


async def issue_reset(username: str) -> int:
    async with session_scope() as db:
        user = (
            await db.execute(select(User).where(User.username == username.lower()))
        ).scalar_one_or_none()
        if user is None:
            print(f"用户 {username} 不存在", file=sys.stderr)
            return 1
        token, expires_at = await auth_service.issue_reset_token(db, user)
        print(f"一次性重置凭据（有效期至 {expires_at.isoformat()}，仅显示一次）：")
        print(token)
        print("用户通过 POST /api/v1/auth/reset-password/complete 使用；成功后撤销其全部会话。")
    return 0


async def rebuild_rankings() -> int:
    """从 PostgreSQL 事实重算练习榜并覆盖 Redis 缓存。"""
    async with session_scope() as db:
        count = await rankings.rebuild_practice_cache(db)
    print(f"rankings rebuilt: {count} entries")
    return 0


async def rebuild_contest_standings(contest_id: int) -> int:
    """从 PostgreSQL 事实重算指定比赛榜并覆盖 Redis 缓存。"""
    from app.services import contest_standings

    async with session_scope() as db:
        count = await contest_standings.rebuild_contest_standings(db, contest_id)
    print(f"contest standings rebuilt: contest={contest_id} entries={count}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli", description="FastAPI OJ 管理命令")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init-admin", help="交互式创建管理员")
    p_init.add_argument("--force", action="store_true", help="已存在时重置其密码并提升为管理员")

    for name in ("disable-user", "enable-user", "issue-reset-token"):
        p = sub.add_parser(name)
        p.add_argument("username")

    sub.add_parser("seed-demo", help="幂等导入演示题目与样例数据包")
    sub.add_parser("rebuild-rankings", help="从数据库重建练习榜缓存")
    p_standings = sub.add_parser("rebuild-contest-standings", help="从数据库重建比赛榜缓存")
    p_standings.add_argument("contest_id", type=int)

    p_gc = sub.add_parser("gc-test-data", help="回收孤立临时文件/测试集/内容目录")
    p_gc.add_argument("--grace-hours", type=int, default=None, help="宽限期小时数（默认取配置）")
    p_gc.add_argument("--dry-run", action="store_true", help="只统计不删除")

    p_cleanup = sub.add_parser("cleanup", help="按保留期清理会话、编译日志与审计记录")
    p_cleanup.add_argument("--dry-run", action="store_true", help="只统计不删除")

    args = parser.parse_args(argv)

    try:
        if args.command == "init-admin":
            return asyncio.run(init_admin(args.force))
        if args.command == "disable-user":
            return asyncio.run(set_status(args.username, "disabled"))
        if args.command == "enable-user":
            return asyncio.run(set_status(args.username, "active"))
        if args.command == "issue-reset-token":
            return asyncio.run(issue_reset(args.username))
        if args.command == "seed-demo":
            return asyncio.run(seed_demo())
        if args.command == "rebuild-rankings":
            return asyncio.run(rebuild_rankings())
        if args.command == "rebuild-contest-standings":
            return asyncio.run(rebuild_contest_standings(args.contest_id))
        if args.command == "gc-test-data":
            return asyncio.run(gc_test_data(args.grace_hours, args.dry_run))
        if args.command == "cleanup":
            return asyncio.run(cleanup(args.dry_run))
    except AppError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
