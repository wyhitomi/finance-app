"""Application settings, loaded from environment variables (prefix FINAPP_)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FINAPP_", env_file=".env", extra="ignore")

    env: str = "dev"
    # Connection used by the API and worker: a role WITHOUT BYPASSRLS.
    database_url: str = "postgresql+asyncpg://finance_api:finance_api@localhost:5432/finance"
    # Connection used by migrations and seed: the table owner role.
    migrations_database_url: str = (
        "postgresql+psycopg://finance_owner:finance_owner@localhost:5432/finance"
    )
    timezone: str = "America/Sao_Paulo"
    default_currency: str = "BRL"
    default_locale: str = "pt-BR"

    # WebAuthn relying party. Changing rp_id invalidates every registered passkey.
    public_origin: str = "https://financas.localhost"
    rp_id: str = "financas.localhost"
    rp_name: str = "Finanças"

    # 32-byte urlsafe-base64 key for encrypting TOTP secrets at rest.
    encryption_key: str = ""

    # Sessions
    session_cookie: str = "finapp_session"
    challenge_cookie: str = "finapp_challenge"
    session_ttl_hours: int = 24 * 7  # absolute lifetime
    session_idle_minutes: int = 12 * 60  # idle timeout
    cookie_secure: bool = True

    # Brute-force protection
    login_rate_per_ip: int = 30  # attempts per window
    login_rate_per_account: int = 10
    login_rate_window_minutes: int = 15
    lockout_threshold: int = 5  # consecutive failures
    lockout_minutes: int = 15
    invitation_ttl_hours: int = 72


@lru_cache
def get_settings() -> Settings:
    return Settings()
