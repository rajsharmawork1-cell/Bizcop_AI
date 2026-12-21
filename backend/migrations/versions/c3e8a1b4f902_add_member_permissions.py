"""add_member_permissions

Revision ID: c3e8a1b4f902
Revises: b1d9c4e2a701
Create Date: 2026-12-19 11:40:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c3e8a1b4f902"
down_revision: Union[str, None] = "b1d9c4e2a701"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("organization_members", sa.Column("permissions", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("organization_members", "permissions")
