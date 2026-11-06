"""应用配置（pydantic-settings，环境变量优先）。"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=False
    )

    app_env: str = "dev"  # dev | test | prod
    app_name: str = "fastapi-oj"

    # 依赖
    database_url: str = "postgresql+psycopg://oj:oj@localhost:5432/oj"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    # 会话与 CSRF（API_CONTRACT §1.2）
    session_cookie_name: str = "oj_session"
    session_cookie_secure: bool = False
    session_ttl_days: int = 7
    pre_session_ttl_hours: int = 24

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

    log_level: str = "INFO"
    log_json: bool = False

    @property
    def origin_set(self) -> set[str]:
        return {o.strip() for o in self.allowed_origins.split(",") if o.strip()}

    @property
    def is_prod(self) -> bool:
        return self.app_env == "prod"


@lru_cache
def get_settings() -> Settings:
    return Settings()
