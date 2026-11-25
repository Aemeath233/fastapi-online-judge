"""Personal lists of public practice problems."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy import and_, case, delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, DbSession
from app.core.errors import AppError
from app.models import Problem, StudyList, StudyListEntry
from app.schemas.study_list import (
    StudyListCreate,
    StudyListDetail,
    StudyListMembership,
    StudyListName,
    StudyListsResponse,
    StudyListSummary,
    StudyMembershipResponse,
    StudyProblem,
)
from app.services.practice_queries import practice_ac_exists, practice_exists, public_problem_filter

_FAVORITES = "favorites"
_FAVORITES_NAME = "我的收藏"
_UNIQUE_NAME = "uq_study_list_owner_name"
ProblemId = Annotated[int, Path(ge=1, le=2**63 - 1)]


def _private_response(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(
    prefix="/users/me/problem-lists",
    tags=["study-lists"],
    dependencies=[Depends(_private_response)],
)


def _list_key(id_: int, name: str) -> str:
    return _FAVORITES if name == _FAVORITES_NAME else str(id_)


def _list_missing() -> AppError:
    return AppError("NOT_FOUND", "题单不存在", 404)


def _duplicate_name() -> AppError:
    return AppError("CONFLICT", "已有同名题单", 409)


async def _get_list(
    db: DbSession, owner_id: int, list_id: str, *, lock: bool = False
) -> StudyList | None:
    stmt = select(StudyList).where(StudyList.owner_id == owner_id)
    if list_id == _FAVORITES:
        stmt = stmt.where(StudyList.name == _FAVORITES_NAME)
    else:
        if (
            not list_id.isascii()
            or not list_id.isdecimal()
            or len(list_id) > 19
            or not 0 < int(list_id) < 2**63
        ):
            raise _list_missing()
        stmt = stmt.where(StudyList.id == int(list_id), StudyList.name != _FAVORITES_NAME)
    row = await db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None and list_id != _FAVORITES:
        raise _list_missing()
    return row


async def _check_problem(db: DbSession, problem_id: int) -> None:
    visible = await db.scalar(
        select(Problem.id)
        .where(Problem.id == problem_id, public_problem_filter())
        .with_for_update(read=True)
    )
    if visible is None:
        raise AppError("PROBLEM_NOT_PUBLISHED", "题目不存在或未发布", 404)


def _summaries(owner_id: int):
    return (
        select(
            StudyList.id,
            StudyList.name,
            func.count(Problem.id).label("total"),
            func.count(Problem.id).filter(practice_ac_exists(owner_id)).label("solved"),
        )
        .outerjoin(StudyListEntry, StudyListEntry.list_id == StudyList.id)
        .outerjoin(Problem, and_(Problem.id == StudyListEntry.problem_id, public_problem_filter()))
        .where(StudyList.owner_id == owner_id)
        .group_by(StudyList.id)
        .order_by((StudyList.name == _FAVORITES_NAME).desc(), StudyList.id)
    )


async def _summary(db: DbSession, owner_id: int, row: StudyList | None) -> StudyListSummary:
    if row is None:
        return StudyListSummary(id=_FAVORITES, name=_FAVORITES_NAME, total=0, solved=0)
    counts = (await db.execute(_summaries(owner_id).where(StudyList.id == row.id))).one()
    return StudyListSummary(
        id=_list_key(row.id, row.name),
        name=row.name,
        total=counts.total,
        solved=counts.solved,
    )


def _problems(list_id: int, user_id: int):
    status = case(
        (practice_ac_exists(user_id), "solved"),
        (practice_exists(user_id), "attempted"),
        else_="unattempted",
    )
    return (
        select(Problem.id, Problem.slug, Problem.title, status.label("practice_status"))
        .join(StudyListEntry, StudyListEntry.problem_id == Problem.id)
        .where(StudyListEntry.list_id == list_id, public_problem_filter())
        .order_by(StudyListEntry.added_at.desc(), Problem.id.desc())
    )


@router.get("", response_model=StudyListsResponse)
async def list_study_lists(db: DbSession, user: CurrentUser) -> StudyListsResponse:
    rows = (await db.execute(_summaries(user.id))).all()
    items = [
        StudyListSummary(
            id=_list_key(row.id, row.name), name=row.name, total=row.total, solved=row.solved
        )
        for row in rows
    ]
    if not items or items[0].id != _FAVORITES:
        items.insert(0, await _summary(db, user.id, None))
    return StudyListsResponse(items=items)


@router.get("/membership/{problem_id}", response_model=StudyMembershipResponse)
async def get_membership(
    problem_id: ProblemId,
    db: DbSession,
    user: CurrentUser,
) -> StudyMembershipResponse:
    await _check_problem(db, problem_id)
    rows = await db.execute(
        select(StudyList.id, StudyList.name, StudyListEntry.list_id.is_not(None).label("added"))
        .outerjoin(
            StudyListEntry,
            and_(StudyListEntry.list_id == StudyList.id, StudyListEntry.problem_id == problem_id),
        )
        .where(StudyList.owner_id == user.id)
        .order_by((StudyList.name == _FAVORITES_NAME).desc(), StudyList.id)
    )
    items = [
        StudyListMembership(id=_list_key(row.id, row.name), name=row.name, added=row.added)
        for row in rows
    ]
    if not items or items[0].id != _FAVORITES:
        items.insert(0, StudyListMembership(id=_FAVORITES, name=_FAVORITES_NAME, added=False))
    return StudyMembershipResponse(items=items)


@router.post("", response_model=StudyListSummary, status_code=201)
async def create_study_list(
    body: StudyListCreate, db: DbSession, user: CurrentUser
) -> StudyListSummary:
    if body.name == _FAVORITES_NAME:
        raise _duplicate_name()
    problem_id = int(body.problem_id) if body.problem_id is not None else None
    if problem_id is not None:
        await _check_problem(db, problem_id)
    row = await db.scalar(
        insert(StudyList)
        .values(owner_id=user.id, name=body.name)
        .on_conflict_do_nothing(constraint=_UNIQUE_NAME)
        .returning(StudyList)
    )
    if row is None:
        raise _duplicate_name()
    if problem_id is not None:
        db.add(StudyListEntry(list_id=row.id, problem_id=problem_id))
        await db.flush()
    result = await _summary(db, user.id, row)
    await db.commit()
    return result


@router.get("/{list_id}", response_model=StudyListDetail)
async def get_study_list(
    list_id: str,
    db: DbSession,
    user: CurrentUser,
    page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> StudyListDetail:
    # Match the progress cards, rows, and next pick to one view of the effective results.
    await db.commit()
    await db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
    row = await _get_list(db, user.id, list_id)
    summary = await _summary(db, user.id, row)
    items: list[StudyProblem] = []
    next_problem = None
    if row is not None and summary.total:
        stmt = _problems(row.id, user.id)
        current = await db.execute(stmt.offset((page - 1) * page_size).limit(page_size))
        items = [StudyProblem.model_validate(item) for item in current.mappings()]
        if summary.solved < summary.total:
            next_row = await db.execute(stmt.where(~practice_ac_exists(user.id)).limit(1))
            next_entry = next_row.mappings().first()
            if next_entry is not None:
                next_problem = StudyProblem.model_validate(next_entry)
    return StudyListDetail(
        list=summary,
        items=items,
        page=page,
        page_size=page_size,
        total=summary.total,
        next_problem=next_problem,
    )


@router.patch("/{list_id}", status_code=204)
async def rename_study_list(
    list_id: str, body: StudyListName, db: DbSession, user: CurrentUser
) -> None:
    if list_id == _FAVORITES:
        raise AppError("CONFLICT", "默认收藏不能改名", 409)
    if body.name == _FAVORITES_NAME:
        raise _duplicate_name()
    row = await _get_list(db, user.id, list_id, lock=True)
    assert row is not None
    row.name = body.name
    try:
        await db.commit()
    except IntegrityError as exc:
        if getattr(getattr(exc.orig, "diag", None), "constraint_name", None) == _UNIQUE_NAME:
            raise _duplicate_name() from None
        raise


@router.delete("/{list_id}", status_code=204)
async def delete_study_list(list_id: str, db: DbSession, user: CurrentUser) -> None:
    if list_id == _FAVORITES:
        raise AppError("CONFLICT", "默认收藏不能删除", 409)
    row = await _get_list(db, user.id, list_id, lock=True)
    assert row is not None
    await db.delete(row)
    await db.commit()


@router.put("/{list_id}/problems/{problem_id}", status_code=204)
async def add_study_problem(
    list_id: str,
    problem_id: ProblemId,
    db: DbSession,
    user: CurrentUser,
) -> None:
    await _check_problem(db, problem_id)
    if list_id == _FAVORITES:
        await db.execute(
            insert(StudyList)
            .values(owner_id=user.id, name=_FAVORITES_NAME)
            .on_conflict_do_nothing(constraint=_UNIQUE_NAME)
        )
    row = await _get_list(db, user.id, list_id, lock=True)
    assert row is not None
    await db.execute(
        insert(StudyListEntry)
        .values(list_id=row.id, problem_id=problem_id)
        .on_conflict_do_nothing(index_elements=["list_id", "problem_id"])
    )
    await db.commit()


@router.delete("/{list_id}/problems/{problem_id}", status_code=204)
async def remove_study_problem(
    list_id: str,
    problem_id: ProblemId,
    db: DbSession,
    user: CurrentUser,
) -> None:
    row = await _get_list(db, user.id, list_id, lock=True)
    if row is not None:
        await db.execute(
            delete(StudyListEntry).where(
                StudyListEntry.list_id == row.id, StudyListEntry.problem_id == problem_id
            )
        )
        await db.commit()
