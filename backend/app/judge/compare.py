"""答案比较器：tokens（默认）、exact 与 float（1e-6 容差）。

输入输出均为原始字节；非 UTF-8 内容保持字节语义，不经过文本解码。
"""

from __future__ import annotations

import math

#: ASCII 空白字节集合（Unicode 空格按普通字节处理）
_ASCII_WHITESPACE = b" \t\n\r\x0b\x0c"
_FLOAT_EPS = 1e-6


def compare_tokens(actual: bytes, expected: bytes) -> bool:
    """按 ASCII 空白分割非空 token 后逐个比较（`1 2\\n` 与 `1\\t2` 相等）。"""
    return [t for t in actual.split() if t] == [t for t in expected.split() if t]


def compare_exact(actual: bytes, expected: bytes) -> bool:
    """逐字节比较：换行、末尾空白与末尾换行全部参与。"""
    return actual == expected


def _parse_finite_float(token: bytes) -> float | None:
    try:
        text = token.decode("ascii")
    except UnicodeDecodeError:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def compare_float(actual: bytes, expected: bytes, eps: float = _FLOAT_EPS) -> bool:
    """按 token 比较：预期为有限浮点数时按绝对/相对容差 eps 比较，其余精确比较。"""
    actual_tokens = [t for t in actual.split() if t]
    expected_tokens = [t for t in expected.split() if t]
    if len(actual_tokens) != len(expected_tokens):
        return False
    for act, exp in zip(actual_tokens, expected_tokens, strict=True):
        exp_num = _parse_finite_float(exp)
        if exp_num is None:
            if act != exp:
                return False
            continue
        act_num = _parse_finite_float(act)
        if act_num is None:
            return False
        if abs(act_num - exp_num) > eps * max(1.0, abs(exp_num)):
            return False
    return True


def verdict_for(actual: bytes, expected: bytes, checker: str) -> str:
    if checker == "exact":
        return "AC" if compare_exact(actual, expected) else "WA"
    if checker == "float":
        return "AC" if compare_float(actual, expected) else "WA"
    return "AC" if compare_tokens(actual, expected) else "WA"


def ns_to_ms(value_ns: int) -> int:
    """纳秒 -> 毫秒（四舍五入，CPU 与墙钟展示口径一致，A3.1）。"""
    return (value_ns + 500_000) // 1_000_000


def bytes_to_mib(value_bytes: int) -> float:
    return value_bytes / (1024 * 1024)


__all__ = [
    "compare_tokens",
    "compare_exact",
    "compare_float",
    "verdict_for",
    "ns_to_ms",
    "bytes_to_mib",
]
