"""store connector secrets as plain JSON (drop encryption)

Revision ID: 0002
Revises: 0001
Create Date: 2026-10-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Encrypted values can't be carried over without the old key; saved connectors must be re-entered.
    op.execute("DELETE FROM connector_credentials")
    op.drop_column("connector_credentials", "secrets_encrypted")
    op.add_column(
        "connector_credentials",
        sa.Column("secrets", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
    )


def downgrade() -> None:
    op.execute("DELETE FROM connector_credentials")
    op.drop_column("connector_credentials", "secrets")
    op.add_column("connector_credentials", sa.Column("secrets_encrypted", sa.Text(), nullable=False))
