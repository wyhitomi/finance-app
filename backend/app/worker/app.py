"""Procrastinate job queue (PostgreSQL-backed, no Redis)."""

from procrastinate import App, PsycopgConnector

from app.config import get_settings
from app.db.urls import to_libpq

app = App(
    connector=PsycopgConnector(conninfo=to_libpq(get_settings().database_url)),
    import_paths=["app.worker.tasks"],
)
