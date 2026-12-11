"""The ORM models must describe exactly the columns the migrations create."""

import psycopg

from app.db.models import Base
from tests.conftest import TestDatabase


def test_every_model_column_exists_with_matching_nullability(test_db: TestDatabase) -> None:
    with psycopg.connect(test_db.owner_url) as conn:
        rows = conn.execute(
            """SELECT table_name, column_name, is_nullable = 'YES'
               FROM information_schema.columns WHERE table_schema = 'public'"""
        ).fetchall()
    db_columns = {(t, c): nullable for t, c, nullable in rows}
    for table in Base.metadata.sorted_tables:
        db_table_cols = {c for (t, c) in db_columns if t == table.name}
        model_cols = {c.name for c in table.columns}
        assert model_cols == db_table_cols, f"{table.name}: {model_cols ^ db_table_cols}"
        for column in table.columns:
            if column.primary_key:
                continue
            assert column.nullable == db_columns[(table.name, column.name)], (
                f"{table.name}.{column.name} nullability differs"
            )
