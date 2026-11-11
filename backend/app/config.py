"""Application settings loaded from the environment."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CAMBRIDGE_",
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Cambridge English Trainer"
    environment: str = "local"

    database_url: str = f"sqlite:///{REPO_ROOT / 'database' / 'cambridge.db'}"

    data_dir: Path = REPO_ROOT / "data"
    syllabus_dir: Path = REPO_ROOT / "data" / "syllabus"
    examples_dir: Path = REPO_ROOT / "data" / "examples"

    llm_provider: str = "stub"
    llm_model: str = "curated-stub-v1"
    llm_api_key: str | None = None

    auto_create_db: bool = True
    auto_seed: bool = True

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    def ensure_directories(self) -> None:
        (REPO_ROOT / "database").mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings
