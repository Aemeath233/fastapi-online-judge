"""发布前最坏运行预算估算（IMPLEMENTATION_PLAN §7.5、API_CONTRACT §10.1）。

worst_case = 编译墙钟 + 测试点数 × 允许语言的最大单点墙钟 + 请求开销余量。
语言限制按“版本 limits 未设置时回退到 language profile defaults”的实际生效值计算。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class BudgetEstimate:
    total_seconds: float
    compile_seconds: float
    run_seconds: float
    overhead_seconds: float
    case_count: int
    language_key: str | None
    wall_ms: int

    def as_details(self) -> dict[str, Any]:
        return {
            "worst_case_seconds": round(self.total_seconds, 3),
            "compile_seconds": round(self.compile_seconds, 3),
            "run_seconds": round(self.run_seconds, 3),
            "overhead_seconds": round(self.overhead_seconds, 3),
            "case_count": self.case_count,
            "language_key": self.language_key,
            "wall_ms": self.wall_ms,
        }


def effective_wall_ms(
    version_limits: dict[str, Any] | None, defaults: dict[str, Any] | None
) -> int:
    version_limits = version_limits or {}
    defaults = defaults or {}
    value = version_limits.get("wall_ms")
    if value is None:
        value = defaults.get("wall_ms")
    return int(value) if value is not None else 3000


def estimate_worst_case(
    *,
    version_limits: dict[str, Any] | None,
    language_defaults: list[tuple[str, dict[str, Any]]],
    case_count: int,
    compile_wall_ms: int,
    overhead_seconds: int,
) -> BudgetEstimate:
    """返回最坏语言的估算；允许语言为空时退回默认单点墙钟。"""
    if language_defaults:
        keys_and_walls = [
            (key, effective_wall_ms(version_limits, defaults))
            for key, defaults in language_defaults
        ]
        worst_language, wall_ms = max(keys_and_walls, key=lambda item: item[1])
    else:
        worst_language = None
        wall_ms = effective_wall_ms(version_limits, None)

    compile_seconds = compile_wall_ms / 1000.0
    run_seconds = case_count * wall_ms / 1000.0
    total = compile_seconds + run_seconds + float(overhead_seconds)
    return BudgetEstimate(
        total_seconds=total,
        compile_seconds=compile_seconds,
        run_seconds=run_seconds,
        overhead_seconds=float(overhead_seconds),
        case_count=case_count,
        language_key=worst_language,
        wall_ms=wall_ms,
    )
