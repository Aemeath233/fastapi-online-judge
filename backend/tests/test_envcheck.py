"""R1 隔离校验单元测试：证明拒绝是纯配置期判断，先于任何连接与清理。"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import pytest

from tests.envcheck import (
    TestEnvError,
    check_storage_isolation,
    cleanup_test_storage,
    prepare_test_env,
    prepare_test_storage,
    redact,
)

VALID_FILE = {
    "TEST_DATABASE_URL": "postgresql+psycopg://oj:oj@localhost:15432/oj_test",
    "TEST_REDIS_URL": "redis://localhost:16379/9",
    "TEST_CELERY_BROKER_URL": "redis://localhost:16379/1",
    "TEST_CELERY_RESULT_BACKEND": "redis://localhost:16379/2",
}

BUSINESS = {
    "DATABASE_URL": "postgresql+psycopg://oj:oj@localhost:5432/oj",
    "REDIS_URL": "redis://localhost:6379/0",
}


def _env(**overrides: str) -> dict[str, str]:
    env = dict(VALID_FILE)
    env.update(overrides)
    return env


def test_missing_test_vars_fails_with_names():
    for key in VALID_FILE:
        env = {k: v for k, v in VALID_FILE.items() if k != key}
        with pytest.raises(TestEnvError, match=key):
            prepare_test_env(env, env_file=None)


def test_business_env_present_still_uses_test_targets():
    overlay = prepare_test_env({**BUSINESS, **VALID_FILE}, env_file=None)
    assert overlay["APP_ENV"] == "test"
    assert overlay["DATABASE_URL"].endswith("15432/oj_test")
    assert overlay["REDIS_URL"] == "redis://localhost:16379/9"
    assert "http://testserver" in overlay["ALLOWED_ORIGINS"]


def test_missing_everywhere_fails_before_any_connection():
    # 纯函数：抛错时不可能已经建立连接（R1 必验“拒绝先于建库/迁移/TRUNCATE/FLUSHDB”）
    with pytest.raises(TestEnvError, match="TEST_DATABASE_URL"):
        prepare_test_env({}, env_file=None)


def test_pointing_at_business_database_rejected():
    env = _env(
        TEST_DATABASE_URL="postgresql+psycopg://oj:oj@localhost:5432/oj",
        **BUSINESS,
    )
    with pytest.raises(TestEnvError, match="重合"):
        prepare_test_env(env, env_file=None)


def test_pointing_at_business_redis_rejected():
    env = _env(TEST_REDIS_URL="redis://localhost:6379/0", **BUSINESS)
    with pytest.raises(TestEnvError, match="重合"):
        prepare_test_env(env, env_file=None)


def test_default_business_targets_without_env_also_guarded():
    # 无业务环境变量时，业务目标 = 应用默认值，同样参与重合预检
    env = _env(TEST_DATABASE_URL="postgresql+psycopg://oj:oj@localhost:5432/oj")
    with pytest.raises(TestEnvError, match="重合"):
        prepare_test_env(env, env_file=None)


def test_wrong_pg_port_or_dbname_rejected():
    with pytest.raises(TestEnvError, match="端口"):
        prepare_test_env(
            _env(TEST_DATABASE_URL="postgresql+psycopg://oj:oj@localhost:15433/oj_test"), None
        )
    with pytest.raises(TestEnvError, match="数据库名"):
        prepare_test_env(
            _env(TEST_DATABASE_URL="postgresql+psycopg://oj:oj@localhost:15432/oj"), None
        )


def test_non_loopback_or_wrong_scheme_rejected():
    with pytest.raises(TestEnvError, match="协议"):
        prepare_test_env(_env(TEST_DATABASE_URL="postgresql://oj:oj@db:15432/oj_test"), None)
    with pytest.raises(TestEnvError, match="回环"):
        prepare_test_env(_env(TEST_REDIS_URL="redis://10.0.0.5:16379/9"), None)


def test_redis_logical_dbs_must_differ():
    env = _env(TEST_CELERY_BROKER_URL="redis://localhost:16379/9")
    with pytest.raises(TestEnvError, match="互不相同"):
        prepare_test_env(env, None)


def test_redact_hides_password():
    masked = redact("postgresql+psycopg://oj:secret-pass@localhost:15432/oj_test")
    assert "secret-pass" not in masked
    assert "***" in masked


# ---------- P2-R1 文件存储隔离 ----------


def test_storage_equal_to_business_rejected(tmp_path):
    with pytest.raises(TestEnvError, match="相同"):
        check_storage_isolation(str(tmp_path / "data"), str(tmp_path / "data"))


def test_storage_inside_business_rejected(tmp_path):
    with pytest.raises(TestEnvError, match="位于业务存储目录内"):
        check_storage_isolation(str(tmp_path / "data" / "test"), str(tmp_path / "data"))


def test_business_inside_storage_rejected(tmp_path):
    with pytest.raises(TestEnvError, match="业务存储目录位于测试存储目录内"):
        check_storage_isolation(str(tmp_path), str(tmp_path / "business"))


def test_storage_filesystem_root_rejected():
    with pytest.raises(TestEnvError, match="文件系统根"):
        check_storage_isolation(str(Path(Path.cwd().anchor)), str(Path.cwd().anchor))


def test_storage_link_alias_rejected(tmp_path):
    business = tmp_path / "business"
    business.mkdir()
    link = tmp_path / "link"
    try:
        os.symlink(business, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("当前平台不允许创建目录符号链接")
    with pytest.raises(TestEnvError, match="相同"):
        check_storage_isolation(str(link), str(business))


def test_prepare_test_storage_owns_marker_and_isolated_dir(tmp_path):
    environ = dict(VALID_FILE)
    environ["TEST_DATA_DIR"] = str(tmp_path / "business" / "testdata")
    info = prepare_test_storage(environ, None, str(tmp_path))
    try:
        assert info["business_dir"] == str((tmp_path / "business" / "testdata").resolve())
        assert Path(info["test_data_dir"]).is_dir()
        assert Path(info["parent"]) != Path(info["business_dir"])
        marker = json.loads((Path(info["parent"]) / "run.json").read_text(encoding="utf-8"))
        assert marker["run_id"] == info["run_id"]
        assert marker["purpose"] == "fastapi-oj-tests"
        ok, _ = cleanup_test_storage(info["parent"], info["run_id"])
        assert ok is True
        assert not Path(info["parent"]).exists()
    finally:
        if Path(info["parent"]).exists():
            cleanup_test_storage(info["parent"], info["run_id"])


def test_prepare_test_storage_rejects_business_overlap(tmp_path):
    # 业务目录取系统临时根：本轮临时目录必然位于其内，必须创建失败并清理临时父目录
    business = str(Path(tempfile.gettempdir()).resolve())
    with pytest.raises(TestEnvError, match="位于业务存储目录内"):
        prepare_test_storage({"TEST_DATA_DIR": business}, None, str(tmp_path))


def test_cleanup_refuses_foreign_or_outside(tmp_path):
    foreign = tmp_path / "foreign"
    foreign.mkdir()
    (foreign / "run.json").write_text(
        json.dumps({"purpose": "other", "run_id": "x"}), encoding="utf-8"
    )
    ok, reason = cleanup_test_storage(str(foreign), "x")
    assert ok is False and "不匹配" in reason
    ok2, reason2 = cleanup_test_storage(str(tmp_path), "x")
    assert ok2 is False and "标记" in reason2
