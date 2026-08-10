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
    linkedin_enabled: bool = False
    linkedin_max_concurrency: PositiveInt = 1
    linkedin_min_interval_seconds: float = Field(default=5, ge=0)
    linkedin_max_retries: int = Field(default=3, ge=0, le=10)

    @field_validator("database_url")
    @classmethod
    def require_async_postgres(cls, value: str) -> str:
        if not value.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must use postgresql+asyncpg")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
