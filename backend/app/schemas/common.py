"""通用 DTO 组件：bigint 字符串化、UTC 毫秒时间、分页信封（API_CONTRACT §1.4/§1.5）。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, TypeVar

from pydantic import BaseModel, BeforeValidator, PlainSerializer, WithJsonSchema

from app.core.timeutil import to_rfc3339_ms

#: 数据库 bigint 主键 -> JSON 字符串
BigId = Annotated[
    int,
    PlainSerializer(lambda v: str(v), return_type=str, when_used="json"),
]

MAX_BIG_ID = 9223372036854775807


def _parse_positive_big_id(value: object) -> int:
    if isinstance(value, bool):
        raise ValueError("必须为十进制整数")
    if isinstance(value, int):
        number = value
    elif (
        isinstance(value, str)
        and value.isascii()
        and value.isdigit()
        and value[0] != "0"
        and len(value) <= 19
    ):
        number = int(value)
    else:
        raise ValueError("必须为十进制整数")
    if not 1 <= number <= MAX_BIG_ID:
        raise ValueError(f"必须在 1..{MAX_BIG_ID} 之间")
    return number


PositiveBigId = Annotated[
    BigId,
    BeforeValidator(_parse_positive_big_id),
    WithJsonSchema(
        {
            "type": "string",
            "pattern": "^[1-9][0-9]*$",
            "description": "十进制字符串 ID，兼容 JSON 整数；范围 1..9223372036854775807",
        },
        mode="validation",
    ),
]

#: datetime -> RFC3339 UTC 毫秒（`SSS` + `Z`）
UTCDateTime = Annotated[datetime, PlainSerializer(to_rfc3339_ms, return_type=str, when_used="json")]

T = TypeVar("T")


class Page[T](BaseModel):
    items: list[T]
    page: int
    page_size: int
    total: int
