"""Schema-level invariants enforced by the database itself."""

import psycopg
import pytest


def _entity(conn: psycopg.Connection, name: str) -> str:
    tenant = conn.execute("INSERT INTO tenants (name) VALUES ('T') RETURNING id").fetchone()
    assert tenant
    row = conn.execute(
        "INSERT INTO entities (tenant_id, name, kind) VALUES (%s, %s, 'company') RETURNING id",
        (tenant[0], name),
    ).fetchone()
    assert row
    return str(row[0])


def _account(conn: psycopg.Connection, entity_id: str) -> str:
    row = conn.execute(
        "INSERT INTO accounts (entity_id, name, type) VALUES (%s, 'Conta', 'checking') RETURNING id",
        (entity_id,),
    ).fetchone()
    assert row
    return str(row[0])


def test_money_is_bigint_cents_and_dates_have_no_time(owner_conn: psycopg.Connection) -> None:
    rows = owner_conn.execute(
        """SELECT column_name, data_type FROM information_schema.columns
           WHERE table_name = 'transactions'
             AND column_name IN ('amount_cents', 'cash_date', 'accrual_date')"""
    ).fetchall()
    assert dict(rows) == {"amount_cents": "bigint", "cash_date": "date", "accrual_date": "date"}


def test_child_cannot_point_to_another_entitys_account(owner_conn: psycopg.Connection) -> None:
    e1, e2 = _entity(owner_conn, "A"), _entity(owner_conn, "B")
    acc_e2 = _account(owner_conn, e2)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        owner_conn.execute(
            """INSERT INTO transactions (entity_id, account_id, cash_date, accrual_date, amount_cents)
               VALUES (%s, %s, '2026-01-05', '2026-01-01', -1000)""",
            (e1, acc_e2),
        )


def test_currency_must_be_iso_code(owner_conn: psycopg.Connection) -> None:
    e1 = _entity(owner_conn, "A")
    with pytest.raises(psycopg.errors.CheckViolation):
        owner_conn.execute(
            "INSERT INTO accounts (entity_id, name, type, currency) VALUES (%s, 'X', 'cash', 'brl')",
            (e1,),
        )


def test_splits_must_sum_to_transaction_amount_at_commit(owner_conn: psycopg.Connection) -> None:
    e1 = _entity(owner_conn, "A")
    acc = _account(owner_conn, e1)
    cat = owner_conn.execute(
        "INSERT INTO categories (entity_id, name, kind) VALUES (%s, 'Mercado', 'expense') RETURNING id",
        (e1,),
    ).fetchone()
    assert cat
    tx = owner_conn.execute(
        """INSERT INTO transactions (entity_id, account_id, cash_date, accrual_date, amount_cents)
           VALUES (%s, %s, '2026-01-05', '2026-01-01', -1000) RETURNING id""",
        (e1, acc),
    ).fetchone()
    assert tx
    owner_conn.execute(
        "INSERT INTO splits (entity_id, transaction_id, category_id, amount_cents) VALUES (%s, %s, %s, -600)",
        (e1, tx[0], cat[0]),
    )
    # Deferred constraint: only fails when checked (at commit or SET CONSTRAINTS IMMEDIATE).
    with pytest.raises(psycopg.errors.CheckViolation):
        owner_conn.execute("SET CONSTRAINTS ALL IMMEDIATE")


def test_balanced_splits_are_accepted(owner_conn: psycopg.Connection) -> None:
    e1 = _entity(owner_conn, "A")
    acc = _account(owner_conn, e1)
    tx = owner_conn.execute(
        """INSERT INTO transactions (entity_id, account_id, cash_date, accrual_date, amount_cents)
           VALUES (%s, %s, '2026-01-05', '2026-01-01', -1000) RETURNING id""",
        (e1, acc),
    ).fetchone()
    assert tx
    for amount in (-600, -400):
        owner_conn.execute(
            "INSERT INTO splits (entity_id, transaction_id, amount_cents) VALUES (%s, %s, %s)",
            (e1, tx[0], amount),
        )
    owner_conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
