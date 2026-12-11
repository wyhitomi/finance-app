"""Application settings, loaded from environment variables."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FINAPP_", env_file=".env", extra="ignore")

    env: str = "dev"
    # Connection used by the API: a role WITHOUT BYPASSRLS.
    database_url: str = "postgresql+asyncpg://finance_api:finance_api@localhost:5432/finance"
    # Connection used by migrations and seed: the table owner role.
    migrations_database_url: str = (
        "postgresql+psycopg://finance_owner:finance_owner@localhost:5432/finance"
    )
    timezone: str = "America/Sao_Paulo"
    default_currency: str = "BRL"
    default_locale: str = "pt-BR"


@lru_cache
def get_settings() -> Settings:
    return Settings()
