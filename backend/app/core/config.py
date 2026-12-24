"""Application settings."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="EXPERIMENTIQ_", env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./data/experimentiq.db"
    data_dir: str = "./data"
    upload_dir: str = "./data/uploads"
    max_upload_mb: int = 50
    random_seed: int = 42
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    log_level: str = "INFO"
    # Create tables on startup (local SQLite). Set to false when the schema is
    # managed with Alembic migrations, e.g. in Docker Compose with PostgreSQL.
    auto_create_schema: bool = True
    # Full Monte Carlo validation is long-running; keep it on the CLI by default.
    allow_full_simulation: bool = False

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
