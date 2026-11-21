"""开发服务器入口：`uv run python -m app [--host] [--port]`。

Windows 上 psycopg 异步需要 SelectorEventLoop，而 uvicorn（>=0.36）在
Windows 上通过 `asyncio_loop_factory` **强制**返回 ProactorEventLoop，
事件循环 policy 对其无效。因此：

1. 设置 `WindowsSelectorEventLoopPolicy`（覆盖 CLI/子导入场景）；
2. `uvicorn.run(..., loop="none")` —— 让 uvicorn 不自带 loop factory，
   按 policy 创建事件循环（即 SelectorEventLoop）。

不直接用 `uvicorn app.main:app` 还有一个原因：命令行方式在导入应用前
即已进入 uvicorn 启动链。Linux 生产/CI 不受影响（默认即 Selector）。
"""

from __future__ import annotations

import argparse
import asyncio
import sys


def main(argv: list[str] | None = None) -> None:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    parser = argparse.ArgumentParser(prog="python -m app", description="FastAPI OJ 开发服务器")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--log-level", default="warning")
    args = parser.parse_args(argv)

    import uvicorn

    from app.core.config import get_settings

    # 受信代理显式限定：默认空串，开发直连忽略 X-Forwarded-For；
    # 生产将 FORWARDED_ALLOW_IPS 设为 Nginx（或仅承载可信入口的私有代理）地址。
    settings = get_settings()
    uvicorn.run(
        "app.main:app",
        host=args.host,
        port=args.port,
        log_level=args.log_level,
        loop="none",  # Windows 下走 policy（SelectorEventLoop），绕开 Proactor 强制
        forwarded_allow_ips=settings.forwarded_allow_ips,
    )


if __name__ == "__main__":
    main()
