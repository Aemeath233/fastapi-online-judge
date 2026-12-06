"""Membership updates shared by the editor and ZIP importer."""

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.models import FeaturedList, FeaturedListEntry


async def featured_ids(db: AsyncSession, problem_id: int) -> list[int]:
    return list(
        await db.scalars(
            select(FeaturedListEntry.list_id)
            .where(FeaturedListEntry.problem_id == problem_id)
            .order_by(FeaturedListEntry.list_id)
        )
    )


async def set_featured_lists(db: AsyncSession, problem_id: int, ids: list[int]) -> None:
    """Run inside the same locked transaction as the problem edit or import."""
    if ids:
        available = set(
            await db.scalars(
                select(FeaturedList.id)
                .where(FeaturedList.id.in_(ids))
                .order_by(FeaturedList.id)
                .with_for_update(read=True, key_share=True)
            )
        )
        if missing := sorted(set(ids) - available):
            message = "精选题单不存在：" + "、".join(map(str, missing))
            raise AppError(
                "VALIDATION_ERROR",
                message,
                422,
                {
                    "errors": [
                        {
                            "code": "FEATURED_LIST_NOT_FOUND",
                            "path": "featured_list_ids",
                            "message": message,
                        }
                    ],
                },
            )
    remove = delete(FeaturedListEntry).where(FeaturedListEntry.problem_id == problem_id)
    if ids:
        remove = remove.where(FeaturedListEntry.list_id.not_in(ids))
    await db.execute(remove)
    if ids:
        await db.execute(
            insert(FeaturedListEntry)
            .values([{"list_id": list_id, "problem_id": problem_id} for list_id in ids])
            .on_conflict_do_nothing(index_elements=["list_id", "problem_id"])
        )
