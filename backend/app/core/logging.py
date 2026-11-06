"""结构化日志（structlog）。请求日志包含 request_id，与错误对象关联。"""

from __future__ import annotations

import logging
import sys

import structlog

from app.core.config import Settings

# 日志中绝不出现的字段（AGENTS.md 硬性约束 7）
_SENSITIVE_KEYS = {
    "password",
    "current_password",
    "new_password",
    "cookie",
    "set-cookie",
    "authorization",
    "token",
    "csrf_token",
    "session_token",
}


def _drop_sensitive(logger: object, method_name: str, event_dict: dict) -> dict:
    for key in list(event_dict.keys()):
        if key.lower() in _SENSITIVE_KEYS:
            event_dict[key] = "[redacted]"
    return event_dict


def configure_logging(settings: Settings) -> None:
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=settings.log_level.upper(),
    )

    processors: list = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        _drop_sensitive,
        structlog.processors.StackInfoRenderer(),
    ]
    if settings.log_json:
        processors.append(structlog.processors.JSONRenderer())
    else:
        processors.append(structlog.dev.ConsoleRenderer())

    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(settings.log_level.upper()),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> structlog.BoundLogger:
    return structlog.get_logger(name)
