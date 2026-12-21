"""add_user_profile_image_path

Revision ID: d7a4f2c91b03
Revises: c3e8a1b4f902
Create Date: 2026-12-19 12:30:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d7a4f2c91b03"
down_revision: Union[str, None] = "c3e8a1b4f902"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("profile_image_path", sa.String(length=500), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "profile_image_path")
