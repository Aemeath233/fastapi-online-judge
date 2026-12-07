"""账号与会话服务：注册、认证、会话创建/轮换/撤销、密码修改。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import (
    dummy_hash,
    generate_token,
    hash_password,
    token_digest,
    verify_password,
)
from app.models.user import PasswordResetToken, User, UserSession

settings = get_settings()


def normalize_username(username: str) -> str:
    return username.strip().lower()


def _utcnow() -> datetime:
    return datetime.now(UTC)


async def username_taken(db: AsyncSession, username: str) -> bool:
    stmt = select(User.id).where(User.username == normalize_username(username)).limit(1)
    return (await db.execute(stmt)).first() is not None


async def create_user(
    db: AsyncSession,
    *,
    username: str,
    password: str,
    nickname: str | None = None,
    role: str = "user",
    email: str | None = None,
    email_verified_at: datetime | None = None,
) -> User:
    """创建用户；用户名冲突抛 409 USERNAME_TAKEN（含并发唯一性兜底）。"""
    user = User(
        username=normalize_username(username),
        nickname=(nickname or username)[:32],
        password_hash=hash_password(password),
        role=role,
        status="active",
        email=email,
        email_verified_at=email_verified_at,
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        if getattr(getattr(exc.orig, "diag", None), "constraint_name", None) == "users_email_key":
            raise AppError("CONFLICT", "此邮箱已绑定账号，可使用邮箱找回密码", 409) from None
        raise AppError("USERNAME_TAKEN", "用户名已被使用", 409) from None
    return user


async def create_session(
    db: AsyncSession, *, user: User | None = None, pre_session: bool = False
) -> tuple[UserSession, str]:
    """新建会话，返回 (行, 原始令牌)。令牌原文只在本次返回，库里仅存摘要。"""
    token = generate_token()
    if pre_session:
        ttl = timedelta(hours=settings.pre_session_ttl_hours)
        user_id = None
    else:
        if user is None:
            raise ValueError("正式会话必须绑定用户")
        ttl = timedelta(days=settings.session_ttl_days)
        user_id = user.id
    row = UserSession(
        user_id=user_id,
        token_hash=token_digest(token),
        csrf_token=generate_token()[:32],
        expires_at=_utcnow() + ttl,
    )
    db.add(row)
    await db.flush()
    return row, token


async def find_session(db: AsyncSession, token: str) -> UserSession | None:
    stmt = select(UserSession).where(UserSession.token_hash == token_digest(token))
    return (await db.execute(stmt)).scalar_one_or_none()


# 会话有效性状态（读取 CSRF、认证与写请求共用同一判定）
SESSION_OK = "ok"
SESSION_MISSING = "missing"
SESSION_EXPIRED = "expired"
SESSION_INVALID_USER = "invalid_user"


async def evaluate_session(db: AsyncSession, row: UserSession | None) -> tuple[str, User | None]:
    """统一的会话有效性判定：不存在 / 过期 / 用户失效 / 有效。

    返回 (状态, 正式会话对应的活跃用户或 None)。不修改数据库。
    """
    if row is None:
        return SESSION_MISSING, None
    if row.expires_at <= _utcnow():
        return SESSION_EXPIRED, None
    if row.user_id is not None:
        user = await db.get(User, row.user_id)
        if user is None or user.status == "disabled":
            # 禁用账号的会话应已被撤销；此处兜底视为失效
            return SESSION_INVALID_USER, None
        return SESSION_OK, user
    return SESSION_OK, None


async def delete_session(db: AsyncSession, session: UserSession) -> None:
    await db.delete(session)
    await db.flush()


async def revoke_all_sessions(db: AsyncSession, user_id: int) -> None:
    await db.execute(delete(UserSession).where(UserSession.user_id == user_id))
    await db.flush()


async def list_active_sessions(db: AsyncSession, user_id: int) -> list[UserSession]:
    """返回指定用户当前未过期的正式会话，按最近活跃倒序排列。"""
    db_now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
    stmt = (
        select(UserSession)
        .where(UserSession.user_id == user_id, UserSession.expires_at > db_now)
        .order_by(UserSession.last_seen_at.desc(), UserSession.id.desc())
    )
    return list((await db.execute(stmt)).scalars().all())


async def revoke_other_sessions(db: AsyncSession, user_id: int, current_session_id: int) -> int:
    """撤销除当前会话外的全部本人会话，返回被撤销数量。"""
    stmt = (
        delete(UserSession)
        .where(UserSession.user_id == user_id, UserSession.id != current_session_id)
        .returning(UserSession.id)
    )
    revoked_ids = list((await db.execute(stmt)).scalars().all())
    await db.flush()
    return len(revoked_ids)


async def revoke_session_by_id(
    db: AsyncSession, user_id: int, session_id: int, current_session_id: int
) -> None:
    """按编号撤销本人非当前会话；指向当前会话抛 409，不存在或非本人抛 404。"""
    if session_id == current_session_id:
        raise AppError("CONFLICT", "当前会话请使用退出登录", 409)
    stmt = (
        delete(UserSession)
        .where(UserSession.user_id == user_id, UserSession.id == session_id)
        .returning(UserSession.id)
    )
    revoked_ids = list((await db.execute(stmt)).scalars().all())
    await db.flush()
    if not revoked_ids:
        raise AppError("NOT_FOUND", "会话不存在", 404)


async def authenticate(db: AsyncSession, *, username: str, password: str) -> User:
    """先验密码（API_CONTRACT §3.2）：错误统一 401；密码正确但禁用 → 403。"""
    # Keep successful authentication and session creation ordered against revocations.
    stmt = (
        select(User)
        .where(User.username == normalize_username(username))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    user = (await db.execute(stmt)).scalar_one_or_none()
    if user is None:
        # 仍执行一次哈希以平滑时序
        verify_password(dummy_hash(), password)
        raise AppError("INVALID_CREDENTIALS", "用户名或密码错误", 401)
    if not verify_password(user.password_hash, password):
        raise AppError("INVALID_CREDENTIALS", "用户名或密码错误", 401)
    if user.status == "disabled":
        raise AppError("ACCOUNT_DISABLED", "账号已被禁用，请联系管理员", 403)
    return user


async def set_password(db: AsyncSession, user: User, new_password: str) -> None:
    user.password_hash = hash_password(new_password)
    await db.flush()


async def change_password(
    db: AsyncSession, *, user: User, current_password: str, new_password: str
) -> None:
    current = await db.get(User, user.id, with_for_update=True, populate_existing=True)
    if current is None or current.status != "active":
        raise AppError("SESSION_EXPIRED", "会话已过期或已撤销，请重新登录", 401)
    if not verify_password(current.password_hash, current_password):
        raise AppError("INVALID_CREDENTIALS", "当前密码不正确", 401)
    await set_password(db, current, new_password)
    await revoke_all_sessions(db, current.id)


async def issue_reset_token(
    db: AsyncSession, user: User, *, ttl_hours: int = 24
) -> tuple[str, datetime]:
    token = generate_token()
    expires_at = _utcnow() + timedelta(hours=ttl_hours)
    db.add(
        PasswordResetToken(user_id=user.id, token_hash=token_digest(token), expires_at=expires_at)
    )
    await db.flush()
    return token, expires_at


async def complete_reset(db: AsyncSession, *, token: str, new_password: str) -> User:
    """原子消费重置凭据（R2）：锁行 → 用数据库时间重新校验 → 同事务写入。

    锁顺序：password_reset_tokens → users → user_sessions（本仓库唯一消费点，
    全部按此顺序获取锁，并发下不会与其它路径交叉死锁）。
    受影响行或更新异常由调用方事务回滚，不会产生部分状态。
    """
    stmt = (
        select(PasswordResetToken)
        .where(PasswordResetToken.token_hash == token_digest(token))
        .with_for_update()
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    # 锁定后再取当前时间：必须用 clock_timestamp()——now() 是事务开始时间，
    # 若锁等待期间有效期届满，事务开始时间早于届满时刻，会放行已过期凭据；
    # clock_timestamp() 返回取值时的真实墙钟时间，锁等待时长纳入过期判断
    db_now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
    if row is None or row.used_at is not None or row.expires_at <= db_now:
        raise AppError(
            "VALIDATION_ERROR",
            "重置凭据无效或已过期",
            422,
            details={"fields": [{"field": "body.token", "message": "无效或已过期"}]},
        )
    user = await db.get(User, row.user_id, with_for_update=True, populate_existing=True)
    if user is None:
        raise AppError(
            "VALIDATION_ERROR",
            "重置凭据无效或已过期",
            422,
            details={"fields": [{"field": "body.token", "message": "无效或已过期"}]},
        )
    row.used_at = db_now
    await set_password(db, user, new_password)
    await revoke_all_sessions(db, user.id)
    return user
