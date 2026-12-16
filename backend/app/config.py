from __future__ import annotations

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # OpenRouter LLM
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    llm_primary_model: str = "z-ai/glm-5.3:free"
    llm_fallback_models: str = (
        "nvidia/nemotron-3-ultra-550b-a55b:free,nvidia/nemotron-3.5-super-vl:free,"
        "google/gemma-4-31b-it:free,nvidia/nemotron-3.5-lightning:free"
    )
    llm_max_concurrency: int = 2
    llm_timeout_seconds: int = 45

    # News Provider
    news_provider: str = "ddg_yf"
    tavily_api_key: str = ""

    # Database (SQLite by default for zero-Docker local start; override with PostgreSQL in Docker/VPS)
    database_url: str = "sqlite+aiosqlite:///./investgenius.db"

    # Optional Super-Account Login Gate (leave blank for open local mode)
    auth_username: str = ""
    auth_password: str = ""
    auth_secret_key: str = ""
    auth_cookie_secure: bool = False

    # API & Anti-Abuse
    admin_passcode: str = ""
    daily_rate_limit_per_ip: int = 3
    app_env: str = "development"
    log_level: str = "INFO"

    @property
    def auth_enabled(self) -> bool:
        return bool(self.auth_username.strip() and self.auth_password.strip())

    @property
    def fallback_model_list(self) -> list[str]:
        return [m.strip() for m in self.llm_fallback_models.split(",") if m.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
