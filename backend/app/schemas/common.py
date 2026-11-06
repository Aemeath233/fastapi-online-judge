"""通用 DTO 组件：bigint 字符串化、UTC 毫秒时间、分页信封（API_CONTRACT §1.4/§1.5）。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, TypeVar

from pydantic import BaseModel, PlainSerializer

from app.core.timeutil import to_rfc3339_ms

#: 数据库 bigint 主键 -> JSON 字符串
BigId = Annotated[
    int,
    PlainSerializer(lambda v: str(v), return_type=str, when_used="json"),
]

#: datetime -> RFC3339 UTC 毫秒（`SSS` + `Z`）
UTCDateTime = Annotated[datetime, PlainSerializer(to_rfc3339_ms, return_type=str, when_used="json")]

T = TypeVar("T")


class Page[T](BaseModel):
    items: list[T]
    page: int
    page_size: int
    total: int
