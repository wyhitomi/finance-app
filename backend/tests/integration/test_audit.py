"""Every write is audited (who, when, before/after) and the audit log is append-only."""

import uuid

import psycopg
import pytest

from tests.conftest import TestDatabase
from tests.world import World, as_actor


def _last_audit(test_db: TestDatabase, table: str, row_id: uuid.UUID) -> tuple[object, ...]:
    with psycopg.connect(test_db.owner_url) as c:
        row = c.execute(
            """SELECT action, actor_user_id, actor_service_account_id, before, after, entity_id,
                      occurred_at IS NOT NULL
               FROM audit_log WHERE table_name = %s AND row_id = %s ORDER BY id DESC LIMIT 1""",
            (table, str(row_id)),
        ).fetchone()
    assert row
    return tuple(row)


def test_update_records_actor_and_before_after(test_db: TestDatabase, world: World) -> None:
    alice = world.users["alice"]
    account = world.accounts["A1"]
    with as_actor(test_db, alice) as c:
        c.execute("UPDATE accounts SET name = 'Conta renomeada' WHERE id = %s", (account,))
        c.commit()
    action, actor, sa, before, after, entity, has_time = _last_audit(test_db, "accounts", account)
    assert (action, actor, sa, entity, has_time) == (
        "UPDATE",
        alice,
        None,
        world.entities["A"],
        True,
    )
    assert isinstance(before, dict) and isinstance(after, dict)
    assert before["name"] == "Conta A1"
    assert after["name"] == "Conta renomeada"
    with as_actor(test_db, alice) as c:
        c.execute("UPDATE accounts SET name = 'Conta A1' WHERE id = %s", (account,))
        c.commit()


def test_service_account_writes_are_attributed(test_db: TestDatabase, world: World) -> None:
    sa = world.service_accounts["sa_b"]
    with as_actor(test_db, service_account=sa) as c:
        row = c.execute(
            "INSERT INTO transactions (entity_id, account_id, cash_date, accrual_date, "
            "amount_cents, status) VALUES (%s, %s, '2026-03-01', '2026-03-01', -10, 'proposed') "
            "RETURNING id",
            (world.entities["B"], world.accounts["B1"]),
        ).fetchone()
        assert row
        c.commit()
    action, actor, actor_sa, before, after, _, _ = _last_audit(test_db, "transactions", row[0])
    assert (action, actor, actor_sa, before) == ("INSERT", None, sa, None)
    assert isinstance(after, dict) and after["status"] == "proposed"


def test_delete_keeps_before_image(test_db: TestDatabase, world: World) -> None:
    with as_actor(test_db, world.users["alice"]) as c:
        row = c.execute(
            "INSERT INTO categories (entity_id, name, kind) VALUES (%s, 'Temporária', 'income') "
            "RETURNING id",
            (world.entities["A"],),
        ).fetchone()
        assert row
        c.execute("DELETE FROM categories WHERE id = %s", (row[0],))
        c.commit()
    action, _, _, before, after, _, _ = _last_audit(test_db, "categories", row[0])
    assert action == "DELETE" and after is None
    assert isinstance(before, dict) and before["name"] == "Temporária"


def test_secrets_are_redacted(test_db: TestDatabase, world: World) -> None:
    _, _, _, _, after, _, _ = _last_audit(
        test_db, "service_accounts", world.service_accounts["sa_b"]
    )
    assert isinstance(after, dict) and after["token_hash"] == "[redacted]"


@pytest.mark.parametrize(
    "statement",
    ["UPDATE audit_log SET action = 'INSERT'", "DELETE FROM audit_log", "TRUNCATE audit_log"],
)
def test_audit_log_is_append_only_even_for_owner(test_db: TestDatabase, statement: str) -> None:
    with (
        psycopg.connect(test_db.owner_url) as c,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        c.execute(statement)


def test_api_role_cannot_forge_audit_rows(test_db: TestDatabase, world: World) -> None:
    with (
        as_actor(test_db, world.users["alice"]) as c,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        c.execute("INSERT INTO audit_log (action, table_name) VALUES ('INSERT', 'accounts')")


def test_audit_visible_to_owner_not_to_editor(test_db: TestDatabase, world: World) -> None:
    with as_actor(test_db, world.users["carol"]) as c:  # editor in S
        assert c.execute(
            "SELECT count(*) FROM audit_log WHERE entity_id = %s", (world.entities["S"],)
        ).fetchone() == (0,)
    with as_actor(test_db, world.users["bob"]) as c:  # owner in S
        row = c.execute(
            "SELECT count(*) FROM audit_log WHERE entity_id = %s", (world.entities["S"],)
        ).fetchone()
        assert row and row[0] > 0
