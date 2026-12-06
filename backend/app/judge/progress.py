"""Best-effort, payload-free judge progress notifications."""

import asyncio

from redis.exceptions import RedisError

from app.core.redis_client import get_redis


def progress_channel(run_id: int) -> str:
    return f"oj:judge:progress:{run_id}"


async def signal_progress(run_id: int) -> None:
    # A committed judgement must never depend on delivery of a wake-up.
    try:
        await asyncio.wait_for(get_redis().publish(progress_channel(run_id), "changed"), .08)
    except (RedisError, OSError, TimeoutError):
        pass
