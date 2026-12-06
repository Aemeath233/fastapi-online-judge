"""提交与评测读取接口（API_CONTRACT §5/§6；提交执行在 Worker）。

P3 只交付最小提交受理与只读结果查询；编辑器、保存草稿与轮询体验归入 P4。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Header, Query, Request
from sqlalchemy import and_, func, or_, select
from starlette.responses import StreamingResponse

from app.api.deps import CurrentUser, DbSession, get_optional_user
from app.api.submission_stream import submission_progress_response
from app.core.errors import AppError
from app.models import JudgeRun, LanguageProfile, Problem, Submission, User
from app.schemas.common import Page, parse_positive_big_id
from app.schemas.submission import (
    Language,
    LanguageListResponse,
    RunInfo,
    SubmissionAccepted,
    SubmissionCreate,
    SubmissionDetail,
    SubmissionSource,
    SubmissionSummary,
)
from app.services import language_service, submission_service

router = APIRouter(prefix="/submissions", tags=["submissions"])
meta_router = APIRouter(prefix="/languages", tags=["languages"])


@meta_router.get("", response_model=LanguageListResponse)
async def list_languages(db: DbSession) -> LanguageListResponse:
    rows = (await db.execute(select(LanguageProfile).order_by(LanguageProfile.id))).scalars().all()
    return LanguageListResponse(
        items=[
            Language(
                language_key=row.language_key,
                display_name=row.display_name,
                profile_version=row.profile_version,
                environment_version=row.environment_version,
                enabled=language_service.is_enabled(row),
                source_max_bytes=row.source_max_bytes,
                defaults={k: int(v) for k, v in (row.defaults or {}).items()},
            )
            for row in rows
        ]
    )


@router.post("", response_model=SubmissionAccepted, status_code=202)
async def create_submission(
    payload: SubmissionCreate,
    request: Request,
    db: DbSession,
    user: CurrentUser,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> SubmissionAccepted:
    key = submission_service.validate_idempotency_key(idempotency_key)
    return await submission_service.accept_practice_submission(
        db,
        user,
        problem_id=payload.problem_id,
        problem_version_id=payload.problem_version_id,
        language_key=payload.language_key,
        source_code=payload.source_code,
        idempotency_key=key,
    )


@router.get("", response_model=Page[SubmissionSummary])
async def list_submissions(
    request: Request,
    db: DbSession,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    problem_id: Annotated[str | None, Query()] = None,
    user_id: Annotated[str | None, Query()] = None,
    username: Annotated[str | None, Query(max_length=32)] = None,
    language_key: Annotated[str | None, Query(max_length=32)] = None,
    verdict: Annotated[str | None, Query(max_length=16)] = None,
    mine: Annotated[bool, Query()] = False,
) -> Page[SubmissionSummary]:
    viewer = await get_optional_user(request, db)
    admin = viewer is not None and viewer.role == "admin"
    stmt = (
        select(Submission)
        .join(Problem, Problem.id == Submission.problem_id)
        .join(JudgeRun, JudgeRun.id == Submission.current_run_id)
        .join(User, User.id == Submission.user_id)
        .where(Submission.context == "practice")
    )
    if mine:
        if viewer is None:
            raise AppError("AUTH_REQUIRED", "请先登录", 401)
        stmt = stmt.where(Submission.user_id == viewer.id)
    else:
        stmt = stmt.where(User.role == "user")
        if not admin:
            public = and_(Problem.visibility == "public", Problem.status == "published")
            stmt = stmt.where(or_(public, Submission.user_id == viewer.id) if viewer else public)
    if problem_id:
        try:
            stmt = stmt.where(Submission.problem_id == parse_positive_big_id(problem_id))
        except ValueError:
            raise AppError("VALIDATION_ERROR", "题目编号格式无效", 422) from None
    if user_id:
        try:
            stmt = stmt.where(Submission.user_id == parse_positive_big_id(user_id))
        except ValueError:
            raise AppError("VALIDATION_ERROR", "用户编号格式无效", 422) from None
    if username:
        stmt = stmt.where(User.username == username)
    if language_key:
        stmt = stmt.where(
            Submission.language_profile_id
            == select(LanguageProfile.id)
            .where(LanguageProfile.language_key == language_key)
            .scalar_subquery()
        )
    if verdict:
        stmt = stmt.where(JudgeRun.verdict == verdict)

    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (
        (
            await db.execute(
                stmt.order_by(Submission.submitted_at.desc(), Submission.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    run_ids = [submission.current_run_id for submission in rows if submission.current_run_id]
    runs = (
        {
            run.id: run
            for run in (
                await db.execute(select(JudgeRun).where(JudgeRun.id.in_(run_ids)))
            ).scalars()
        }
        if run_ids
        else {}
    )
    items = await submission_service.summaries_for(
        db,
        [
            (submission, runs[submission.current_run_id])
            for submission in rows
            if submission.current_run_id in runs
        ],
    )
    return Page(items=items, total=total, page=page, page_size=page_size)


def _can_read_detail(viewer: User | None, submission: Submission) -> bool:
    return viewer is not None and (viewer.id == submission.user_id or viewer.role == "admin")


async def _load_or_404(db: DbSession, submission_id: str) -> Submission:
    try:
        sid = parse_positive_big_id(submission_id)
    except ValueError:
        raise AppError("NOT_FOUND", "提交不存在", 404) from None
    submission = await submission_service.load_submission(db, sid)
    if submission is None or submission.context != "practice":
        raise AppError("NOT_FOUND", "提交不存在", 404)
    return submission


@router.get("/{submission_id}", response_model=SubmissionSummary | SubmissionDetail)
async def get_submission(
    submission_id: str, request: Request, db: DbSession
) -> SubmissionSummary | SubmissionDetail:
    viewer = await get_optional_user(request, db)
    submission = await _load_or_404(db, submission_id)
    current = (
        await db.get(JudgeRun, submission.current_run_id) if submission.current_run_id else None
    )
    if current is None:
        raise AppError("NOT_FOUND", "提交不存在", 404)
    if _can_read_detail(viewer, submission):
        return await submission_service.detail_for(db, submission, current, is_author_or_admin=True)
    # 匿名与非作者：仅普通账号的公开练习题摘要。
    owner = await db.get(User, submission.user_id)
    if owner is None or owner.role != "user":
        raise AppError("NOT_FOUND", "提交不存在", 404)
    problem = await db.get(Problem, submission.problem_id)
    if problem is None or problem.visibility != "public" or problem.status != "published":
        raise AppError("NOT_FOUND", "提交不存在", 404)
    return await submission_service.summary_for(db, submission, current)


@router.get(
    "/{submission_id}/stream",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}}},
)
async def stream_submission(submission_id: str, request: Request) -> StreamingResponse:
    """Practice progress for the submission owner or an administrator."""
    return await submission_progress_response(request, submission_id)


@router.get("/{submission_id}/source", response_model=SubmissionSource)
async def get_submission_source(
    submission_id: str, request: Request, db: DbSession
) -> SubmissionSource:
    viewer = await get_optional_user(request, db)
    submission = await _load_or_404(db, submission_id)
    if not _can_read_detail(viewer, submission):
        raise AppError("NOT_FOUND", "提交不存在", 404)
    profile = await db.get(LanguageProfile, submission.language_profile_id)
    return SubmissionSource(
        submission_id=submission.id,
        language_key=profile.language_key if profile else "",
        source_code=submission.source_code,
    )


@router.get("/{submission_id}/runs", response_model=Page[RunInfo])
async def get_submission_runs(
    submission_id: str,
    request: Request,
    db: DbSession,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> Page[RunInfo]:
    viewer = await get_optional_user(request, db)
    submission = await _load_or_404(db, submission_id)
    if not _can_read_detail(viewer, submission):
        raise AppError("NOT_FOUND", "提交不存在", 404)
    runs = await submission_service.load_runs(db, submission.id)
    start = (page - 1) * page_size
    return Page(
        items=[submission_service.run_info(run) for run in runs[start : start + page_size]],
        total=len(runs),
        page=page,
        page_size=page_size,
    )
