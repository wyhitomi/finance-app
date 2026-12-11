"""Helpers to derive driver-specific connection strings from one setting."""


def to_libpq(url: str) -> str:
    """Turn a SQLAlchemy URL (postgresql+asyncpg://...) into a libpq/psycopg URL."""
    for prefix in ("postgresql+asyncpg://", "postgresql+psycopg://"):
        if url.startswith(prefix):
            return "postgresql://" + url[len(prefix) :]
    return url


def to_sqlalchemy_psycopg(url: str) -> str:
    """Turn any postgres URL into a SQLAlchemy psycopg (v3) URL."""
    return "postgresql+psycopg://" + to_libpq(url)[len("postgresql://") :]
