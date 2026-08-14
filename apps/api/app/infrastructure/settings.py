from functools import lru_cache

from pydantic import Field, PositiveFloat, PositiveInt, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=False
    )

    app_env: str = "local"
    app_name: str = "Company Enrichment Backend"
    database_url: str = "postgresql+asyncpg://app:app@db:5432/company_enrichment"
    session_cookie_name: str = "company_enrichment_session"
    session_cookie_secure: bool = False
    session_ttl_hours: PositiveInt = 24
    csv_max_bytes: PositiveInt = 5 * 1024 * 1024
    csv_max_rows: PositiveInt = 10_000
    csv_max_columns: PositiveInt = 200
    worker_poll_interval_seconds: PositiveFloat = 2
    ai_provider: str = "mock"
    ai_max_retries: int = Field(default=3, ge=0, le=10)
    ai_timeout_seconds: PositiveFloat = 120
    ai_retry_base_delay_seconds: float = Field(default=5, ge=0, le=300)
    ai_retry_max_delay_seconds: float = Field(default=60, ge=0, le=600)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.6-flash"
    linkedin_enabled: bool = False
    linkedin_max_concurrency: PositiveInt = 1
    linkedin_min_interval_seconds: float = Field(default=5, ge=0)
    linkedin_max_retries: int = Field(default=3, ge=0, le=10)
    # Apify (LinkedIn scraping via Apify platform)
    apify_api_token: str = ""
    apify_actor_id: str = ""
    apify_posts_actor_id: str = ""
    apify_employees_actor_id: str = ""
    apify_poll_interval_seconds: float = Field(default=3.0, ge=0.5)
    apify_poll_timeout_seconds: float = Field(default=120.0, ge=10.0)
    website_browser_fallback_enabled: bool = True
    website_browser_timeout_seconds: PositiveInt = 25

    @field_validator("database_url")
    @classmethod
    def require_async_postgres(cls, value: str) -> str:
        if not value.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must use postgresql+asyncpg")
        return value

    @field_validator("ai_provider")
    @classmethod
    def validate_ai_provider(cls, value: str) -> str:
        provider = value.strip().casefold()
        if provider not in {"gemini", "mock"}:
            raise ValueError("AI_PROVIDER must be 'gemini' or 'mock'")
        return provider

    @field_validator("apify_actor_id", "apify_posts_actor_id", "apify_employees_actor_id")
    @classmethod
    def normalize_apify_actor_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            return cleaned
        return cleaned.replace("/", "~")


@lru_cache
def get_settings() -> Settings:
    return Settings()
