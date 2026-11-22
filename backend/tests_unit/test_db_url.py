"""R6：连接串构造、显式 URL 优先级与 Alembic 百分号转义。"""

from __future__ import annotations

from alembic.config import Config
from sqlalchemy.engine import make_url

from app.core.config import Settings


def test_components_encode_reserved_characters() -> None:
    settings = Settings(
        database_url="",
        postgres_user="oj",
        postgres_password="p@ss%word/with space",
        postgres_host="db",
        postgres_port=5432,
        postgres_db="oj",
    )
    assert settings.database_url.startswith("postgresql+psycopg://oj:")
    parsed = make_url(settings.database_url)
    assert parsed.username == "oj"
    assert parsed.password == "p@ss%word/with space"
    assert parsed.host == "db"
    assert parsed.port == 5432
    assert parsed.database == "oj"
    assert "%40" in settings.database_url and "%25" in settings.database_url


def test_explicit_database_url_wins() -> None:
    explicit = "postgresql+psycopg://explicit:p%40ss%25word@db:5432/other"
    settings = Settings(
        database_url=explicit,
        postgres_user="ignored",
        postgres_password="ignored",
        postgres_db="ignored",
    )
    assert settings.database_url == explicit
    assert make_url(settings.database_url).password == "p@ss%word"


def test_alembic_config_percent_escaping_round_trips() -> None:
    settings = Settings(database_url="", postgres_password="p@ss%word")
    assert "%" in settings.database_url
    config = Config()
    config.set_main_option("sqlalchemy.url", settings.database_url.replace("%", "%%"))
    assert config.get_main_option("sqlalchemy.url") == settings.database_url
