"""Redis 固定窗口限流（[可逆] 实现选择）。

窗口内超过配额返回 429 RATE_LIMITED 并带 Retry-After（秒）。
Redis 暂时不可用时放行并记录警告（fail-open，[可逆]）。
"""

from __future__ import annotations

from app.core.errors import AppError
from app.core.logging import get_logger
from app.core.redis_client import get_redis

logger = get_logger("app.ratelimit")


async def enforce_rate_limit(key: str, limit: int, window_seconds: int) -> None:
    """超限则抛出 AppError(429)。"""
    r = get_redis()
    redis_key = f"rl:{key}"
    try:
        pipe = r.pipeline()
        pipe.incr(redis_key)
        pipe.expire(redis_key, window_seconds, nx=True)
        count, _ = await pipe.execute()
        if int(count) > limit:
            ttl = await r.ttl(redis_key)
            retry_after = int(ttl) if ttl and ttl > 0 else window_seconds
            raise AppError(
                "RATE_LIMITED",
                "操作过于频繁，请稍后再试",
                429,
                details={"retry_after": retry_after},
                headers={"Retry-After": str(retry_after)},
            )
    except AppError:
        raise
    except Exception as exc:  # Redis 不可用：放行
        logger.warning("ratelimit_unavailable", error=str(exc))
