"""A fictitious world for isolation tests, written as finance_owner (bypasses RLS).

Tenant "Grupo Teste"                      Tenant "Outro Grupo"
  entity A  alice owner                      entity X  xavier owner
  entity B  bob owner
  entity S  alice viewer, bob owner, carol editor (shared)
  entity R  alice approver, restricted by grant to account R1 only; bob owner
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

import psycopg
import pytest

from tests.conftest import TestDatabase


@dataclass
class World:
    users: dict[str, uuid.UUID] = field(default_factory=dict)
    entities: dict[str, uuid.UUID] = field(default_factory=dict)
    accounts: dict[str, uuid.UUID] = field(default_factory=dict)
    categories: dict[str, uuid.UUID] = field(default_factory=dict)
    transactions: dict[str, uuid.UUID] = field(default_factory=dict)
    splits: dict[str, uuid.UUID] = field(default_factory=dict)
    service_accounts: dict[str, uuid.UUID] = field(default_factory=dict)


def _id(conn: psycopg.Connection, sql: str, params: tuple[object, ...]) -> uuid.UUID:
    row = conn.execute(sql + " RETURNING id", params).fetchone()
    assert row
    return uuid.UUID(str(row[0]))


@pytest.fixture(scope="session")
def world(test_db: TestDatabase) -> World:
    w = World()
    tag = uuid.uuid4().hex[:6]
    with psycopg.connect(test_db.owner_url) as c:
        t1 = _id(c, "INSERT INTO tenants (name) VALUES (%s)", ("Grupo Teste",))
        t2 = _id(c, "INSERT INTO tenants (name) VALUES (%s)", ("Outro Grupo",))
        for name in ("alice", "bob", "carol", "xavier", "loner"):
            w.users[name] = _id(
                c,
                "INSERT INTO users (email, display_name) VALUES (%s, %s)",
                (f"{name}-{tag}@example.test", name.title()),
            )
        for key, tenant, kind in (
            ("A", t1, "personal"),
            ("B", t1, "personal"),
            ("S", t1, "family"),
            ("R", t1, "company"),
            ("X", t2, "company"),
        ):
            w.entities[key] = _id(
                c,
                "INSERT INTO entities (tenant_id, name, kind) VALUES (%s, %s, %s)",
                (tenant, f"Entity {key}", kind),
            )
        for entity, user, role in (
            ("A", "alice", "owner"),
            ("B", "bob", "owner"),
            ("S", "alice", "viewer"),
            ("S", "bob", "owner"),
            ("S", "carol", "editor"),
            ("R", "alice", "approver"),
            ("R", "bob", "owner"),
            ("X", "xavier", "owner"),
        ):
            c.execute(
                "INSERT INTO memberships (entity_id, user_id, role) VALUES (%s, %s, %s)",
                (w.entities[entity], w.users[user], role),
            )
        for acc in ("A1", "B1", "S1", "R1", "R2", "X1"):
            ent = w.entities[acc[0]]
            w.accounts[acc] = _id(
                c,
                "INSERT INTO accounts (entity_id, name, type, opening_balance_cents) "
                "VALUES (%s, %s, 'checking', 100000)",
                (ent, f"Conta {acc}"),
            )
            w.categories[acc] = _id(
                c,
                "INSERT INTO categories (entity_id, name, kind) VALUES (%s, %s, 'expense')",
                (ent, f"Categoria {acc}"),
            )
            w.transactions[acc] = _id(
                c,
                "INSERT INTO transactions (entity_id, account_id, cash_date, accrual_date, "
                "amount_cents, description) VALUES (%s, %s, '2026-01-10', '2026-01-01', -5000, %s)",
                (ent, w.accounts[acc], f"Despesa {acc}"),
            )
            w.splits[acc] = _id(
                c,
                "INSERT INTO splits (entity_id, transaction_id, category_id, amount_cents) "
                "VALUES (%s, %s, %s, -5000)",
                (ent, w.transactions[acc], w.categories[acc]),
            )
        # alice is restricted to R1 inside entity R.
        c.execute(
            "INSERT INTO account_grants (entity_id, user_id, account_id) VALUES (%s, %s, %s)",
            (w.entities["R"], w.users["alice"], w.accounts["R1"]),
        )
        for name, entity, expires in (
            ("sa_b", "B", "now() + interval '30 days'"),
            ("sa_b_expired", "B", "now() - interval '1 day'"),
        ):
            w.service_accounts[name] = _id(
                c,
                "INSERT INTO service_accounts (entity_id, name, token_prefix, token_hash, "
                f"expires_at) VALUES (%s, %s, 'fa_test', %s, {expires})",
                (w.entities[entity], name, uuid.uuid4().bytes),
            )
        c.commit()
    return w


@contextmanager
def as_actor(
    test_db: TestDatabase,
    user: uuid.UUID | None = None,
    service_account: uuid.UUID | None = None,
) -> Iterator[psycopg.Connection]:
    """finance_api connection with the actor set for one transaction (rolled back)."""
    with psycopg.connect(test_db.api_url) as conn:
        conn.execute(
            "SELECT set_config('app.user_id', %s, true), "
            "set_config('app.service_account_id', %s, true)",
            (str(user) if user else "", str(service_account) if service_account else ""),
        )
        yield conn
        conn.rollback()
