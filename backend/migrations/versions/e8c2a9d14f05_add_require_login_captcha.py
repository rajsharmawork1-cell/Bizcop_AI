"""add_require_login_captcha

Revision ID: e8c2a9d14f05
Revises: d7a4f2c91b03
Create Date: 2026-12-19 14:20:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e8c2a9d14f05"
down_revision: Union[str, None] = "d7a4f2c91b03"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "platform_security_settings",
        sa.Column("require_login_captcha", sa.Boolean(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("platform_security_settings", "require_login_captcha")
