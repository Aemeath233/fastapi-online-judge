"""用户资料路由（§3.2）：本人资料读写与公开主页。"""

from __future__ import annotations

from fastapi import APIRouter, Response
from sqlalchemy import select, text

from app.api.deps import CurrentUser, DbSession
from app.core.errors import AppError
from app.models.user import User
from app.schemas.user import (
    MeResponse,
    PublicProfile,
    SolvedProblemItem,
    SolvedProblemsResponse,
    SubmissionActivityResponse,
    UpdateMeRequest,
)
from app.schemas.user import User as UserSchema
from app.services import language_service
from app.services import stats as stats_service

router = APIRouter(prefix="/users", tags=["users"])


def _to_me(user: User, own: stats_service.PublicPracticeStats) -> MeResponse:
    return MeResponse(user=UserSchema.model_validate(user), own_stats=own)


@router.get("/me", response_model=MeResponse)
async def get_me(db: DbSession, user: CurrentUser) -> MeResponse:
    return _to_me(user, await stats_service.own_stats(db, user.id))


@router.get(
    "/me/activity",
    response_model=SubmissionActivityResponse,
    responses={
        200: {
            "headers": {
                "Cache-Control": {"schema": {"type": "string", "example": "private, no-store"}}
            }
        }
    },
)
async def get_my_activity(
    db: DbSession, user: CurrentUser, response: Response
) -> SubmissionActivityResponse:
    response.headers["Cache-Control"] = "private, no-store"
    return await stats_service.submission_activity(db, user.id)


@router.patch("/me", response_model=MeResponse)
async def update_me(body: UpdateMeRequest, db: DbSession, user: CurrentUser) -> MeResponse:
    fields = body.model_fields_set
    if "nickname" in fields:
        if body.nickname is None:
            raise AppError(
                "VALIDATION_ERROR",
                "昵称不能为空",
                422,
                details={"fields": [{"field": "body.nickname", "message": "昵称不能为空"}]},
            )
        user.nickname = body.nickname
    if "default_language" in fields:
        if body.default_language is not None:
            enabled = await language_service.enabled_keys(db)
            if body.default_language not in enabled:
                raise AppError(
                    "VALIDATION_ERROR",
                    "所选默认语言不可用",
                    422,
                    details={
                        "fields": [
                            {"field": "body.default_language", "message": "所选默认语言不可用"}
                        ]
                    },
                )
        user.default_language = body.default_language
    for attr in ("bio", "organization", "website", "avatar_color"):
        if attr in fields:
            setattr(user, attr, getattr(body, attr))
    if fields:
        db.add(user)
        await db.commit()
        await db.refresh(user)
    return _to_me(user, await stats_service.own_stats(db, user.id))


@router.get("/{username}", response_model=PublicProfile)
async def get_profile(username: str, db: DbSession) -> PublicProfile:
    stmt = select(User).where(User.username == username.strip().lower())
    user = (await db.execute(stmt)).scalar_one_or_none()
    if user is None or user.status != "active" or user.role != "user":
        raise AppError("NOT_FOUND", "用户不存在", 404)
    return PublicProfile(
        user=UserSchema.model_validate(user),
        stats=await stats_service.public_practice_stats(db, user.id),
    )


@router.get("/{username}/solved", response_model=SolvedProblemsResponse)
async def get_solved_problems(username: str, db: DbSession) -> SolvedProblemsResponse:
    stmt = select(User).where(User.username == username.strip().lower())
    user = (await db.execute(stmt)).scalar_one_or_none()
    if user is None or user.status != "active" or user.role != "user":
        raise AppError("NOT_FOUND", "用户不存在", 404)
    rows = (
        await db.execute(
            text(
                """
                SELECT p.id, p.slug, p.title, min(s.submitted_at) AS first_ac_at
                FROM submissions s
                JOIN judge_runs r ON r.id = s.effective_run_id AND r.verdict = 'AC'
                JOIN problems p ON p.id = s.problem_id
                WHERE s.user_id = :user_id AND s.context = 'practice'
                  AND p.visibility = 'public' AND p.status = 'published'
                GROUP BY p.id, p.slug, p.title
                ORDER BY first_ac_at DESC, p.id
                """
            ),
            {"user_id": user.id},
        )
    ).all()
    return SolvedProblemsResponse(
        items=[
            SolvedProblemItem(
                id=row.id, slug=row.slug, title=row.title, first_ac_at=row.first_ac_at
            )
            for row in rows
        ],
        total=len(rows),
    )
