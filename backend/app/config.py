"""Application configuration loaded from environment / .env.

Secrets are read from the environment and never logged. The project root
`.env` (D:\\project tracker\\.env) is loaded automatically.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Repo layout:  <root>/backend/app/config.py  -> root is two parents up from app/
BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    # Load the project-root .env first, then a backend-local .env if present.
    model_config = SettingsConfigDict(
        env_file=(PROJECT_ROOT / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    database_url: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    github_token: str = ""

    max_concurrent_evaluations: int = 3
    evaluator_version: str = "v1"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    # Regex of additional allowed origins. Defaults to any *.vercel.app domain so
    # Vercel production + preview deployments work without redeploying the API.
    cors_origin_regex: str = r"https://.*\.vercel\.app"
    max_upload_mb: int = 10

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def has_database(self) -> bool:
        return bool(self.database_url.strip())

    @property
    def has_gemini(self) -> bool:
        return bool(self.gemini_api_key.strip())

    @property
    def normalized_database_url(self) -> str:
        """Ensure SQLAlchemy uses the psycopg (v3) driver for postgres URLs."""
        url = self.database_url.strip()
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://"):]
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
