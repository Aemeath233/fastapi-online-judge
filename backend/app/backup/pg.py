"""PostgreSQL 客户端调用：连接参数解析、凭据脱敏与子进程执行（A7R.3）。

凭据只通过 ``PGPASSWORD`` 环境变量传给客户端，不出现在命令行参数中；子进程的
stdout/stderr 在进入日志或异常之前统一经过 :class:`Redactor`，因此失败路径也
不会带出密码或完整连接串。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

from sqlalchemy.engine import make_url


class BackupError(RuntimeError):
    """带阶段标识的运维错误；消息必须已脱敏。"""

    def __init__(self, stage: str, message: str, *, hint: str | None = None):
        super().__init__(message)
        self.stage = stage
        self.message = message
        self.hint = hint


@dataclass(frozen=True)
class PgTarget:
    """数据库连接参数（不含完整连接串，便于安全输出）。"""

    host: str
    port: int
    user: str
    database: str
    password: str | None = field(default=None, repr=False)
    sslmode: str | None = None

    @classmethod
    def parse(cls, url: str) -> PgTarget:
        try:
            parsed = make_url(url)
        except Exception:
            raise BackupError(
                "connection", "数据库连接串格式无效", hint="检查 DATABASE_URL / TARGET_DATABASE_URL"
            ) from None
        if not parsed.drivername.startswith("postgresql"):
            raise BackupError("connection", "仅支持 PostgreSQL 连接串")
        if not parsed.host or not parsed.database:
            raise BackupError("connection", "数据库连接串缺少主机或库名")
        query = dict(parsed.query)
        sslmode_value = query.get("sslmode")
        return cls(
            host=parsed.host,
            port=int(parsed.port or 5432),
            user=parsed.username or "postgres",
            database=parsed.database,
            password=parsed.password,
            sslmode=sslmode_value if isinstance(sslmode_value, str) else None,
        )

    @property
    def label(self) -> str:
        """可安全输出的目标短名：host:port/database（无用户与密码）。"""
        return f"{self.host}:{self.port}/{self.database}"

    def with_database(self, database: str) -> PgTarget:
        return PgTarget(
            host=self.host,
            port=self.port,
            user=self.user,
            database=database,
            password=self.password,
            sslmode=self.sslmode,
        )

    def client_args(self) -> list[str]:
        return ["-h", self.host, "-p", str(self.port), "-U", self.user, "-d", self.database]

    def child_env(self) -> dict[str, str]:
        env = dict(os.environ)
        env.setdefault("PGCONNECT_TIMEOUT", "10")
        if self.password:
            env["PGPASSWORD"] = self.password
        if self.sslmode:
            env["PGSSLMODE"] = self.sslmode
        return env


class Redactor:
    """把密码、连接串等秘密替换为 ``***``；同一实例可重复使用。"""

    def __init__(self, secrets: list[str], needles: list[str]):
        self._secrets = [s for s in secrets if s]
        self._needles = sorted({n for n in needles if n}, key=len, reverse=True)
        self._secrets.sort(key=len, reverse=True)

    @classmethod
    def for_target(cls, target: PgTarget, *urls: str) -> Redactor:
        secrets: list[str] = []
        needles: list[str] = []
        if target.password:
            secrets.extend([target.password, quote(target.password, safe="")])
        for url in urls:
            if not url:
                continue
            needles.append(url)
            # SQLAlchemy 的 +psycopg 驱动串与客户端串都要覆盖
            needles.append(url.replace("postgresql+psycopg", "postgresql"))
        return cls(secrets, needles)

    def __call__(self, text: str | None) -> str:
        if not text:
            return ""
        redacted = text
        for needle in self._needles:
            redacted = redacted.replace(needle, "[redacted-url]")
        for secret in self._secrets:
            redacted = redacted.replace(secret, "***")
        return redacted


def require_tools(names: tuple[str, ...], stage: str) -> None:
    missing = [name for name in names if shutil.which(name) is None]
    if missing:
        raise BackupError(
            stage,
            f"缺少命令：{', '.join(missing)}",
            hint="把 PostgreSQL 客户端 bin 目录加入 PATH 后重试",
        )


def run_tool(
    args: list[str],
    *,
    target: PgTarget,
    redactor: Redactor,
    stage: str,
    timeout: int = 3600,
    check: bool = True,
    quiet: bool = False,
) -> subprocess.CompletedProcess[str]:
    """同步执行客户端命令（调用方放在线程中，避免阻塞异步快照事务）。

    ``quiet=True`` 把标准输出写入空设备：恢复脚本里的 ``setval`` 等查询结果
    不属于诊断信息，也不应进入日志；错误仍从 stderr 读取并脱敏。
    """
    executable = shutil.which(args[0])
    if executable is None:
        raise BackupError(stage, f"缺少命令：{args[0]}")
    try:
        completed = subprocess.run(  # noqa: S603 - 参数为固定工具名与已校验的目标参数
            [executable, *args[1:]],
            env=target.child_env(),
            stdout=subprocess.DEVNULL if quiet else subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise BackupError(stage, f"{stage} 超时（{timeout}s）") from None
    except OSError as exc:
        raise BackupError(stage, f"{stage} 无法启动：{redactor(str(exc))}") from None
    if check and completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()[-1200:]
        raise BackupError(
            stage,
            f"{stage} 失败（exit={completed.returncode}）：{redactor(detail)}",
        )
    return completed


def psql(
    target: PgTarget,
    sql: str,
    *,
    redactor: Redactor,
    stage: str,
    timeout: int = 300,
    check: bool = True,
) -> str:
    completed = run_tool(
        ["psql", *target.client_args(), "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-c", sql],
        target=target,
        redactor=redactor,
        stage=stage,
        timeout=timeout,
        check=check,
    )
    return completed.stdout.strip()


def psql_json(
    target: PgTarget,
    sql: str,
    *,
    redactor: Redactor,
    stage: str,
    timeout: int = 300,
) -> Any:
    """查询返回 JSON 文本；查询失败必须显式失败，不能当作空结果。"""
    raw = psql(target, sql, redactor=redactor, stage=stage, timeout=timeout)
    if not raw:
        raise BackupError(stage, "数据库查询未返回结果")
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise BackupError(stage, f"数据库查询结果不是合法 JSON：{redactor(raw[:200])}") from None


def quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'
