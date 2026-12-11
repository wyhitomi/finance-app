"""Job queue schema (Procrastinate) and base grants for the API role.

Revision ID: 0001
Revises:
Create Date: 2026-12-11
"""

from collections.abc import Sequence

from alembic import op
from procrastinate.schema import SchemaManager

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(SchemaManager.get_schema())
    op.execute("GRANT USAGE ON SCHEMA public TO finance_api")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO finance_api")
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO finance_api")
    op.execute("GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO finance_api")


def downgrade() -> None:
    raise NotImplementedError("The job queue schema cannot be downgraded")
