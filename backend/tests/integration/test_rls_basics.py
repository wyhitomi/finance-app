"""Baseline RLS guarantees (the full isolation suite lives in tests/isolation)."""

import psycopg

from tests.conftest import TestDatabase

RLS_TABLES = {
    "tenants",
    "users",
    "entities",
    "memberships",
    "accounts",
    "account_grants",
    "categories",
    "service_accounts",
    "transactions",
    "splits",
    "audit_log",
    "webauthn_credentials",
    "user_totp",
    "sessions",
    "invitations",
    "auth_challenges",
    "auth_attempts",
}


def test_api_role_cannot_bypass_rls(test_db: TestDatabase) -> None:
    with psycopg.connect(test_db.api_url) as conn:
        row = conn.execute(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
        ).fetchone()
    assert row == (False, False)


def test_rls_enabled_on_every_business_table(test_db: TestDatabase) -> None:
    with psycopg.connect(test_db.owner_url) as conn:
        rows = conn.execute(
            """SELECT relname FROM pg_class
               WHERE relnamespace = 'public'::regnamespace AND relkind = 'r'
                 AND relrowsecurity AND relname = ANY(%s)""",
            (list(RLS_TABLES),),
        ).fetchall()
    assert {r[0] for r in rows} == RLS_TABLES


def test_every_public_table_is_covered(test_db: TestDatabase) -> None:
    """New tables must be added to RLS (job-queue tables are the only exception)."""
    with psycopg.connect(test_db.owner_url) as conn:
        rows = conn.execute(
            """SELECT relname FROM pg_class
               WHERE relnamespace = 'public'::regnamespace AND relkind = 'r'
                 AND relname NOT LIKE 'procrastinate%%' AND relname <> 'alembic_version'"""
        ).fetchall()
    assert {r[0] for r in rows} <= RLS_TABLES


def test_anonymous_sees_nothing(test_db: TestDatabase) -> None:
    with psycopg.connect(test_db.owner_url) as owner:
        owner.execute("INSERT INTO tenants (name) VALUES ('Visible only to members')")
        owner.commit()
    with psycopg.connect(test_db.api_url) as conn:
        for table in sorted(RLS_TABLES):
            # Some auth tables are not granted at all (definer functions only): also fine.
            granted = conn.execute(
                "SELECT has_table_privilege(%s, 'SELECT') "
                "OR has_any_column_privilege(%s, 'SELECT')",
                (table, table),
            ).fetchone()
            if granted == (True,):
                row = conn.execute(f"SELECT count(*) FROM (SELECT 1 FROM {table}) t").fetchone()
                assert row == (0,), table


def test_secret_columns_are_not_readable_by_api(test_db: TestDatabase) -> None:
    with psycopg.connect(test_db.api_url) as conn:
        for table, column in (
            ("webauthn_credentials", "public_key"),
            ("sessions", "token_hash"),
            ("invitations", "token_hash"),
            ("user_totp", "secret_enc"),
            ("auth_challenges", "challenge"),
            ("service_accounts", "token_hash"),
        ):
            row = conn.execute(
                "SELECT has_column_privilege(%s, %s, 'SELECT')", (table, column)
            ).fetchone()
            assert row == (False,), f"{table}.{column}"


def test_api_role_has_no_access_to_internal_auth_tables(test_db: TestDatabase) -> None:
    with psycopg.connect(test_db.api_url) as conn:
        for table in ("user_totp", "auth_challenges", "auth_attempts"):
            row = conn.execute(
                "SELECT has_any_column_privilege(%s, 'SELECT, INSERT, UPDATE')", (table,)
            ).fetchone()
            assert row == (False,), table


def test_test_database_uses_production_default_privileges(test_db: TestDatabase) -> None:
    """Guards the fixture itself: it must run deploy/postgres/initdb/roles.sql."""
    with psycopg.connect(test_db.owner_url) as conn:
        row = conn.execute(
            "SELECT count(*) FROM pg_default_acl d JOIN pg_roles r ON r.oid = d.defaclrole "
            "WHERE r.rolname = 'finance_owner'"
        ).fetchone()
    assert row is not None and row[0] >= 1
