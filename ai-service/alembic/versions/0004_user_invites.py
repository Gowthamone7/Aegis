"""Add user_invites table for one-time hashed invite links.

Revision ID: 0004_user_invites
Revises: 0003_user_profile_fields
Create Date: 2026-12-24 18:05:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0004_user_invites"
down_revision: Union[str, Sequence[str], None] = "0003_user_profile_fields"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create user_invites table with SHA-256 token_hash and SET NULL user FKs."""
    op.create_table(
        "user_invites",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("tenant", sa.String(length=80), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("used_by_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"],
            ["users.id"],
            name="fk_user_invites_created_by_id",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["used_by_id"],
            ["users.id"],
            name="fk_user_invites_used_by_id",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_user_invites_token_hash"), "user_invites", ["token_hash"], unique=True)
    op.create_index(op.f("ix_user_invites_tenant"), "user_invites", ["tenant"], unique=False)


def downgrade() -> None:
    """Drop user_invites table and its indexes."""
    op.drop_index(op.f("ix_user_invites_tenant"), table_name="user_invites")
    op.drop_index(op.f("ix_user_invites_token_hash"), table_name="user_invites")
    op.drop_table("user_invites")
