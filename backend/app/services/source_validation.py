"""Source and immutable version checks shared by submission entry points."""

from app.core.errors import AppError

MAX_SOURCE_BYTES = 65536


def encode_source(source: str) -> bytes:
    try:
        return source.encode("utf-8")
    except UnicodeEncodeError:
        raise AppError("VALIDATION_ERROR", "源码不是有效的 UTF-8 文本", 422) from None


def validate_source(source: str, profile_limit: int) -> None:
    if len(encode_source(source)) > min(MAX_SOURCE_BYTES, profile_limit):
        raise AppError("SOURCE_TOO_LARGE", "源码超出大小限制", 413)
    if not source.strip():
        raise AppError("VALIDATION_ERROR", "源码不能为空", 422)


def require_problem_version(expected: int | None, actual: int) -> None:
    if expected is not None and expected != actual:
        raise AppError("PROBLEM_VERSION_CHANGED", "题面已更新，请刷新题面后重试", 409)
