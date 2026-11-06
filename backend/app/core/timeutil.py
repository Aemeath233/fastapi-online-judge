"""时间工具：所有 API 时间为 RFC3339 UTC，小数固定 3 位毫秒，以 Z 结尾（API_CONTRACT §1.3）。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta


def utcnow() -> datetime:
    return datetime.now(UTC)


def to_rfc3339_ms(dt: datetime) -> str:
    """序列化为 `YYYY-MM-DDTHH:MM:SS.sssZ`（四舍五入到毫秒）。"""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    dt = dt.astimezone(UTC)
    ms = (dt.microsecond + 500) // 1000
    if ms >= 1000:
        dt = dt + timedelta(seconds=1)
        ms = 0
    return f"{dt.strftime('%Y-%m-%dT%H:%M:%S.')}{ms:03d}Z"
