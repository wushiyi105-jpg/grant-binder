"""grant reviews

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "grant_reviews",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("application_id", sa.String(32), sa.ForeignKey("applications.id"), nullable=False),
        sa.Column("application_revision", sa.Integer(), nullable=False),
        sa.Column("check_id", sa.String(40), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("severity", sa.String(12), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("memo_title", sa.String(200), nullable=False),
        sa.Column("memo_body", sa.Text(), nullable=False),
        sa.Column("memo_revision", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_grant_reviews_application_id", "grant_reviews", ["application_id"])


def downgrade() -> None:
    op.drop_index("ix_grant_reviews_application_id", table_name="grant_reviews")
    op.drop_table("grant_reviews")
