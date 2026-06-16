"""storyboard AI layer — replace explanation Text with steps JSONB + add reasoning Text

Revision ID: 0003
Revises: 0002
Create Date: 2026-06-16 00:00:00.000000
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("ai_explanations", "explanation")
    op.add_column(
        "ai_explanations",
        sa.Column(
            "steps",
            postgresql.JSONB(),
            nullable=False,
            server_default="[]",
        ),
    )
    op.add_column(
        "ai_explanations",
        sa.Column("reasoning", sa.Text()),
    )


def downgrade() -> None:
    op.drop_column("ai_explanations", "reasoning")
    op.drop_column("ai_explanations", "steps")
    op.add_column(
        "ai_explanations",
        sa.Column("explanation", sa.Text(), nullable=False, server_default=""),
    )
