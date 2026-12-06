"""Public curated lists and their administrator controls."""

from typing import Annotated

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import case, func, literal, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminUser, DbSession, get_optional_user
from app.core.errors import AppError
from app.models import FeaturedList, FeaturedListEntry, Problem
from app.schemas.common import BigId, Page, parse_positive_big_id
from app.schemas.problem import PracticeStatus
from app.schemas.study_list import StudyListName
from app.services import audit
from app.services.practice_queries import practice_ac_exists, practice_exists, public_problem_filter

router = APIRouter(prefix="/featured-lists", tags=["featured-lists"])
admin_router = APIRouter(prefix="/admin/featured-lists", tags=["admin-featured-lists"])


class FeaturedListRef(BaseModel):
    id: BigId
    name: str


class FeaturedListSummary(FeaturedListRef):
    total: int


class FeaturedListCatalog(BaseModel):
    items: list[FeaturedListSummary]


class FeaturedProblem(BaseModel):
    id: BigId
    slug: str
    title: str
    practice_status: PracticeStatus | None


class FeaturedListDetail(Page[FeaturedProblem]):
    list: FeaturedListSummary
    solved: int | None
    next_problem: FeaturedProblem | None


def _missing() -> AppError:
    return AppError("NOT_FOUND", "精选题单不存在", 404)


def _list_id(value: str) -> int:
    try:
        return parse_positive_big_id(value)
    except ValueError:
        raise _missing() from None


def _summary_query():
    return (
        select(FeaturedList.id, FeaturedList.name, func.count(Problem.id).label("total"))
        .outerjoin(FeaturedListEntry, FeaturedListEntry.list_id == FeaturedList.id)
        .outerjoin(Problem, (Problem.id == FeaturedListEntry.problem_id) & public_problem_filter())
        .group_by(FeaturedList.id)
        .order_by(FeaturedList.id)
    )


@router.get("", response_model=FeaturedListCatalog)
@admin_router.get("", response_model=FeaturedListCatalog)
async def list_featured_lists(db: DbSession) -> FeaturedListCatalog:
    rows = await db.execute(_summary_query())
    return FeaturedListCatalog(
        items=[FeaturedListSummary.model_validate(row) for row in rows.mappings()]
    )


@router.get("/{list_id}", response_model=FeaturedListDetail)
async def get_featured_list(
    list_id: str,
    db: DbSession,
    request: Request,
    response: Response,
    page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> FeaturedListDetail:
    identifier = _list_id(list_id)
    viewer = await get_optional_user(request, db)
    user_id = viewer.id if viewer else None
    response.headers["Cache-Control"] = "private, no-store"
    await db.commit()
    await db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
    row = (
        (await db.execute(_summary_query().where(FeaturedList.id == identifier)))
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise _missing()
    summary = FeaturedListSummary.model_validate(row)
    status = (
        literal(None)
        if user_id is None
        else case(
            (practice_ac_exists(user_id), "solved"),
            (practice_exists(user_id), "attempted"),
            else_="unattempted",
        )
    )
    stmt = (
        select(Problem.id, Problem.slug, Problem.title, status.label("practice_status"))
        .join(FeaturedListEntry, FeaturedListEntry.problem_id == Problem.id)
        .where(FeaturedListEntry.list_id == identifier, public_problem_filter())
        .order_by(Problem.id)
    )
    result = await db.execute(stmt.offset((page - 1) * page_size).limit(page_size))
    items = [FeaturedProblem.model_validate(item) for item in result.mappings()]
    solved = None
    next_problem = None
    if user_id is not None:
        solved = await db.scalar(
            select(func.count()).select_from(
                stmt.where(practice_ac_exists(user_id)).order_by(None).subquery()
            )
        )
        if solved is not None and solved < summary.total:
            next_row = (
                (await db.execute(stmt.where(~practice_ac_exists(user_id)).limit(1)))
                .mappings()
                .first()
            )
            if next_row is not None:
                next_problem = FeaturedProblem.model_validate(next_row)
    return FeaturedListDetail(
        list=summary,
        items=items,
        page=page,
        page_size=page_size,
        total=summary.total,
        solved=solved,
        next_problem=next_problem,
    )


def _duplicate() -> AppError:
    return AppError("CONFLICT", "已有同名精选题单", 409)


@admin_router.post("", status_code=201, response_model=FeaturedListRef)
async def create_featured_list(
    body: StudyListName, db: DbSession, user: AdminUser, request: Request
) -> FeaturedListRef:
    row = await db.scalar(
        insert(FeaturedList)
        .values(name=body.name)
        .on_conflict_do_nothing(index_elements=[FeaturedList.name])
        .returning(FeaturedList)
    )
    if row is None:
        raise _duplicate()
    result = FeaturedListRef(id=row.id, name=row.name)
    await audit.record(
        db,
        actor_id=user.id,
        action="featured_list.create",
        object_type="featured_list",
        object_id=row.id,
        summary=f"创建精选题单 {row.name}",
        request_id=request.state.request_id,
    )
    await db.commit()
    return result


@admin_router.patch("/{list_id}", status_code=204)
async def rename_featured_list(
    list_id: str, body: StudyListName, db: DbSession, user: AdminUser, request: Request
) -> None:
    identifier = _list_id(list_id)
    try:
        row = await db.scalar(
            update(FeaturedList)
            .where(FeaturedList.id == identifier)
            .values(name=body.name)
            .returning(FeaturedList.id)
        )
    except IntegrityError as exc:
        if (
            getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            == "featured_lists_name_key"
        ):
            raise _duplicate() from None
        raise
    if row is None:
        raise _missing()
    await audit.record(
        db,
        actor_id=user.id,
        action="featured_list.rename",
        object_type="featured_list",
        object_id=identifier,
        summary=f"修改精选题单名称为 {body.name}",
        request_id=request.state.request_id,
    )
    await db.commit()


@admin_router.delete("/{list_id}", status_code=204)
async def delete_featured_list(
    list_id: str, db: DbSession, user: AdminUser, request: Request
) -> None:
    row = await db.get(FeaturedList, _list_id(list_id), with_for_update=True)
    if row is None:
        raise _missing()
    await db.delete(row)
    await audit.record(
        db,
        actor_id=user.id,
        action="featured_list.delete",
        object_type="featured_list",
        object_id=row.id,
        summary=f"删除精选题单 {row.name}",
        request_id=request.state.request_id,
    )
    await db.commit()
