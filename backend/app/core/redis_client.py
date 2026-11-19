"""Redis 客户端（限流与可重建缓存；消息队列由 Celery 自行管理）。

异步客户端按事件循环归属：Celery 任务用 asyncio.run 逐条执行，若复用第一个
循环的客户端，下一条消息会在已关闭的循环上报错。这里按运行中的循环缓存实例，
并由任务在循环关闭前显式归还，普通 API 仍可在应用生命周期内复用同一连接。
"""

from __future__ import annotations

import asyncio

from redis.asyncio import Redis

from app.core.config import get_settings

_clients: dict[asyncio.AbstractEventLoop, Redis] = {}


def get_redis() -> Redis:
    """取当前事件循环所属的 Redis 客户端；首次使用时创建。"""
    loop = asyncio.get_running_loop()
    client = _clients.get(loop)
    if client is None or loop.is_closed():
        client = Redis.from_url(
            get_settings().redis_url,
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
        _clients[loop] = client
    return client


async def dispose_redis() -> None:
    """归还当前循环持有的连接；在 asyncio.run 关闭循环前调用。"""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    client = _clients.pop(loop, None)
    if client is None:
        return
    try:
        await client.aclose()
    except Exception:
        # 清理失败不阻断任务结果；循环关闭后连接由进程退出兜底。
        pass


__all__ = ["dispose_redis", "get_redis"]
