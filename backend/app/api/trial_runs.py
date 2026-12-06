"""Practice trial endpoints."""

from uuid import UUID

from fastapi import APIRouter, Response
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.core.errors import AppError
from app.core.ratelimit import enforce_rate_limit
from app.models import Problem, ProblemVersion
from app.schemas.trial_run import TrialRunAccepted, TrialRunRequest, TrialRunResult
from app.services import language_service, trial_runs
from app.services.practice_queries import public_problem_filter
from app.services.source_validation import require_problem_version, validate_source

router = APIRouter(tags=["trial-runs"])


@router.post("/problems/{slug}/trial-runs", response_model=TrialRunAccepted, status_code=202)
async def start_trial(
    slug: str,
    body: TrialRunRequest,
    response: Response,
    db: DbSession,
    user: CurrentUser,
) -> TrialRunAccepted:
    version = await db.scalar(
        select(ProblemVersion)
        .join(Problem, Problem.published_version_id == ProblemVersion.id)
        .where(Problem.slug == slug, public_problem_filter(), ProblemVersion.status == "published")
    )
    if version is None:
        raise AppError("PROBLEM_NOT_PUBLISHED", "题目不存在或未发布", 404)
    require_problem_version(body.problem_version_id, version.id)
    profile = await language_service.require_enabled(db, body.language_key)
    validate_source(body.source_code, profile.source_max_bytes)
    if len(body.custom_input.encode()) > 16384:
        raise AppError("VALIDATION_ERROR", "自定义输入限 16 KiB", 422)
    if body.mode == "samples" and not version.samples:
        raise AppError("VALIDATION_ERROR", "此题没有公开样例，可以使用自定义输入", 422)
    if body.sample_ordinal is not None and (
        body.mode != "samples"
        or not any(sample.get("ordinal") == body.sample_ordinal for sample in version.samples)
    ):
        raise AppError("VALIDATION_ERROR", "选择的样例不可用", 422)
    await db.commit()
    await enforce_rate_limit(f"trial:u:{user.id}:minute", 6, 60)
    id_ = await trial_runs.enqueue_trial(
        owner_id=user.id,
        profile_id=profile.id,
        version_id=version.id,
        mode=body.mode,
        source=body.source_code,
        custom_input=body.custom_input if body.mode == "custom" else "",
        sample_ordinal=body.sample_ordinal,
    )
    response.headers["Cache-Control"] = "private, no-store"
    return TrialRunAccepted(id=id_)


@router.get("/trial-runs/{trial_id}", response_model=TrialRunResult)
async def get_trial(trial_id: UUID, response: Response, user: CurrentUser) -> TrialRunResult:
    response.headers["Cache-Control"] = "private, no-store"
    return await trial_runs.read_trial(trial_id, user.id)
