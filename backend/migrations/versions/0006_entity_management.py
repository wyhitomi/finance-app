"""Entity creation function and last-owner protection.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-11
"""

from collections.abc import Sequence
from pathlib import Path

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SQL = Path(__file__).parent.parent / "sql" / "0006_entity_management.sql"


def upgrade() -> None:
    op.execute(SQL.read_text())


def downgrade() -> None:
    op.execute(
        """
        DROP TRIGGER memberships_keep_one_owner ON memberships;
        DROP FUNCTION app.keep_one_owner();
        DROP FUNCTION app.create_entity(uuid, text, entity_kind, currency_code);
        """
    )
