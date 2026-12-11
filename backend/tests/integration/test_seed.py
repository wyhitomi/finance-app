"""The dev seed is idempotent and gives each person only their entities."""

import psycopg

from app.seed.dev import seed
from tests.conftest import TestDatabase


def _visible_entities(test_db: TestDatabase, user_id: object) -> set[str]:
    with psycopg.connect(test_db.api_url) as c:
        c.execute("SELECT set_config('app.user_id', %s, true)", (str(user_id),))
        return {r[0] for r in c.execute("SELECT name FROM entities").fetchall()}


def test_seed_is_idempotent_and_private(test_db: TestDatabase) -> None:
    with psycopg.connect(test_db.owner_url) as c:
        ids = seed(c)
        again = seed(c)
        c.commit()
        accounts = c.execute(
            "SELECT count(*) FROM accounts a JOIN entities e ON e.id = a.entity_id "
            "JOIN tenants t ON t.id = e.tenant_id WHERE t.name = 'Grupo Hitomi'"
        ).fetchone()
        emails = {
            r[0] for r in c.execute("SELECT email FROM users WHERE email LIKE '%%@example.test'")
        }
    assert ids == again
    assert accounts == (9,)
    assert {"wagner@example.test", "renata@example.test"} <= emails
    assert _visible_entities(test_db, ids["wagner"]) == {
        "PF Wagner",
        "Família",
        "Hitomi Growth",
        "Hitomi Beauty",
    }
    assert _visible_entities(test_db, ids["renata"]) == {
        "PF Renata",
        "Família",
        "Hitomi Growth",
        "Hitomi Beauty",
    }
