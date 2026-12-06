"""比赛公开接口与比赛提交（API_CONTRACT §7，P5）。"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Header, Query, Request, Response
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbSession, get_optional_user
from app.core.errors import AppError
from app.models import Contest, ContestProblem, JudgeRun, LanguageProfile, Submission, User
from app.schemas.common import Page, parse_positive_big_id
from app.schemas.contest import (
    ContestDetail,
    ContestListItem,
    ContestProblemDetail,
    ContestProblemListResponse,
    ContestStandingsResponse,
    ContestSubmissionCreate,
)
from app.schemas.submission import (
    SubmissionAccepted,
    SubmissionDetail,
    SubmissionSource,
    SubmissionSummary,
)
from app.services import contest_service, contest_standings, submission_service
from app.services.attachments import attachment_response
from app.services.submission_service import validate_idempotency_key

router = APIRouter(prefix="/contests", tags=["contests"])


async def _load_contest(db: DbSession, contest_id: str) -> Contest:
    return await contest_service._get_contest(db, contest_id)


async def _db_now(db: DbSession):
    return (await db.execute(select(func.clock_timestamp()))).scalar_one()


@router.get("", response_model=Page[ContestListItem])
async def list_contests(
    request: Request,
    db: DbSession,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    phase: Annotated[Literal["upcoming", "running", "ended"] | None, Query()] = None,
    status_: Annotated[
        Literal["upcoming", "running", "ended"] | None, Query(alias="status")
    ] = None,
) -> Page[ContestListItem]:
    viewer = await get_optional_user(request, db)
    filter_phase = phase or status_
    items, total = await contest_service.list_public_contests(
        db, viewer, page=page, page_size=page_size, phase=filter_phase
    )
    return Page(items=items, total=total, page=page, page_size=page_size)


@router.get("/{contest_id}", response_model=ContestDetail)
async def get_contest(contest_id: str, request: Request, db: DbSession) -> ContestDetail:
    viewer = await get_optional_user(request, db)
    return await contest_service.public_contest(db, contest_id, viewer)


@router.post("/{contest_id}/registration", response_model=ContestDetail, status_code=201)
async def register_contest(
    contest_id: str, request: Request, db: DbSession, user: CurrentUser
) -> ContestDetail:
    contest = await _load_contest(db, contest_id)
    contest = await contest_service.register_contest(db, contest=contest, user=user)
    await db.commit()
    await contest_standings.invalidate_contest_standings(contest.id)
    return await contest_service.contest_detail(db, contest, user, await _db_now(db))


@router.delete("/{contest_id}/registration", status_code=204)
async def unregister_contest(contest_id: str, db: DbSession, user: CurrentUser) -> None:
    contest = await _load_contest(db, contest_id)
    await contest_service.unregister_contest(db, contest=contest, user=user)
    await db.commit()
    await contest_standings.invalidate_contest_standings(contest.id)


@router.get("/{contest_id}/problems", response_model=ContestProblemListResponse)
async def list_contest_problems(
    contest_id: str, request: Request, db: DbSession
) -> ContestProblemListResponse:
    viewer = await get_optional_user(request, db)
    contest = await _load_contest(db, contest_id)
    return await contest_service.contest_problems(db, contest=contest, viewer=viewer)


@router.get("/{contest_id}/problems/{label}", response_model=ContestProblemDetail)
async def get_contest_problem(
    contest_id: str, label: str, request: Request, db: DbSession
) -> ContestProblemDetail:
    viewer = await get_optional_user(request, db)
    contest = await _load_contest(db, contest_id)
    return await contest_service.contest_problem_detail(
        db, contest=contest, label=label, viewer=viewer
    )


@router.get(
    "/{contest_id}/problems/{label}/attachments/{version_id}/{filename}", response_class=Response
)
async def get_contest_attachment(
    contest_id: str, label: str, version_id: str, filename: str, request: Request, db: DbSession
) -> Response:
    try:
        version = parse_positive_big_id(version_id)
        viewer = await get_optional_user(request, db)
        contest = await _load_contest(db, contest_id)
        bound = await contest_service.contest_attachment_version(
            db, contest=contest, label=label, viewer=viewer
        )
    except ValueError:
        raise AppError("NOT_FOUND", "附件不存在", 404) from None
    except AppError as exc:
        if exc.status_code not in (401, 403, 404):
            raise
        raise AppError("NOT_FOUND", "附件不存在", 404) from None
    if bound is None or bound != version:
        raise AppError("NOT_FOUND", "附件不存在", 404)
    return await attachment_response(db, bound, filename)


@router.post("/{contest_id}/submissions", response_model=SubmissionAccepted, status_code=202)
async def create_contest_submission(
    contest_id: str,
    payload: ContestSubmissionCreate,
    db: DbSession,
    user: CurrentUser,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> SubmissionAccepted:
    key = validate_idempotency_key(idempotency_key)
    contest = await _load_contest(db, contest_id)
    return await contest_service.accept_contest_submission(
        db,
        user,
        contest=contest,
        problem_label=payload.problem_label,
        language_key=payload.language_key,
        source_code=payload.source_code,
        idempotency_key=key,
    )


@router.get("/{contest_id}/submissions", response_model=Page[SubmissionSummary])
async def list_contest_submissions(
    contest_id: str,
    request: Request,
    db: DbSession,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    username: Annotated[str | None, Query(max_length=32)] = None,
    problem_label: Annotated[str | None, Query(pattern=r"^[A-Z0-9]{1,8}$")] = None,
) -> Page[SubmissionSummary]:
    viewer = await get_optional_user(request, db)
    contest = await _load_contest(db, contest_id)
    if contest.status == "draft":
        raise AppError("NOT_FOUND", "比赛不存在", 404)
    now = await _db_now(db)
    if now < contest.start_at:
        raise AppError("CONTEST_NOT_STARTED", "比赛尚未开始", 403)
    if viewer is None:
        raise AppError("AUTH_REQUIRED", "请先登录", 401)
    stmt = select(Submission).where(
        Submission.context == "contest", Submission.contest_id == contest.id
    )
    if problem_label is not None:
        binding = select(ContestProblem.id).where(
            ContestProblem.contest_id == contest.id, ContestProblem.label == problem_label
        )
        stmt = stmt.where(Submission.contest_problem_id == binding.scalar_subquery())
    if viewer.role != "admin":
        stmt = stmt.where(Submission.user_id == viewer.id)
    elif username:
        owner = (
            await db.execute(select(User).where(User.username == username))
        ).scalar_one_or_none()
        if owner is None:
            return Page(items=[], total=0, page=page, page_size=page_size)
        stmt = stmt.where(Submission.user_id == owner.id)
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


async def _load_contest_submission(
    db: DbSession, contest: Contest, submission_id: str, viewer: User | None
) -> Submission:
    try:
        sid = parse_positive_big_id(submission_id)
    except ValueError:
        raise AppError("NOT_FOUND", "提交不存在", 404) from None
    submission = await submission_service.load_submission(db, sid)
    if submission is None or submission.contest_id != contest.id or submission.context != "contest":
        raise AppError("NOT_FOUND", "提交不存在", 404)
    if viewer is None or (viewer.id != submission.user_id and viewer.role != "admin"):
        raise AppError("NOT_FOUND", "提交不存在", 404)
    return submission


@router.get(
    "/{contest_id}/submissions/{submission_id}",
    response_model=SubmissionSummary | SubmissionDetail,
)
async def get_contest_submission(
    contest_id: str, submission_id: str, request: Request, db: DbSession
) -> SubmissionSummary | SubmissionDetail:
    viewer = await get_optional_user(request, db)
    contest = await _load_contest(db, contest_id)
    if contest.status == "draft":
        raise AppError("NOT_FOUND", "比赛不存在", 404)
    now = await _db_now(db)
    if now < contest.start_at and (viewer is None or viewer.role != "admin"):
        raise AppError("CONTEST_NOT_STARTED", "比赛尚未开始", 403)
    submission = await _load_contest_submission(db, contest, submission_id, viewer)
    current = (
        await db.get(JudgeRun, submission.current_run_id) if submission.current_run_id else None
    )
    if current is None:
        raise AppError("NOT_FOUND", "提交不存在", 404)
    return await submission_service.detail_for(db, submission, current, is_author_or_admin=True)


@router.get("/{contest_id}/submissions/{submission_id}/source", response_model=SubmissionSource)
async def get_contest_submission_source(
    contest_id: str, submission_id: str, request: Request, db: DbSession
) -> SubmissionSource:
    viewer = await get_optional_user(request, db)
    contest = await _load_contest(db, contest_id)
    if contest.status == "draft":
        raise AppError("NOT_FOUND", "比赛不存在", 404)
    submission = await _load_contest_submission(db, contest, submission_id, viewer)
    if submission.current_run_id is None:
        raise AppError("NOT_FOUND", "提交不存在", 404)
    current = await db.get(JudgeRun, submission.current_run_id)
    if current is None:
        raise AppError("NOT_FOUND", "提交不存在", 404)
    profile = await db.get(LanguageProfile, submission.language_profile_id)
    return SubmissionSource(
        submission_id=submission.id,
        language_key=profile.language_key if profile else "",
        source_code=submission.source_code,
    )


@router.get("/{contest_id}/standings", response_model=ContestStandingsResponse)
async def get_contest_standings(
    contest_id: str,
    db: DbSession,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ContestStandingsResponse:
    contest = await _load_contest(db, contest_id)
    if contest.status == "draft":
        raise AppError("NOT_FOUND", "比赛不存在", 404)
    if contest.status == "cancelled":
        raise AppError("NOT_FOUND", "比赛不存在", 404)
    now = await _db_now(db)
    if now < contest.start_at:
        raise AppError("CONTEST_NOT_STARTED", "比赛尚未开始", 403)
    standings = await contest_standings.get_standings(db, contest, page=page, page_size=page_size)
    standings.phase = contest_service.phase_of(contest, now)
    return standings


__all__ = ["router"]
