"""公开题库接口（API_CONTRACT §4：仅 public+published，私有/草稿/归档统一 404）。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import and_, func, or_, select, text

from app.api.deps import DbSession, get_optional_user
from app.core.errors import AppError
from app.models import JudgeRun, Problem, ProblemTag, ProblemVersion, Submission, Tag, User
from app.schemas.common import Page
from app.schemas.problem import (
    ContextInfo,
    Difficulty,
    Limits,
    PracticeStatus,
    ProblemDetail,
    ProblemListItem,
    TagListResponse,
    VersionRef,
)
from app.schemas.problem import (
    Tag as TagDto,
)
from app.services.problem_service import load_samples, tags_for_problems

tags_router = APIRouter(prefix="/tags", tags=["tags"])
problems_router = APIRouter(prefix="/problems", tags=["problems"])


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _public_filter():
    return and_(
        Problem.visibility == "public",
        Problem.status == "published",
        Problem.published_version_id.is_not(None),
    )


_COMPLETED_VERDICTS = ("AC", "WA", "CE", "TLE", "MLE", "OLE", "RE")


def _practice_exists(user_id: int):
    return (
        select(Submission.id)
        .where(
            Submission.user_id == user_id,
            Submission.problem_id == Problem.id,
            Submission.context == "practice",
        )
        .exists()
    )


def _practice_ac_exists(user_id: int):
    return (
        select(Submission.id)
        .join(JudgeRun, JudgeRun.id == Submission.effective_run_id)
        .where(
            Submission.user_id == user_id,
            Submission.problem_id == Problem.id,
            Submission.context == "practice",
            JudgeRun.verdict == "AC",
        )
        .exists()
    )


@tags_router.get("", response_model=TagListResponse)
async def list_tags(db: DbSession) -> TagListResponse:
    rows = (await db.execute(select(Tag).order_by(Tag.id))).scalars().all()
    return TagListResponse(items=[TagDto(id=t.id, name=t.name) for t in rows])


@problems_router.get("", response_model=Page[ProblemListItem])
async def list_problems(
    db: DbSession,
    request: Request,
    response: Response,
    user: Annotated[User | None, Depends(get_optional_user)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    q: Annotated[str | None, Query(max_length=100)] = None,
    difficulty: Annotated[list[Difficulty] | None, Query()] = None,
    tag: Annotated[list[int] | None, Query()] = None,
    practice_status: Annotated[PracticeStatus | None, Query()] = None,
) -> Page[ProblemListItem]:
    response.headers["Cache-Control"] = "private, no-store"
    if practice_status is not None and user is None:
        if getattr(request.state, "session_error", None) == "expired":
            raise AppError("SESSION_EXPIRED", "会话已过期或已撤销，请重新登录", 401)
        raise AppError("AUTH_REQUIRED", "请先登录", 401)

    # A11R：同一次列表响应的 total、题目行、本人状态与公开计数必须读取同一快照。
    # 身份解析所在的请求事务可能已执行查询（并持久化清理失效会话），先结束它，
    # 再以 REPEATABLE READ 开启列表查询专用事务；快照在第一条列表 SQL 建立。
    if db.in_transaction():
        await db.commit()
    await db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))

    stmt = select(Problem).where(_public_filter())
    if q:
        pattern = f"%{_escape_like(q)}%"
        stmt = stmt.where(
            or_(
                Problem.title.ilike(pattern, escape="\\"),
                Problem.slug.ilike(pattern, escape="\\"),
            )
        )
    if difficulty:
        stmt = stmt.where(Problem.difficulty.in_(difficulty))
    if tag:
        stmt = stmt.where(
            select(ProblemTag.problem_id)
            .where(
                ProblemTag.problem_id == Problem.id,
                ProblemTag.tag_id.in_(tag),
            )
            .exists()
        )
    if practice_status is not None and user is not None:
        has_practice = _practice_exists(user.id)
        has_ac = _practice_ac_exists(user.id)
        if practice_status == "solved":
            stmt = stmt.where(has_ac)
        elif practice_status == "attempted":
            stmt = stmt.where(has_practice, ~has_ac)
        else:
            stmt = stmt.where(~has_practice)

    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (
        (
            await db.execute(
                stmt.order_by(Problem.id).offset((page - 1) * page_size).limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    problem_ids = [p.id for p in rows]
    tag_map = await tags_for_problems(db, problem_ids)

    # 公开通过率：一次按当前页题目聚合，查询次数不随页大小增长。
    public_counts: dict[int, tuple[int, int]] = {}
    if problem_ids:
        count_rows = (
            await db.execute(
                select(
                    Submission.problem_id,
                    func.count(Submission.id).label("submission_count"),
                    func.count(JudgeRun.id)
                    .filter(JudgeRun.verdict == "AC")
                    .label("accepted_count"),
                )
                .join(JudgeRun, JudgeRun.id == Submission.effective_run_id)
                .join(User, User.id == Submission.user_id)
                .join(Problem, Problem.id == Submission.problem_id)
                .where(
                    Submission.problem_id.in_(problem_ids),
                    Submission.context == "practice",
                    JudgeRun.verdict.in_(_COMPLETED_VERDICTS),
                    User.role == "user",
                    User.status == "active",
                    Problem.visibility == "public",
                    Problem.status == "published",
                )
                .group_by(Submission.problem_id)
            )
        ).all()
        public_counts = {
            int(pid): (int(accepted), int(submitted)) for pid, submitted, accepted in count_rows
        }

    # 本人练习状态：按 problem_id 汇总当前账号的 practice 提交，读取 effective run。
    progress: dict[int, PracticeStatus] = {}
    if user is not None and problem_ids:
        progress_rows = (
            await db.execute(
                select(
                    Submission.problem_id,
                    func.count(Submission.id).label("submission_count"),
                    func.count(JudgeRun.id)
                    .filter(JudgeRun.verdict == "AC")
                    .label("accepted_count"),
                )
                .outerjoin(JudgeRun, JudgeRun.id == Submission.effective_run_id)
                .where(
                    Submission.user_id == user.id,
                    Submission.context == "practice",
                    Submission.problem_id.in_(problem_ids),
                )
                .group_by(Submission.problem_id)
            )
        ).all()
        for pid, _submitted, accepted in progress_rows:
            progress[int(pid)] = "solved" if int(accepted) > 0 else "attempted"

    items = [
        ProblemListItem(
            id=p.id,
            slug=p.slug,
            title=p.title,
            difficulty=p.difficulty,  # type: ignore[arg-type]
            tags=[TagDto(id=t.id, name=t.name) for t in tag_map.get(p.id, [])],
            accepted_count=public_counts.get(p.id, (0, 0))[0],
            submission_count=public_counts.get(p.id, (0, 0))[1],
            my_practice_status=(progress.get(p.id, "unattempted") if user is not None else None),
        )
        for p in rows
    ]
    return Page(items=items, total=total, page=page, page_size=page_size)


@problems_router.get("/{slug}", response_model=ProblemDetail)
async def get_problem(slug: str, db: DbSession) -> ProblemDetail:
    problem = (
        await db.execute(select(Problem).where(Problem.slug == slug, _public_filter()))
    ).scalar_one_or_none()
    if problem is None or problem.published_version_id is None:
        # 不存在与不可见返回同一错误码，不泄露存在性（§1.8）
        raise AppError("PROBLEM_NOT_PUBLISHED", "题目不存在或未发布", 404)
    version = await db.get(ProblemVersion, problem.published_version_id)
    assert version is not None
    assert version.published_at is not None  # publish_version 保证
    tag_map = await tags_for_problems(db, [problem.id])
    return ProblemDetail(
        id=problem.id,
        slug=problem.slug,
        title=problem.title,
        difficulty=problem.difficulty,  # type: ignore[arg-type]
        tags=[TagDto(id=t.id, name=t.name) for t in tag_map.get(problem.id, [])],
        statement_md=version.statement_md,
        input_spec_md=version.input_spec_md,
        output_spec_md=version.output_spec_md,
        hint_md=version.hint_md,
        samples=load_samples(version.samples),
        limits=Limits.model_validate(version.limits),
        checker=version.checker,  # type: ignore[arg-type]
        allowed_languages=list(version.allowed_languages),
        version=VersionRef(
            id=version.id,
            version_no=version.version_no,
            published_at=version.published_at,
        ),
        visibility=problem.visibility,  # type: ignore[arg-type]
        status=problem.status,  # type: ignore[arg-type]
        context=ContextInfo(contest_id=None, label=None),
    )


__all__ = ["problems_router", "tags_router"]
