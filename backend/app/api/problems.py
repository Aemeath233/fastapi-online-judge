"""公开题库接口（API_CONTRACT §4：仅 public+published，私有/草稿/归档统一 404）。"""

from __future__ import annotations

from random import randrange
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from pydantic import Field
from sqlalchemy import case, func, or_, select, text
from sqlalchemy.dialects.postgresql import insert

from app.api.deps import CurrentUser, DbSession, get_optional_user
from app.core.errors import AppError
from app.models import (
    JudgeRun,
    Problem,
    ProblemSolution,
    ProblemTag,
    ProblemVersion,
    Submission,
    Tag,
    User,
)
from app.schemas.common import Page, PositiveBigId, parse_positive_big_id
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
from app.schemas.solution import SolutionAuthor, SolutionItem, SolutionPage, SolutionWrite
from app.services import audit, language_service
from app.services.attachments import attachment_response
from app.services.practice_queries import (
    practice_ac_exists as _practice_ac_exists,
)
from app.services.practice_queries import (
    practice_exists as _practice_exists,
)
from app.services.practice_queries import (
    public_problem_filter as _public_filter,
)
from app.services.problem_service import load_samples, tags_for_problems

tags_router = APIRouter(prefix="/tags", tags=["tags"])
problems_router = APIRouter(prefix="/problems", tags=["problems"])


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


_COMPLETED_VERDICTS = ("AC", "WA", "CE", "TLE", "MLE", "OLE", "RE")
ProblemSort = Literal[
    "id_asc", "id_desc", "difficulty_asc", "difficulty_desc", "acceptance_asc", "acceptance_desc"
]


def _public_practice_counts():
    return (
        select(
            Submission.problem_id,
            func.count(Submission.id).label("submission_count"),
            func.count(JudgeRun.id).filter(JudgeRun.verdict == "AC").label("accepted_count"),
        )
        .join(JudgeRun, JudgeRun.id == Submission.effective_run_id)
        .join(User, User.id == Submission.user_id)
        .join(Problem, Problem.id == Submission.problem_id)
        .where(
            Submission.context == "practice",
            JudgeRun.verdict.in_(_COMPLETED_VERDICTS),
            User.role == "user",
            User.status == "active",
            Problem.visibility == "public",
            Problem.status == "published",
        )
        .group_by(Submission.problem_id)
    )


async def _solution_problem_id(db: DbSession, slug: str) -> int:
    # Keep visibility stable while reading or mutating the discussion.
    result = await db.scalar(
        select(Problem.id).where(Problem.slug == slug, _public_filter()).with_for_update(read=True)
    )
    if result is None:
        raise AppError("PROBLEM_NOT_PUBLISHED", "题目不存在或未发布", 404)
    return result


async def _can_write_solution(db: DbSession, problem_id: int, user: User) -> bool:
    return bool(
        await db.scalar(select(_practice_ac_exists(user.id)).where(Problem.id == problem_id))
    )


