"""用户资料路由（§3.2）：本人资料读写与公开主页。"""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.core.errors import AppError
from app.models.user import User
from app.schemas.user import MeResponse, PublicProfile, UpdateMeRequest
from app.schemas.user import User as UserSchema
from app.services import stats as stats_service

router = APIRouter(prefix="/users", tags=["users"])


def _to_me(user: User) -> MeResponse:
    return MeResponse(user=UserSchema.model_validate(user), own_stats=stats_service.empty_stats())


@router.get("/me", response_model=MeResponse)
async def get_me(user: CurrentUser) -> MeResponse:
    return _to_me(user)


@router.patch("/me", response_model=MeResponse)
async def update_me(body: UpdateMeRequest, db: DbSession, user: CurrentUser) -> MeResponse:
    if body.nickname is not None:
        user.nickname = body.nickname
        db.add(user)
        await db.commit()
    return _to_me(user)


@router.get("/{username}", response_model=PublicProfile)
async def get_profile(username: str, db: DbSession) -> PublicProfile:
    stmt = select(User).where(User.username == username.strip().lower())
    user = (await db.execute(stmt)).scalar_one_or_none()
    if user is None or user.status != "active":
        raise AppError("NOT_FOUND", "用户不存在", 404)
    return PublicProfile(user=UserSchema.model_validate(user), stats=stats_service.empty_stats())
