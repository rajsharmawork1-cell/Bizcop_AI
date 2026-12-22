"""add_chatbot_questions

Revision ID: 8c4f2a1d6e90
Revises: c2a61e9d4f70
Create Date: 2026-12-22 14:56:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "8c4f2a1d6e90"
down_revision: Union[str, None] = "c2a61e9d4f70"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "chatbot_questions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_chatbot_questions_created_at",
        "chatbot_questions",
        ["created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_chatbot_questions_created_at", table_name="chatbot_questions")
    op.drop_table("chatbot_questions")
