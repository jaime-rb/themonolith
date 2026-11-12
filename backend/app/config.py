"""Application settings loaded from the environment."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.constants import STUB_PROVIDERS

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
    # Recorded listening audio is optional and usually licensed, so it is not
    # committed. Tasks whose file is missing fall back to browser synthesis.
    listening_audio_dir: Path = REPO_ROOT / "data" / "audio" / "listening"

    # --- Transcription (local, faster-whisper) ------------------------------
    # No cloud speech-to-text: the model runs on this machine.
    transcription_enabled: bool = True
    # "inline" runs the queue in a background thread of the API process;
    # "off" leaves it to `python -m app.worker`.
    transcription_worker: str = "inline"
    whisper_model_size: str = "base"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    whisper_beam_size: int = 5
    whisper_language: str | None = None
    whisper_download_root: Path | None = None
    transcription_max_attempts: int = 3

    llm_provider: str = "stub"
    llm_model: str = "curated-stub-v1"
    llm_api_key: str | None = None
    # Only used by remote providers; ignored by the offline stub.
    llm_base_url: str | None = None
    llm_timeout_seconds: float = 60.0
    llm_temperature: float = 0.7
    llm_max_tokens: int = 2000

    auto_create_db: bool = True
    auto_seed: bool = True

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # --- Local profiles -----------------------------------------------------
    # The cookie only identifies a profile on this device; it is not a security
    # boundary. The secret is generated once per installation if not provided.
    session_cookie_name: str = "cambridge_profile"
    session_secret: str | None = None
    session_max_age_days: int = 180
    session_cookie_secure: bool = False

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def llm_ready(self) -> bool:
        """True when the selected provider can be used without further setup."""

        provider = (self.llm_provider or "stub").lower().strip()
        if provider in STUB_PROVIDERS:
            return True
        return bool(self.llm_api_key)

    @property
    def transcription_active(self) -> bool:
        """True when the inline worker should run in this process."""

        return self.transcription_enabled and self.transcription_worker.lower().strip() == "inline"

    def ensure_directories(self) -> None:
        (REPO_ROOT / "database").mkdir(parents=True, exist_ok=True)
        self.listening_audio_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings
