"""Acceptance criterion of Phase 0: a user cannot read, change or count rows of an entity
they are not a member of, nor of an account they are restricted from."""

import uuid

import psycopg
import pytest
from psycopg.errors import InsufficientPrivilege

from tests.conftest import TestDatabase
from tests.isolation.conftest import World, as_actor

# Table -> attribute of World holding its ids, keyed by account key ("A1", "R2", ...).
ACCOUNT_SCOPED = {
    "accounts": "accounts",
    "transactions": "transactions",
    "splits": "splits",
}
ENTITY_SCOPED = {"categories": "categories"}

# For alice: what she must NOT see.
ALICE_HIDDEN_ACCOUNT_KEYS = ["B1", "X1", "R2"]  # R2: restricted by account grant
ALICE_HIDDEN_ENTITY_KEYS = ["B1", "X1"]  # categories of entities she is not in
ALICE_VISIBLE_ACCOUNT_KEYS = ["A1", "S1", "R1"]


def _ids(world: World, attr: str, keys: list[str]) -> list[uuid.UUID]:
    mapping: dict[str, uuid.UUID] = getattr(world, attr)
    return [mapping[k] for k in keys]


def _all_ids(world: World, attr: str) -> list[uuid.UUID]:
    mapping: dict[str, uuid.UUID] = getattr(world, attr)
    return list(mapping.values())


def _hidden_cases() -> list[tuple[str, str, str]]:
    cases = [(t, a, k) for t, a in ACCOUNT_SCOPED.items() for k in ALICE_HIDDEN_ACCOUNT_KEYS]
    cases += [(t, a, k) for t, a in ENTITY_SCOPED.items() for k in ALICE_HIDDEN_ENTITY_KEYS]
    return cases


HIDDEN = _hidden_cases()
HIDDEN_IDS = [f"{t}-{k}" for t, _, k in HIDDEN]


# ------------------------------------------------------------------ cannot read
@pytest.mark.parametrize(("table", "attr", "key"), HIDDEN, ids=HIDDEN_IDS)
def test_cannot_read_hidden_row(
    test_db: TestDatabase, world: World, table: str, attr: str, key: str
) -> None:
    row_id = getattr(world, attr)[key]
    with as_actor(test_db, world.users["alice"]) as c:
        assert c.execute(f"SELECT * FROM {table} WHERE id = %s", (row_id,)).fetchall() == []


@pytest.mark.parametrize("entity", ["B", "X"])
def test_cannot_read_foreign_entity(test_db: TestDatabase, world: World, entity: str) -> None:
    with as_actor(test_db, world.users["alice"]) as c:
        rows = c.execute("SELECT id FROM entities WHERE id = %s", (world.entities[entity],))
        assert rows.fetchall() == []
        memberships = c.execute(
            "SELECT count(*) FROM memberships WHERE entity_id = %s", (world.entities[entity],)
        ).fetchone()
        assert memberships == (0,)


# ------------------------------------------------------------------ cannot count / aggregate
@pytest.mark.parametrize(
    ("table", "attr", "expected"),
    [
        ("accounts", "accounts", 3),
        ("transactions", "transactions", 3),
        ("splits", "splits", 3),
        ("categories", "categories", 4),
    ],  # categories: A1, S1, R1, R2 (entity R is visible)
)
def test_counts_only_visible_rows(
    test_db: TestDatabase, world: World, table: str, attr: str, expected: int
) -> None:
    with as_actor(test_db, world.users["alice"]) as c:
        row = c.execute(
            f"SELECT count(*) FROM {table} WHERE id = ANY(%s)", (_all_ids(world, attr),)
        ).fetchone()
    assert row == (expected,)


def test_aggregates_ignore_hidden_rows(test_db: TestDatabase, world: World) -> None:
    with as_actor(test_db, world.users["alice"]) as c:
        row = c.execute(
            "SELECT coalesce(sum(amount_cents), 0) FROM transactions WHERE id = ANY(%s)",
            (_all_ids(world, "transactions"),),
        ).fetchone()
        entities = c.execute(
            "SELECT count(*) FROM entities WHERE id = ANY(%s)", (list(world.entities.values()),)
        ).fetchone()
    assert row == (-5000 * len(ALICE_VISIBLE_ACCOUNT_KEYS),)
    assert entities == (3,)  # A, S, R


def test_cannot_detect_hidden_rows_via_existence_checks(
    test_db: TestDatabase, world: World
) -> None:
    with as_actor(test_db, world.users["alice"]) as c:
        row = c.execute(
            "SELECT EXISTS (SELECT 1 FROM transactions WHERE account_id = %s)",
            (world.accounts["B1"],),
        ).fetchone()
    assert row == (False,)


