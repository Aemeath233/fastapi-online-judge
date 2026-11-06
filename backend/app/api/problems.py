"""公开题库接口（API_CONTRACT §4：仅 public+published，私有/草稿/归档统一 404）。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import and_, func, or_, select

from app.api.deps import DbSession
from app.core.errors import AppError
from app.models import Problem, ProblemTag, ProblemVersion, Tag
from app.schemas.common import Page
from app.schemas.problem import (
    ContextInfo,
    Difficulty,
    Limits,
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


@tags_router.get("", response_model=TagListResponse)
async def list_tags(db: DbSession) -> TagListResponse:
    rows = (await db.execute(select(Tag).order_by(Tag.id))).scalars().all()
    return TagListResponse(items=[TagDto(id=t.id, name=t.name) for t in rows])


@problems_router.get("", response_model=Page[ProblemListItem])
async def list_problems(
    db: DbSession,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    q: Annotated[str | None, Query(max_length=100)] = None,
    difficulty: Annotated[list[Difficulty] | None, Query()] = None,
    tag: Annotated[list[int] | None, Query()] = None,
) -> Page[ProblemListItem]:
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

    tag_map = await tags_for_problems(db, [p.id for p in rows])
    items = [
        ProblemListItem(
            id=p.id,
            slug=p.slug,
            title=p.title,
            difficulty=p.difficulty,  # type: ignore[arg-type]
            tags=[TagDto(id=t.id, name=t.name) for t in tag_map.get(p.id, [])],
            accepted_count=0,
            submission_count=0,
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
