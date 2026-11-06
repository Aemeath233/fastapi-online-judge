"""管理写操作审计（API_CONTRACT §10 前言：与业务变更同事务写入）。"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog


async def record(
    db: AsyncSession,
    *,
    actor_id: int | None,
    action: str,
    object_type: str,
    object_id: int | str,
    summary: str,
    reason: str | None = None,
    request_id: str | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_id=actor_id,
            action=action,
            object_type=object_type,
            object_id=str(object_id),
            reason=reason,
            request_id=request_id,
            summary=summary[:500],
        )
    )
