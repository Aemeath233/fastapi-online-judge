"""真实沙箱测试的子进程 Worker（用于验证进程被强制终止后的租约恢复）。"""

from __future__ import annotations

import asyncio
import sys

from app.judge.runner import execute_run


def main() -> None:
    asyncio.run(execute_run(int(sys.argv[1])))


if __name__ == "__main__":
    main()
