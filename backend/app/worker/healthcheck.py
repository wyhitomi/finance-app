"""Container healthcheck for the worker: the queue database must answer."""

import sys

import psycopg

from app.config import get_settings
from app.db.urls import to_libpq


def main() -> int:
    try:
        with psycopg.connect(to_libpq(get_settings().database_url), connect_timeout=3) as conn:
            conn.execute("SELECT 1 FROM procrastinate_jobs LIMIT 1")
    except psycopg.Error as exc:
        print(f"unhealthy: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
