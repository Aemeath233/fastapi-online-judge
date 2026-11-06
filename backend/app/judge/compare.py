"""答案比较器：tokens（默认）与 exact（API_CONTRACT §2、方案 §5）。

输入输出均为原始字节；非 UTF-8 内容保持字节语义，不经过文本解码。
"""

from __future__ import annotations

#: ASCII 空白字节集合（Unicode 空格按普通字节处理）
_ASCII_WHITESPACE = b" \t\n\r\x0b\x0c"


def compare_tokens(actual: bytes, expected: bytes) -> bool:
    """按 ASCII 空白分割非空 token 后逐个比较（`1 2\\n` 与 `1\\t2` 相等）。"""
    return [t for t in actual.split() if t] == [t for t in expected.split() if t]


def compare_exact(actual: bytes, expected: bytes) -> bool:
    """逐字节比较：换行、末尾空白与末尾换行全部参与。"""
    return actual == expected


def verdict_for(actual: bytes, expected: bytes, checker: str) -> str:
    if checker == "exact":
        return "AC" if compare_exact(actual, expected) else "WA"
    return "AC" if compare_tokens(actual, expected) else "WA"


def ns_to_ms(value_ns: int) -> int:
    """纳秒 -> 毫秒（四舍五入，CPU 与墙钟展示口径一致，A3.1）。"""
    return (value_ns + 500_000) // 1_000_000


def bytes_to_mib(value_bytes: int) -> float:
    return value_bytes / (1024 * 1024)


__all__ = [
    "compare_tokens",
    "compare_exact",
    "verdict_for",
    "ns_to_ms",
    "bytes_to_mib",
]
