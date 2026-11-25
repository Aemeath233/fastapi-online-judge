"""应用配置（pydantic-settings，环境变量优先）。"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=False
    )

    app_env: str = "dev"  # dev | test | prod
    app_name: str = "fastapi-oj"

    # 依赖：DATABASE_URL 显式设置时优先（开发/已有配置）；否则由 POSTGRES_* 组件构造，
    # 用户与密码经 URL.create 编码，避免 @、%、/ 等保留字符破坏连接串。
    database_url: str = ""
    postgres_user: str = "oj"
    postgres_password: str = "oj"
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "oj"
    # 连接池（P7 压测可调；默认值面向单进程 API + 常规并发）
    db_pool_size: int = 10
    db_max_overflow: int = 10
    db_pool_timeout_seconds: float = 10.0
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    # 会话与 CSRF（API_CONTRACT §1.2）
    session_cookie_name: str = "oj_session"
    session_cookie_secure: bool = False
    session_ttl_days: int = 7
    pre_session_ttl_hours: int = 24

    # 生产注册要求验证码；未配置邮件时保持登录与管理员恢复可用。
    email_accounts_enabled: bool = False
    email_code_secret: SecretStr = SecretStr("")
    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_security: Literal["starttls", "tls", "plain"] = "starttls"
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_from: str = ""

    # 受信代理（P7-R）：逗号分隔的代理地址；空表示忽略 X-Forwarded-For（开发直连）
    forwarded_allow_ips: str = ""

    # Origin 允许集合（同源站点地址，逗号分隔）
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080,http://127.0.0.1:8080,http://localhost:8000,http://127.0.0.1:8000"

    # 限流默认值（API_CONTRACT §15.2；[可逆]）
    rate_login_ip_per_minute: int = 10  # 按 IP（契约 §7）
    rate_login_account_per_minute: int = 5  # 按账号
    rate_register_per_hour: int = 5  # 按 IP

    # 密码规则
    password_min_length: int = 8

    # 测试数据私有卷与上传限制（API_CONTRACT §10.2/§13；相对 backend 工作目录）
    test_data_dir: str = "data/testdata"
    upload_zip_max_bytes: int = 104857600  # ZIP 100 MiB
    upload_total_max_bytes: int = 536870912  # 解压总量 512 MiB
    upload_file_max_bytes: int = 16777216  # 单文件 16 MiB
    upload_max_files: int = 2000
    upload_max_cases: int = 500
    upload_ratio_max: int = 200  # 压缩率上限（ZIP 炸弹）
    upload_ratio_floor_bytes: int = 1048576  # 低于此实际字节不查压缩率
    orphan_grace_hours: int = 24  # 孤立临时/内容目录宽限期
    # 跨进程存储写锁的 PostgreSQL advisory lock 命名空间（API 与 CLI 必须一致）
    storage_lock_namespace: str = "oj-testdata-write"

    # 判题（P3）：Worker 通过 REST 调用独立 go-judge 沙箱（A3/A4）
    judge_url: str = "http://127.0.0.1:5050"
    judge_auth_token: str = "dev-judge-token"
    judge_http_timeout_seconds: float = 120.0
    judge_lease_seconds: int = 60
    judge_heartbeat_seconds: int = 10
    judge_max_attempts: int = 3
    judge_total_budget_seconds: int = 180
    judge_compile_cpu_ms: int = 10000
    judge_compile_wall_ms: int = 20000
    judge_compile_memory_bytes: int = 536870912
    judge_compile_proc_limit: int = 64
    judge_run_proc_limit: int = 16
    judge_stderr_bytes: int = 262144
    judge_compile_log_bytes: int = 262144
    judge_budget_overhead_seconds: int = 5
    # 平台执行配置：默认连接 Linux 沙箱；Windows 原生判题须显式启用
    oj_judge_platform: Literal["linux", "windows"] = "linux"
    oj_windows_gpp: str = ""
    oj_windows_python: str = ""

    # 提交限流与待判配额（API_CONTRACT §5.1；[可逆] 默认值）
    submit_rate_per_minute: int = 30
    submit_min_interval_ms: int = 2000
    submit_pending_limit: int = 5
    rankings_cache_seconds: int = 15

    # P6 运维：批量重判与数据保留（[可逆] 默认值）
    batch_rejudge_max_items: int = 50
    batch_rejudge_per_minute: int = 10
    audit_retention_days: int = 180
    judge_log_retention_days: int = 30
    session_retention_days: int = 30
    backup_retention_days: int = 14

    # Dispatcher / 恢复扫描周期（API_CONTRACT §12.5）
    dispatcher_poll_seconds: float = 1.0
    dispatcher_recovery_seconds: float = 15.0
    dispatcher_claim_seconds: int = 30
    outbox_redeliver_seconds: int = 60
    outbox_backoff_base_seconds: float = 1.0
    outbox_backoff_max_seconds: float = 30.0
    outbox_backoff_jitter_seconds: float = 1.0

    log_level: str = "INFO"
    log_json: bool = False

    @field_validator("oj_judge_platform", mode="before")
    @classmethod
    def _normalize_judge_platform(cls, value: object) -> object:
        if value is None or (isinstance(value, str) and not value.strip()):
            return "linux"
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @model_validator(mode="after")
    def _build_database_url(self) -> Settings:
        if not self.database_url:
            self.database_url = URL.create(
                "postgresql+psycopg",
                username=self.postgres_user,
                password=self.postgres_password,
                host=self.postgres_host,
                port=self.postgres_port,
                database=self.postgres_db,
            ).render_as_string(hide_password=False)
        return self

    @property
    def origin_set(self) -> set[str]:
        return {o.strip() for o in self.allowed_origins.split(",") if o.strip()}

    @property
    def is_prod(self) -> bool:
        return self.app_env == "prod"

    @property
    def email_verification_required(self) -> bool:
        return self.is_prod or self.email_accounts_enabled

    @property
    def email_available(self) -> bool:
        return (
            self.email_verification_required
            and bool(self.smtp_host and self.smtp_from)
            and len(self.email_code_secret.get_secret_value()) >= 32
            and bool(self.smtp_username) == bool(self.smtp_password.get_secret_value())
            and (self.smtp_security != "plain" or not (self.is_prod or self.smtp_username))
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
