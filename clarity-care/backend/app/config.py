"""Clarity Care – application configuration."""

from __future__ import annotations

import os
from pathlib import Path
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict
from dotenv import load_dotenv

# Load .env from project root
_env_path = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(_env_path)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_env_path),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── Gemini AI ──────────────────────────────────────────
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    # ── Database ───────────────────────────────────────────
    supabase_db_url: str = ""  # empty → SQLite fallback
    sqlite_path: str = str(
        Path(__file__).resolve().parents[2] / "db" / "clarity_care.db"
    )

    # ── App ────────────────────────────────────────────────
    app_env: str = "development"
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    allowed_origins: list[str] = ["*"]

    @property
    def use_sqlite(self) -> bool:
        return not self.supabase_db_url


@lru_cache()
def get_settings() -> Settings:
    return Settings()
