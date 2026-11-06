"""Dispatcher 进程入口：``python -m app.dispatcher``（API 与 Worker 之外独立运行）。"""

from __future__ import annotations

import asyncio

from app.judge.dispatcher import run_forever


def main() -> None:
    asyncio.run(run_forever())


if __name__ == "__main__":
    main()