# ------------------------------------------------------------------ cannot change
@pytest.mark.parametrize(("table", "attr", "key"), HIDDEN, ids=HIDDEN_IDS)
def test_cannot_update_hidden_row(
    test_db: TestDatabase, world: World, table: str, attr: str, key: str
) -> None:
    row_id = getattr(world, attr)[key]
    column = {
        "accounts": "name",
        "categories": "name",
        "transactions": "description",
        "splits": "memo",
    }[table]
    with as_actor(test_db, world.users["alice"]) as c:
        cur = c.execute(f"UPDATE {table} SET {column} = 'hacked' WHERE id = %s", (row_id,))
        assert cur.rowcount == 0


@pytest.mark.parametrize(("table", "attr", "key"), HIDDEN, ids=HIDDEN_IDS)
def test_cannot_delete_hidden_row(
    test_db: TestDatabase, world: World, table: str, attr: str, key: str
) -> None:
    row_id = getattr(world, attr)[key]
    with as_actor(test_db, world.users["alice"]) as c:
        cur = c.execute(f"DELETE FROM {table} WHERE id = %s", (row_id,))
        assert cur.rowcount == 0


def test_hidden_rows_survive_attempts(test_db: TestDatabase, world: World) -> None:
    with as_actor(test_db, world.users["alice"]) as c:
        # Blanket statements: RLS must silently limit them to alice's writable rows.
        c.execute("UPDATE transactions SET description = 'hacked'")
        c.execute("UPDATE splits SET memo = 'hacked'")
        c.commit()
    with psycopg.connect(test_db.owner_url) as owner:
        row = owner.execute(
            "SELECT count(*) FROM transactions WHERE description = 'hacked' AND id = ANY(%s)",
            (_ids(world, "transactions", ALICE_HIDDEN_ACCOUNT_KEYS),),
        ).fetchone()
        splits = owner.execute(
            "SELECT count(*) FROM splits WHERE memo = 'hacked' AND id = ANY(%s)",
            (_ids(world, "splits", ALICE_HIDDEN_ACCOUNT_KEYS),),
        ).fetchone()
        # Undo what alice was allowed to change on her own rows, for test independence.
        owner.execute(
            "UPDATE transactions SET description = 'Despesa' WHERE description = 'hacked'"
        )
        owner.execute("UPDATE splits SET memo = NULL WHERE memo = 'hacked'")
        owner.commit()
    assert row == (0,)
    assert splits == (0,)


@pytest.mark.parametrize("entity", ["B", "X"])
def test_cannot_insert_into_foreign_entity(
    test_db: TestDatabase, world: World, entity: str
) -> None:
    with as_actor(test_db, world.users["alice"]) as c, pytest.raises(InsufficientPrivilege):
        c.execute(
            "INSERT INTO accounts (entity_id, name, type) VALUES (%s, 'Intrusa', 'cash')",
            (world.entities[entity],),
        )


def test_cannot_insert_transaction_into_restricted_account(
    test_db: TestDatabase, world: World
) -> None:
    with as_actor(test_db, world.users["alice"]) as c, pytest.raises(InsufficientPrivilege):
        c.execute(
            "INSERT INTO transactions (entity_id, account_id, cash_date, accrual_date, amount_cents) "
            "VALUES (%s, %s, '2026-02-01', '2026-02-01', -100)",
            (world.entities["R"], world.accounts["R2"]),
        )


def test_cannot_move_own_row_into_foreign_entity(test_db: TestDatabase, world: World) -> None:
    with as_actor(test_db, world.users["alice"]) as c, pytest.raises(InsufficientPrivilege):
        c.execute(
            "UPDATE categories SET entity_id = %s WHERE id = %s",
            (world.entities["B"], world.categories["A1"]),
        )


def test_cannot_grant_self_membership(test_db: TestDatabase, world: World) -> None:
    with as_actor(test_db, world.users["alice"]) as c, pytest.raises(InsufficientPrivilege):
        c.execute(
            "INSERT INTO memberships (entity_id, user_id, role) VALUES (%s, %s, 'owner')",
            (world.entities["B"], world.users["alice"]),
        )


def test_cannot_remove_own_account_restriction(test_db: TestDatabase, world: World) -> None:
    # alice is approver (not owner) in R: she must not be able to drop her own grant.
    with as_actor(test_db, world.users["alice"]) as c:
        cur = c.execute("DELETE FROM account_grants WHERE user_id = %s", (world.users["alice"],))
        assert cur.rowcount == 0


# ------------------------------------------------------------------ account restriction
def test_restricted_member_sees_only_granted_account(test_db: TestDatabase, world: World) -> None:
    with as_actor(test_db, world.users["alice"]) as c:
        rows = c.execute(
            "SELECT id FROM accounts WHERE entity_id = %s", (world.entities["R"],)
        ).fetchall()
    assert [r[0] for r in rows] == [world.accounts["R1"]]


def test_unrestricted_member_sees_all_accounts(test_db: TestDatabase, world: World) -> None:
    with as_actor(test_db, world.users["bob"]) as c:
        rows = c.execute(
            "SELECT id FROM accounts WHERE entity_id = %s", (world.entities["R"],)
        ).fetchall()
    assert {r[0] for r in rows} == {world.accounts["R1"], world.accounts["R2"]}


# ------------------------------------------------------------------ people and tenants
def test_users_visible_only_when_sharing_an_entity(test_db: TestDatabase, world: World) -> None:
    with as_actor(test_db, world.users["alice"]) as c:
        rows = c.execute(
            "SELECT id FROM users WHERE id = ANY(%s)", (list(world.users.values()),)
        ).fetchall()
    assert {r[0] for r in rows} == {world.users[n] for n in ("alice", "bob", "carol")}


def test_other_tenant_is_invisible(test_db: TestDatabase, world: World) -> None:
    with as_actor(test_db, world.users["alice"]) as c:
        rows = c.execute("SELECT name FROM tenants").fetchall()
    assert [r[0] for r in rows] == ["Grupo Teste"]


def test_user_without_memberships_sees_nothing(test_db: TestDatabase, world: World) -> None:
    with as_actor(test_db, world.users["loner"]) as c:
        for table in ("tenants", "entities", "accounts", "transactions", "splits", "categories"):
            assert c.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,), table


# ------------------------------------------------------------------ roles (second layer)
def test_viewer_cannot_write(test_db: TestDatabase, world: World) -> None:
    with as_actor(test_db, world.users["alice"]) as c:  # viewer in S
        cur = c.execute(
            "UPDATE transactions SET description = 'x' WHERE id = %s", (world.transactions["S1"],)
        )
        assert cur.rowcount == 0
        with pytest.raises(InsufficientPrivilege):
            c.execute(
                "INSERT INTO transactions (entity_id, account_id, cash_date, accrual_date, "
                "amount_cents) VALUES (%s, %s, '2026-02-01', '2026-02-01', -100)",
                (world.entities["S"], world.accounts["S1"]),
            )


def test_editor_can_propose_but_not_approve(test_db: TestDatabase, world: World) -> None:
    insert = (
        "INSERT INTO transactions (entity_id, account_id, cash_date, accrual_date, amount_cents, "
        "status, approved_at) VALUES (%s, %s, '2026-02-01', '2026-02-01', -100, %s, %s)"
    )
    with as_actor(test_db, world.users["carol"]) as c:  # editor in S
        c.execute(insert, (world.entities["S"], world.accounts["S1"], "proposed", None))
        with pytest.raises(InsufficientPrivilege):
            c.execute("SAVEPOINT s")
            c.execute(
                "UPDATE transactions SET status = 'approved', approved_at = now() WHERE id = %s",
                (world.transactions["S1"],),
            )
        c.execute("ROLLBACK TO SAVEPOINT s")
        with pytest.raises(InsufficientPrivilege):
            c.execute(
                "INSERT INTO accounts (entity_id, name, type) VALUES (%s, 'Nova', 'cash')",
                (world.entities["S"],),
            )


def test_approver_can_approve(test_db: TestDatabase, world: World) -> None:
    with as_actor(test_db, world.users["alice"]) as c:  # approver in R (R1 granted)
        cur = c.execute(
            "UPDATE transactions SET status = 'approved', approved_at = now() WHERE id = %s",
            (world.transactions["R1"],),
        )
        assert cur.rowcount == 1


# ------------------------------------------------------------------ service accounts
def test_service_account_sees_only_its_entity(test_db: TestDatabase, world: World) -> None:
    with as_actor(test_db, service_account=world.service_accounts["sa_b"]) as c:
        rows = c.execute("SELECT entity_id FROM accounts").fetchall()
    assert {r[0] for r in rows} == {world.entities["B"]}


def test_service_account_can_propose_never_approve(test_db: TestDatabase, world: World) -> None:
    with as_actor(test_db, service_account=world.service_accounts["sa_b"]) as c:
        c.execute(
            "INSERT INTO transactions (entity_id, account_id, cash_date, accrual_date, "
            "amount_cents, status, created_by_service_account_id) "
            "VALUES (%s, %s, '2026-02-01', '2026-02-01', -100, 'proposed', %s)",
            (world.entities["B"], world.accounts["B1"], world.service_accounts["sa_b"]),
        )
        with pytest.raises(InsufficientPrivilege):
            c.execute(
                "UPDATE transactions SET status = 'approved', approved_at = now() WHERE id = %s",
                (world.transactions["B1"],),
            )


def test_expired_service_account_sees_nothing(test_db: TestDatabase, world: World) -> None:
    with as_actor(test_db, service_account=world.service_accounts["sa_b_expired"]) as c:
        assert c.execute("SELECT count(*) FROM accounts").fetchone() == (0,)
        assert c.execute("SELECT count(*) FROM entities").fetchone() == (0,)


def test_service_account_cannot_read_other_tokens(test_db: TestDatabase, world: World) -> None:
    with as_actor(test_db, service_account=world.service_accounts["sa_b"]) as c:
        rows = c.execute("SELECT id FROM service_accounts").fetchall()
    assert [r[0] for r in rows] == [world.service_accounts["sa_b"]]
