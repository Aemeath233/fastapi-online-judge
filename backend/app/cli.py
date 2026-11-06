"""管理 CLI：管理员初始化、禁用/启用账号、发放一次性重置凭据。

用法：
    uv run python -m app.cli init-admin
    uv run python -m app.cli disable-user <username>
    uv run python -m app.cli enable-user <username>
    uv run python -m app.cli issue-reset-token <username>
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import sys

from sqlalchemy import select

from app.core.db import session_scope
from app.core.errors import AppError
from app.core.security import PASSWORD_MIN_LENGTH
from app.models.user import User
from app.services import auth_service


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli", description="FastAPI OJ 管理命令")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init-admin", help="交互式创建管理员")
    p_init.add_argument("--force", action="store_true", help="已存在时重置其密码并提升为管理员")

    for name in ("disable-user", "enable-user", "issue-reset-token"):
        p = sub.add_parser(name)
        p.add_argument("username")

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
    except AppError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
