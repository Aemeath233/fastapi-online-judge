"""测试目标校验（R1）：纯函数，无任何网络连接。

在 conftest 导入 app、建库、迁移、TRUNCATE、FLUSHDB 之前执行；
违反隔离约束时抛 TestEnvError，确保拒绝发生在一切连接与清理之前。
"""

from __future__ import annotations

import json
import shutil
import tempfile
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

# 业务目标（app/core/config.py 默认值），用于“测试指向业务目标”的预检
_DEV_DATABASE_URL = "postgresql+psycopg://oj:oj@localhost:5432/oj"
_DEV_REDIS_URL = "redis://localhost:6379/0"
_DEV_CELERY_BROKER_URL = "redis://localhost:6379/1"
_DEV_CELERY_RESULT_BACKEND = "redis://localhost:6379/2"

REQUIRED_TEST_VARS = (
    "TEST_DATABASE_URL",
    "TEST_REDIS_URL",
    "TEST_CELERY_BROKER_URL",
    "TEST_CELERY_RESULT_BACKEND",
)

# 测试部署约束（与 deploy/compose.test.yml 对应）
_TEST_PG_PORT = 15432
_TEST_PG_DB = "/oj_test"
_TEST_REDIS_PORT = 16379
_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}

_DEFAULT_TEST_ORIGINS = "http://testserver,http://localhost:5173,http://localhost:8000"


class TestEnvError(RuntimeError):
    """测试配置无效；发生在任何连接、迁移与清理之前。"""

    __test__ = False  # 非测试类，避免 pytest 收集


# --- 文件存储隔离（P2-R1） ---

STORAGE_MARKER_NAME = "run.json"
STORAGE_MARKER_PURPOSE = "fastapi-oj-tests"


def resolve_business_test_data_dir(
    environ: Mapping[str, str], env_file: str | None, backend_dir: str
) -> str:
    """业务存储目录：进程环境 > 项目 .env > 应用默认 data/testdata（相对 backend）。"""
    raw = environ.get("TEST_DATA_DIR") or load_env_file(env_file or "").get("TEST_DATA_DIR")
    path = Path(raw or "data/testdata")
    if not path.is_absolute():
        path = Path(backend_dir) / path
    return str(path.resolve())


def check_storage_isolation(test_dir: str, business_dir: str) -> None:
    """测试存储目录必须与业务目录解析后互不相等、互不包含（含符号链接重定向）。"""
    test_path = Path(test_dir).resolve()
    business_path = Path(business_dir).resolve()
    if test_path == Path(test_path.anchor):
        raise TestEnvError(f"测试存储目录不能是文件系统根：{test_path}")
    if test_path == business_path:
        raise TestEnvError(
            f"测试存储目录与业务存储目录相同（{test_path}）；拒绝在业务目录上执行测试清理"
        )
    if business_path in test_path.parents:
        raise TestEnvError(
            f"测试存储目录位于业务存储目录内（{test_path} ⊂ {business_path}）；拒绝执行测试清理"
        )
    if test_path in business_path.parents:
        raise TestEnvError(
            f"业务存储目录位于测试存储目录内（{business_path} ⊂ {test_path}）；拒绝执行测试清理"
        )


def prepare_test_storage(
    environ: Mapping[str, str], env_file: str | None, backend_dir: str
) -> dict[str, str]:
    """创建本轮独立临时存储空间并校验归属，返回注入进程的环境信息。

    目录布局：<parent>/run.json（用途 + run_id 标记）、<parent>/testdata（应用存储根）。
    任何校验失败都会先清理临时父目录再抛错，不留下无主资源。
    """
    business = resolve_business_test_data_dir(environ, env_file, backend_dir)
    run_id = uuid4().hex
    parent = Path(tempfile.mkdtemp(prefix="oj-p2-testdata-")).resolve()
    test_root = parent / "testdata"
    try:
        test_root.mkdir(parents=True, exist_ok=False)
        marker = {
            "purpose": STORAGE_MARKER_PURPOSE,
            "run_id": run_id,
            "created_at": datetime.now(UTC).isoformat(),
        }
        (parent / STORAGE_MARKER_NAME).write_text(
            json.dumps(marker, ensure_ascii=False), encoding="utf-8"
        )
        check_storage_isolation(str(test_root), business)
    except BaseException:
        shutil.rmtree(parent, ignore_errors=True)
        raise
    return {
        "parent": str(parent),
        "test_data_dir": str(test_root),
        "run_id": run_id,
        "business_dir": business,
    }


