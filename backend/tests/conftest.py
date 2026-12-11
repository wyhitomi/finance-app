"""Shared fixtures: a disposable PostgreSQL 16 database with the real roles and migrations.

By default a postgres:16-alpine container is started with testcontainers. Set
TEST_DATABASE_URL to a *superuser* URL of a disposable server to use it instead.
"""

import os
import secrets
from collections.abc import Iterator
from dataclasses import dataclass

import psycopg
import pytest
from alembic import command
from alembic.config import Config

# Test-time settings, before anything reads them (get_settings is cached).
os.environ.setdefault("FINAPP_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
os.environ.setdefault("FINAPP_PUBLIC_ORIGIN", "https://financas.localhost")
os.environ.setdefault("FINAPP_RP_ID", "financas.localhost")
os.environ.setdefault("FINAPP_ENV", "test")

pytest_plugins = ["tests.world", "tests.api_fixtures"]

OWNER_PW = "owner-test-pw"
API_PW = "api-test-pw"


@dataclass(frozen=True)
class TestDatabase:
    __test__ = False  # not a test class, despite the name

    admin_url: str  # superuser, test database
    owner_url: str  # finance_owner (migrations, seed)
    api_url: str  # finance_api (RLS applies)

    def sqlalchemy(self, url: str, driver: str = "asyncpg") -> str:
        return url.replace("postgresql://", f"postgresql+{driver}://", 1)


def _with_db(url: str, dbname: str, user: str | None = None, pw: str | None = None) -> str:
    conninfo = psycopg.conninfo.conninfo_to_dict(url)
    conninfo["dbname"] = dbname
    if user:
        conninfo["user"] = user
        conninfo["password"] = pw
    host = conninfo.get("host", "localhost")
    port = conninfo.get("port", 5432)
    auth = f"{conninfo['user']}:{conninfo.get('password', '')}"
    return f"postgresql://{auth}@{host}:{port}/{dbname}"


@pytest.fixture(scope="session")
def pg_server_url() -> Iterator[str]:
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        yield url.replace("postgresql+asyncpg://", "postgresql://")
        return
    from testcontainers.community.postgres import PostgresContainer

    with PostgresContainer("postgres:16-alpine", driver=None) as pg:
        yield pg.get_connection_url()


def create_roles(conn: psycopg.Connection) -> None:
    """Mirror of deploy/postgres/initdb/10-roles.sh (roles are cluster-wide)."""
    for role, pw in (("finance_owner", OWNER_PW), ("finance_api", API_PW)):
        exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
        if not exists:
            conn.execute(
                psycopg.sql.SQL(
                    "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS "
                    "PASSWORD {}"
                ).format(psycopg.sql.Identifier(role), psycopg.sql.Literal(pw))
            )


def migrate(owner_url: str) -> None:
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.attributes["url"] = owner_url
    command.upgrade(cfg, "head")


@pytest.fixture(scope="session")
def test_db(pg_server_url: str) -> Iterator[TestDatabase]:
    dbname = f"finapp_test_{secrets.token_hex(4)}"
    with psycopg.connect(pg_server_url, autocommit=True) as conn:
        create_roles(conn)
        conn.execute(
            psycopg.sql.SQL("CREATE DATABASE {} OWNER finance_owner").format(
                psycopg.sql.Identifier(dbname)
            )
        )
    admin_url = _with_db(pg_server_url, dbname)
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute("ALTER SCHEMA public OWNER TO finance_owner")
        conn.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
        conn.execute("GRANT USAGE ON SCHEMA public TO finance_api")
    db = TestDatabase(
        admin_url=admin_url,
        owner_url=_with_db(pg_server_url, dbname, "finance_owner", OWNER_PW),
        api_url=_with_db(pg_server_url, dbname, "finance_api", API_PW),
    )
    migrate(db.owner_url)
    yield db
    with psycopg.connect(pg_server_url, autocommit=True) as conn:
        conn.execute(
            psycopg.sql.SQL("DROP DATABASE {} WITH (FORCE)").format(psycopg.sql.Identifier(dbname))
        )


@pytest.fixture
def owner_conn(test_db: TestDatabase) -> Iterator[psycopg.Connection]:
    """A finance_owner connection inside a transaction that is rolled back afterwards."""
    with psycopg.connect(test_db.owner_url) as conn:
        yield conn
        conn.rollback()
