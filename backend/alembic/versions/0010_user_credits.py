"""Per-user credits granted by platform admin.

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-16
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("credits_granted", sa.Integer(), server_default="0", nullable=False),
    )
    # Existing approved merchants get the same starter allotment as new accounts.
    op.execute(
        "UPDATE users SET credits_granted = 500 "
        "WHERE approval_status = 'approved' AND credits_granted = 0"
    )


def downgrade() -> None:
    op.drop_column("users", "credits_granted")
