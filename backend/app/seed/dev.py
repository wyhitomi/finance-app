"""Development seed: the "Grupo Hitomi" tenant with FICTITIOUS users and accounts.

Never put real financial data here. E-mails use the reserved .test TLD and every balance
is invented. Running it twice is safe (idempotent).
"""

import datetime as dt
from dataclasses import dataclass

import psycopg

TENANT = "Grupo Hitomi"


@dataclass(frozen=True)
class SeedUser:
    key: str
    email: str
    display_name: str


USERS = [
    SeedUser("wagner", "wagner@example.test", "Wagner (exemplo)"),
    SeedUser("renata", "renata@example.test", "Renata (exemplo)"),
]

# name, kind, {user: role}
ENTITIES: list[tuple[str, str, dict[str, str]]] = [
    ("PF Wagner", "personal", {"wagner": "owner"}),
    ("PF Renata", "personal", {"renata": "owner"}),
    ("Família", "family", {"wagner": "owner", "renata": "owner"}),
    ("Hitomi Growth", "company", {"wagner": "owner", "renata": "owner"}),
    ("Hitomi Beauty", "company", {"wagner": "owner", "renata": "owner"}),
]

# entity, name, type, opening balance (cents), institution — all fictitious
ACCOUNTS: list[tuple[str, str, str, int, str | None]] = [
    ("PF Wagner", "Conta corrente (exemplo)", "checking", 250_000, "Banco Exemplo"),
    ("PF Wagner", "Carteira", "cash", 15_000, None),
    ("PF Renata", "Conta corrente (exemplo)", "checking", 180_000, "Banco Exemplo"),
    ("PF Renata", "Cartão de crédito (exemplo)", "credit_card", 0, "Banco Exemplo"),
    ("Família", "Caixinha compartilhada", "savings_box", 500_000, "Nubank"),
    ("Hitomi Growth", "Conta PJ (exemplo)", "checking", 1_200_000, "Banco Exemplo"),
    ("Hitomi Growth", "Reserva PJ (exemplo)", "investment", 3_000_000, "Corretora Exemplo"),
    ("Hitomi Beauty", "Conta PJ (exemplo)", "checking", 800_000, "Banco Exemplo"),
    ("Hitomi Beauty", "Caixa da loja", "cash", 30_000, None),
]

# parent -> children; kind; DRE line codes are placeholders for the reports phase
CATEGORIES: dict[str, tuple[str, str | None, list[tuple[str, str | None]]]] = {
    "Receitas": (
        "income",
        "receita_bruta",
        [("Serviços", "receita_bruta"), ("Outras receitas", "outras_receitas")],
    ),
    "Despesas": (
        "expense",
        "despesas_operacionais",
        [
            ("Moradia", None),
            ("Alimentação", None),
            ("Impostos", "deducoes"),
            ("Ferramentas e software", "despesas_operacionais"),
        ],
    ),
}

OPENING_DATE = dt.date(2026, 1, 1)


def _one(conn: psycopg.Connection, sql: str, params: tuple[object, ...]) -> object:
    row = conn.execute(sql, params).fetchone()
    assert row is not None
    return row[0]


def seed(conn: psycopg.Connection) -> dict[str, object]:
    """Insert (or keep) the dev data. Returns ids keyed by user e-mail and entity name."""
    tenant = conn.execute("SELECT id FROM tenants WHERE name = %s", (TENANT,)).fetchone()
    tenant_id = (
        tenant[0]
        if tenant
        else _one(conn, "INSERT INTO tenants (name) VALUES (%s) RETURNING id", (TENANT,))
    )
    ids: dict[str, object] = {}
    for user in USERS:
        ids[user.key] = _one(
            conn,
            "INSERT INTO users (email, display_name) VALUES (%s, %s) "
            "ON CONFLICT (email) DO UPDATE SET display_name = EXCLUDED.display_name RETURNING id",
            (user.email, user.display_name),
        )
    for name, kind, members in ENTITIES:
        entity_id = _one(
            conn,
            "INSERT INTO entities (tenant_id, name, kind) VALUES (%s, %s, %s) "
            "ON CONFLICT (tenant_id, name) DO UPDATE SET kind = EXCLUDED.kind RETURNING id",
            (tenant_id, name, kind),
        )
        ids[name] = entity_id
        for user_key, role in members.items():
            conn.execute(
                "INSERT INTO memberships (entity_id, user_id, role) VALUES (%s, %s, %s) "
                "ON CONFLICT (entity_id, user_id) DO NOTHING",
                (entity_id, ids[user_key], role),
            )
        for parent, (cat_kind, parent_dre, children) in CATEGORIES.items():
            parent_id = conn.execute(
                "SELECT id FROM categories "
                "WHERE entity_id = %s AND parent_id IS NULL AND name = %s",
                (entity_id, parent),
            ).fetchone()
            pid = (
                parent_id[0]
                if parent_id
                else _one(
                    conn,
                    "INSERT INTO categories (entity_id, name, kind, dre_line) "
                    "VALUES (%s, %s, %s, %s) RETURNING id",
                    (entity_id, parent, cat_kind, parent_dre),
                )
            )
            for child, dre in children:
                conn.execute(
                    "INSERT INTO categories (entity_id, parent_id, name, kind, dre_line) "
                    "SELECT %s, %s, %s, %s, %s WHERE NOT EXISTS (SELECT 1 FROM categories "
                    "WHERE entity_id = %s AND parent_id = %s AND name = %s)",
                    (entity_id, pid, child, cat_kind, dre, entity_id, pid, child),
                )
    for entity, name, acc_type, cents, institution in ACCOUNTS:
        conn.execute(
            "INSERT INTO accounts (entity_id, name, type, opening_balance_cents, "
            "opening_balance_date, institution) VALUES (%s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (entity_id, name) DO NOTHING",
            (ids[entity], name, acc_type, cents, OPENING_DATE, institution),
        )
    return ids
