"""add document processing heartbeat

Revision ID: a872c5ea1e96
Revises: 8fd8b4dd682c
"""

from alembic import op
import sqlalchemy as sa


revision = "a872c5ea1e96"
down_revision = "8fd8b4dd682c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column(
            "processing_heartbeat_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("documents", "processing_heartbeat_at")