"""team access: accounts an admin creates, deactivation, per-member access

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False))
    op.add_column("users", sa.Column("managed_by", sa.UUID(), nullable=True))
    op.create_foreign_key(
        op.f("fk_users_managed_by_organizations"), "users", "organizations", ["managed_by"], ["id"], ondelete="SET NULL"
    )
    op.create_index(op.f("ix_users_managed_by"), "users", ["managed_by"])
    op.add_column("workspace_members", sa.Column("permissions", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("workspace_members", "permissions")
    op.drop_index(op.f("ix_users_managed_by"), table_name="users")
    op.drop_constraint(op.f("fk_users_managed_by_organizations"), "users", type_="foreignkey")
    op.drop_column("users", "managed_by")
    op.drop_column("users", "is_active")
