"""管理路由：账号管理（P1 最小集）。

非管理员（含匿名）访问任何 /admin/* 一律 404（§1.8）。
凭据发放的 HTTP 接口契约见 API_CONTRACT §3.3。
"""

from __future__ import annotations

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.api.deps import AdminUser, DbSession
from app.core.errors import AppError
from app.models.user import User
from app.schemas.auth import AdminResetCredentialsResponse, AdminUserActionResponse
from app.schemas.common import Page, parse_positive_big_id
from app.schemas.user import User as UserDTO
from app.services import auth_service, contest_standings, rankings

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/users", response_model=Page[UserDTO])
async def list_users(
    db: DbSession,
    _: AdminUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    q: str | None = Query(default=None, max_length=32),
) -> Page[UserDTO]:
    stmt = select(User)
    count_stmt = select(func.count()).select_from(User)
    if q:
        pattern = f"%{q.strip().lower()}%"
        stmt = stmt.where(User.username.like(pattern))
        count_stmt = count_stmt.where(User.username.like(pattern))
    total = (await db.execute(count_stmt)).scalar_one()
    rows = (
        (await db.execute(stmt.order_by(User.id).offset((page - 1) * page_size).limit(page_size)))
        .scalars()
        .all()
    )
    return Page[UserDTO](
        items=[UserDTO.model_validate(r) for r in rows],
        page=page,
        page_size=page_size,
        total=total,
    )


async def _get_user(db: DbSession, user_id: str) -> User:
    try:
        target_id = parse_positive_big_id(user_id)
    except ValueError:
        raise AppError("NOT_FOUND", "用户不存在", 404) from None
    user = await db.get(User, target_id)
    if user is None:
        raise AppError("NOT_FOUND", "用户不存在", 404)
    return user


@router.post("/users/{user_id}/disable", response_model=AdminUserActionResponse)
async def disable_user(user_id: str, db: DbSession, _: AdminUser) -> AdminUserActionResponse:
    user = await _get_user(db, user_id)
    user.status = "disabled"
    await auth_service.revoke_all_sessions(db, user.id)
    await db.commit()
    await rankings.invalidate_practice_cache()
    await contest_standings.invalidate_for_user(user.id)
    return AdminUserActionResponse(user_id=str(user.id), status="disabled")


@router.post("/users/{user_id}/enable", response_model=AdminUserActionResponse)
async def enable_user(user_id: str, db: DbSession, _: AdminUser) -> AdminUserActionResponse:
    user = await _get_user(db, user_id)
    user.status = "active"
    await db.commit()
    await rankings.invalidate_practice_cache()
    await contest_standings.invalidate_for_user(user.id)
    return AdminUserActionResponse(user_id=str(user.id), status="active")


@router.post("/users/{user_id}/reset-credentials", response_model=AdminResetCredentialsResponse)
async def reset_credentials(
    user_id: str, db: DbSession, _: AdminUser
) -> AdminResetCredentialsResponse:
    user = await _get_user(db, user_id)
    token, expires_at = await auth_service.issue_reset_token(db, user)
    await db.commit()
    return AdminResetCredentialsResponse(token=token, expires_at=expires_at)
