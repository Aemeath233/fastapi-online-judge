"""R1 隔离校验单元测试：证明拒绝是纯配置期判断，先于任何连接与清理。"""

from __future__ import annotations

import pytest

from tests.envcheck import TestEnvError, prepare_test_env, redact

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