def _solution_view(row: ProblemSolution, user: User) -> SolutionItem:
    return SolutionItem(
        id=row.id,
        title=row.title,
        body_md=row.body_md,
        author=SolutionAuthor(
            id=user.id,
            username=user.username,
            nickname=user.nickname,
            role=user.role,  # type: ignore[arg-type]
        ),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@problems_router.get("/{slug}/solutions", response_model=SolutionPage)
async def list_solutions(
    slug: str,
    response: Response,
    db: DbSession,
    user: Annotated[User | None, Depends(get_optional_user)],
    page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=20)] = 10,
) -> SolutionPage:
    response.headers["Cache-Control"] = "private, no-store"
    problem_id = await _solution_problem_id(db, slug)
    visible = (
        select(ProblemSolution, User)
        .join(User, User.id == ProblemSolution.author_id)
        .where(ProblemSolution.problem_id == problem_id, User.status == "active")
    )
    total = await db.scalar(visible.with_only_columns(func.count(), maintain_column_froms=True))
    rows = await db.execute(
        visible.order_by(ProblemSolution.id.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    my_solution = None
    can_write = False
    if user is not None:
        own = await db.scalar(
            select(ProblemSolution).where(
                ProblemSolution.problem_id == problem_id, ProblemSolution.author_id == user.id
            )
        )
        if own is not None:
            my_solution = _solution_view(own, user)
        can_write = await _can_write_solution(db, problem_id, user)
    return SolutionPage(
        items=[_solution_view(row, author) for row, author in rows],
        page=page,
        page_size=page_size,
        total=total or 0,
        can_write=can_write,
        my_solution=my_solution,
    )


@problems_router.put("/{slug}/solutions/me", response_model=SolutionItem)
async def save_solution(
    slug: str, body: SolutionWrite, response: Response, db: DbSession, user: CurrentUser
) -> SolutionItem:
    response.headers["Cache-Control"] = "private, no-store"
    problem_id = await _solution_problem_id(db, slug)
    if not await _can_write_solution(db, problem_id, user):
        raise AppError("FORBIDDEN", "通过这道练习题后可以发布题解", 403)
    stmt = insert(ProblemSolution).values(
        problem_id=problem_id, author_id=user.id, title=body.title, body_md=body.body_md
    )
    row = (
        await db.scalars(
            stmt.on_conflict_do_update(
                constraint="uq_problem_solution_author",
                set_={
                    "title": stmt.excluded.title,
                    "body_md": stmt.excluded.body_md,
                    "updated_at": func.clock_timestamp(),
                },
            ).returning(ProblemSolution)
        )
    ).one()
    result = _solution_view(row, user)
    await db.commit()
    return result


@problems_router.delete("/{slug}/solutions/{solution_id}", status_code=204)
async def delete_solution(
    slug: str,
    solution_id: Annotated[int, Path(ge=1, le=2**63 - 1)],
    db: DbSession,
    user: CurrentUser,
    request: Request,
) -> Response:
    problem_id = await _solution_problem_id(db, slug)
    row = await db.scalar(
        select(ProblemSolution)
        .where(ProblemSolution.id == solution_id, ProblemSolution.problem_id == problem_id)
        .with_for_update()
    )
    if row is None or (row.author_id != user.id and user.role != "admin"):
        raise AppError("NOT_FOUND", "题解不存在", 404)
    if row.author_id != user.id:
        await audit.record(
            db,
            actor_id=user.id,
            action="problem_solution.delete",
            object_type="problem_solution",
            object_id=row.id,
            summary="管理员删除题解",
            request_id=getattr(request.state, "request_id", None),
        )
    await db.delete(row)
    await db.commit()
    return Response(status_code=204, headers={"Cache-Control": "private, no-store"})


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
    slugs: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=64)]] | None, Query(max_length=20)
    ] = None,
    ids: Annotated[list[PositiveBigId] | None, Query(max_length=20)] = None,
    practice_status: Annotated[PracticeStatus | None, Query()] = None,
    sort: ProblemSort = "id_asc",
    pick: bool = False,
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
    if slugs:
        stmt = stmt.where(Problem.slug.in_(slugs))
    if ids:
        stmt = stmt.where(Problem.id.in_(ids))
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

    if pick and user is not None:
        stmt = stmt.where(~_practice_ac_exists(user.id))

    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    if pick:
        # Select a random offset within the same snapshot, without sorting the catalogue by random.
        page = page_size = 1
        if not total:
            return Page(items=[], total=0, page=page, page_size=page_size)
        stmt = stmt.order_by(Problem.id).offset(randrange(total)).limit(1)
    else:
        if sort.startswith("difficulty_"):
            difficulty_rank = case(
                {"easy": 0, "medium": 1, "hard": 2}, value=Problem.difficulty, else_=3
            )
            order = difficulty_rank.desc() if sort.endswith("_desc") else difficulty_rank.asc()
        elif sort.startswith("acceptance_"):
            candidates = stmt.with_only_columns(Problem.id)
            counts = (
                _public_practice_counts().where(Submission.problem_id.in_(candidates)).subquery()
            )
            stmt = stmt.outerjoin(counts, counts.c.problem_id == Problem.id)
            rate = counts.c.accepted_count / func.nullif(counts.c.submission_count, 0)
            order = (rate.desc() if sort.endswith("_desc") else rate.asc()).nulls_last()
        else:
            order = Problem.id.desc() if sort == "id_desc" else Problem.id.asc()
        stmt = stmt.order_by(order, Problem.id).offset((page - 1) * page_size).limit(page_size)
    rows = (await db.execute(stmt)).scalars().all()
    problem_ids = [p.id for p in rows]
    tag_map = await tags_for_problems(db, problem_ids)

    # 公开通过率：一次按当前页题目聚合，查询次数不随页大小增长。
    public_counts: dict[int, tuple[int, int]] = {}
    if problem_ids:
        count_rows = (
            await db.execute(
                _public_practice_counts().where(Submission.problem_id.in_(problem_ids))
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
        allowed_languages=await language_service.enabled_keys(db),
        version=VersionRef(
            id=version.id,
            version_no=version.version_no,
            published_at=version.published_at,
        ),
        visibility=problem.visibility,  # type: ignore[arg-type]
        status=problem.status,  # type: ignore[arg-type]
        context=ContextInfo(contest_id=None, label=None),
    )


@problems_router.get("/{slug}/attachments/{version_id}/{filename}", response_class=Response)
async def get_problem_attachment(
    slug: str, version_id: str, filename: str, db: DbSession
) -> Response:
    try:
        version = parse_positive_big_id(version_id)
    except ValueError:
        raise AppError("NOT_FOUND", "附件不存在", 404) from None
    current = await db.scalar(
        select(Problem.published_version_id).where(
            Problem.slug == slug,
            _public_filter(),
            Problem.published_version_id == version,
        )
    )
    if current is None:
        raise AppError("NOT_FOUND", "附件不存在", 404)
    return await attachment_response(db, current, filename)


__all__ = ["problems_router", "tags_router"]