def cleanup_test_storage(
    parent: str, run_id: str, business_dir: str | None = None
) -> tuple[bool, str]:
    """仅清理本轮拥有的临时空间；标记/位置/归属不符时拒绝并返回原因。"""
    path = Path(parent)
    resolved = path.resolve()
    if resolved != path:
        return False, f"临时目录存在链接重定向：{path} -> {resolved}"
    temp_root = Path(tempfile.gettempdir()).resolve()
    if temp_root not in resolved.parents:
        return False, f"临时目录不在系统临时目录内：{resolved}"
    if resolved == Path(resolved.anchor):
        return False, f"拒绝删除文件系统根：{resolved}"
    if business_dir is not None:
        business = Path(business_dir).resolve()
        if resolved == business or business in resolved.parents or resolved in business.parents:
            return False, f"临时目录与业务存储目录重合或包含，拒绝清理：{resolved} vs {business}"
    try:
        marker = json.loads((resolved / STORAGE_MARKER_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return False, f"运行标记缺失或不可读（{resolved}）：{exc}"
    if marker.get("purpose") != STORAGE_MARKER_PURPOSE or marker.get("run_id") != run_id:
        return False, f"运行标记不匹配，拒绝清理：{resolved}"
    try:
        shutil.rmtree(resolved)
    except OSError as exc:
        return False, f"清理失败，残留资源 {resolved}：{exc}"
    return True, ""


def load_env_file(path: str) -> dict[str, str]:
    """极简 KEY=VALUE 解析（# 注释、空行、可选引号）；文件不存在返回 {}。"""
    values: dict[str, str] = {}
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.readlines()
    except FileNotFoundError:
        return {}
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key:
            values[key] = val
    return values


def redact(url: str) -> str:
    """诊断输出脱敏：隐藏 URL 中的口令。"""
    parts = urlsplit(url)
    if parts.password is None and "@" not in parts.netloc:
        return url
    host = parts.hostname or ""
    if parts.port:
        host = f"{host}:{parts.port}"
    return f"{parts.scheme}://***:***@{host}{parts.path}"


def _require_loopback(parts, label: str) -> None:
    if parts.scheme not in ("postgresql+psycopg", "redis"):
        raise TestEnvError(
            f"{label} 协议不合规：{parts.scheme}（要求 postgresql+psycopg:// 或 redis://）"
        )
    if not parts.hostname or parts.hostname not in _LOOPBACK_HOSTS:
        raise TestEnvError(f"{label} 主机必须是本机回环地址，实际为 {parts.hostname!r}")
    if parts.scheme == "postgresql+psycopg" and (not parts.username or not parts.password):
        raise TestEnvError(f"{label} 缺少用户名或口令")


def _db_tuple(url: str):
    p = urlsplit(url)
    db = (p.path or "/").lstrip("/") or None
    return (p.scheme, p.hostname, p.port, db)


def _redis_db(url: str) -> int:
    db = (urlsplit(url).path or "/0").lstrip("/")
    if not db.isdigit():
        raise TestEnvError(f"Redis URL 缺少合法 logical DB：{redact(url)}")
    return int(db)


def prepare_test_env(environ: Mapping[str, str], env_file: str | None = None) -> dict[str, str]:
    """校验 TEST_* 目标，返回应写入测试进程的环境覆盖；违规抛 TestEnvError。

    进程环境优先于 .env.test 文件；全部为纯字符串检查，不建立任何连接。
    """
    file_vals: dict[str, str] = load_env_file(env_file) if env_file else {}

    effective = {}
    for key in REQUIRED_TEST_VARS:
        val = environ.get(key) or file_vals.get(key)
        if not val:
            raise TestEnvError(
                f"缺少必需测试配置 {key}（进程环境或 {env_file or '.env.test'}）；"
                "测试拒绝回退到业务目标"
            )
        effective[key] = val

    # --- 与业务目标重合预检（业务值取进程环境，缺省为应用默认值）---
    # 先于端口/库名等形态校验：一旦测试目标即业务目标，直接点名“重合”，
    # 避免被更细的形态错误掩盖真正危险（在业务资源上连接/清理）。
    business = {
        "DATABASE_URL": environ.get("DATABASE_URL") or _DEV_DATABASE_URL,
        "REDIS_URL": environ.get("REDIS_URL") or _DEV_REDIS_URL,
        "CELERY_BROKER_URL": environ.get("CELERY_BROKER_URL") or _DEV_CELERY_BROKER_URL,
        "CELERY_RESULT_BACKEND": environ.get("CELERY_RESULT_BACKEND") or _DEV_CELERY_RESULT_BACKEND,
    }
    pairs = [
        (
            "DATABASE_URL",
            _db_tuple(effective["TEST_DATABASE_URL"]),
            _db_tuple(business["DATABASE_URL"]),
        ),
        ("REDIS_URL", _db_tuple(effective["TEST_REDIS_URL"]), _db_tuple(business["REDIS_URL"])),
        (
            "CELERY_BROKER_URL",
            _db_tuple(effective["TEST_CELERY_BROKER_URL"]),
            _db_tuple(business["CELERY_BROKER_URL"]),
        ),
        (
            "CELERY_RESULT_BACKEND",
            _db_tuple(effective["TEST_CELERY_RESULT_BACKEND"]),
            _db_tuple(business["CELERY_RESULT_BACKEND"]),
        ),
    ]
    for name, test_t, biz_t in pairs:
        if test_t == biz_t:
            raise TestEnvError(
                f"{name} 的测试目标与业务目标重合（{redact(effective['TEST_' + name])}）；"
                "禁止在业务资源上执行测试连接与清理"
            )

    # --- PostgreSQL 约束 ---
    pg = urlsplit(effective["TEST_DATABASE_URL"])
    _require_loopback(pg, "TEST_DATABASE_URL")
    if pg.port != _TEST_PG_PORT:
        raise TestEnvError(f"TEST_DATABASE_URL 端口必须为 {_TEST_PG_PORT}，实际 {pg.port}")
    if pg.path != _TEST_PG_DB:
        raise TestEnvError(
            f"TEST_DATABASE_URL 数据库名必须为 {_TEST_PG_DB.lstrip('/')}，实际 {pg.path}"
        )

    # --- Redis 约束 ---
    redis_urls = {
        "TEST_REDIS_URL": effective["TEST_REDIS_URL"],
        "TEST_CELERY_BROKER_URL": effective["TEST_CELERY_BROKER_URL"],
        "TEST_CELERY_RESULT_BACKEND": effective["TEST_CELERY_RESULT_BACKEND"],
    }
    dbs: dict[str, int] = {}
    for name, url in redis_urls.items():
        parts = urlsplit(url)
        _require_loopback(parts, name)
        if parts.port != _TEST_REDIS_PORT:
            raise TestEnvError(f"{name} 端口必须为 {_TEST_REDIS_PORT}，实际 {parts.port}")
        dbs[name] = _redis_db(url)
    if len(set(dbs.values())) != len(dbs):
        raise TestEnvError(f"测试 Redis 三个目标的 logical DB 必须互不相同：{dbs}")

    origins = (
        environ.get("ALLOWED_ORIGINS") or file_vals.get("ALLOWED_ORIGINS") or _DEFAULT_TEST_ORIGINS
    )
    origin_list = [o.strip() for o in origins.split(",") if o.strip()]
    if "http://testserver" not in origin_list:
        origin_list.insert(0, "http://testserver")

    return {
        "APP_ENV": "test",
        **effective,
        "DATABASE_URL": effective["TEST_DATABASE_URL"],
        "REDIS_URL": effective["TEST_REDIS_URL"],
        "CELERY_BROKER_URL": effective["TEST_CELERY_BROKER_URL"],
        "CELERY_RESULT_BACKEND": effective["TEST_CELERY_RESULT_BACKEND"],
        "ALLOWED_ORIGINS": ",".join(origin_list),
    }
