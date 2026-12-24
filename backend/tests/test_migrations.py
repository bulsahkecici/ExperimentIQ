"""The Alembic migrations must produce exactly the schema the models declare."""

from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine

from app.database.session import Base
from app.models import entities  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]


def test_migrations_match_models(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'migrated.db'}"
    monkeypatch.setenv("EXPERIMENTIQ_DATABASE_URL", url)
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        config = Config(str(ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(ROOT / "backend" / "migrations"))
        command.upgrade(config, "head")
    finally:
        get_settings.cache_clear()
    engine = create_engine(url)
    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    assert diff == []
