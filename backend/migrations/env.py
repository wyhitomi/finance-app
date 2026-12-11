"""Alembic environment.

Migrations run as the table-owner role (finance_owner) through psycopg (sync), which
accepts multi-statement SQL scripts such as the Procrastinate schema.
"""

from alembic import context
from sqlalchemy import create_engine

from app.config import get_settings
from app.db.urls import to_sqlalchemy_psycopg

config = context.config


def _url() -> str:
    url: str = config.attributes.get("url") or get_settings().migrations_database_url
    return to_sqlalchemy_psycopg(url)


def run_migrations_offline() -> None:
    context.configure(url=_url(), literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(_url())
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=None)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
