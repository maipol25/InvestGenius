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
    llm_primary_model: str = "nvidia/nemotron-3.5-super-vl:free"
    llm_fallback_models: str = (
        "google/gemma-4-31b-it:free,nvidia/nemotron-3.5-lightning:free,z-ai/glm-5.3:free"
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

    # Observability (Langfuse — optional, auto-disabled when keys are blank)
    langfuse_enabled: bool = True
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_base_url: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    # Daily Zero-Token Portfolio Alert Monitor (Optional)
    daily_alert_enabled: bool = False
    daily_alert_hour_hkt: int = 16
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    alert_webhook_url: str = ""

    @property
    def auth_enabled(self) -> bool:
        return bool(self.auth_username.strip() and self.auth_password.strip())

    @property
    def langfuse_endpoint(self) -> str:
        return (self.langfuse_base_url.strip() or self.langfuse_host.strip() or "https://cloud.langfuse.com")

    @property
    def langfuse_active(self) -> bool:
        return bool(
            self.langfuse_enabled
            and self.langfuse_public_key.strip()
            and self.langfuse_secret_key.strip()
        )

    @property
    def fallback_model_list(self) -> list[str]:
        return [m.strip() for m in self.llm_fallback_models.split(",") if m.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
