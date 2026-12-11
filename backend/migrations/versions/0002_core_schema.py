"""Core multi-tenant data model.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-11
"""

from collections.abc import Sequence
from pathlib import Path

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SQL = Path(__file__).parent.parent / "sql" / "0002_core_schema.sql"


def upgrade() -> None:
    op.execute(SQL.read_text())


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE audit_log, splits, transactions, service_accounts, categories,
          account_grants, accounts, memberships, entities, users, tenants CASCADE;
        DROP TYPE transaction_status, category_kind, account_type, member_role, entity_kind;
        DROP DOMAIN currency_code;
        DROP SCHEMA app CASCADE;
        """
    )
