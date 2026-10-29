"""assets: things the agent makes (images, documents), versioned through files

Revision ID: 0006
Revises: 0005
Create Date: 2026-10-26
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "assets",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("conversation_id", sa.UUID(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("current_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name=op.f("fk_assets_workspace_id_workspaces"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_assets_conversation_id_conversations"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_assets_created_by_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assets")),
    )
    op.create_index(op.f("ix_assets_workspace_id"), "assets", ["workspace_id"], unique=False)
    op.create_index(op.f("ix_assets_conversation_id"), "assets", ["conversation_id"], unique=False)
    op.create_index(op.f("ix_assets_created_by"), "assets", ["created_by"], unique=False)

    op.add_column("files", sa.Column("asset_id", sa.UUID(), nullable=True))
    op.add_column("files", sa.Column("version", sa.Integer(), nullable=True))
    op.create_foreign_key(op.f("fk_files_asset_id_assets"), "files", "assets", ["asset_id"], ["id"], ondelete="CASCADE")
    op.create_index(op.f("ix_files_asset_id"), "files", ["asset_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_files_asset_id"), table_name="files")
    op.drop_constraint(op.f("fk_files_asset_id_assets"), "files", type_="foreignkey")
    op.drop_column("files", "version")
    op.drop_column("files", "asset_id")
    op.drop_table("assets")
