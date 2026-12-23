"""add_require_login_captcha

Revision ID: e8c2a9d14f05
Revises: d7a4f2c91b03
Create Date: 2026-12-19 14:20:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e8c2a9d14f05"
down_revision: Union[str, None] = "d7a4f2c91b03"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("platform_security_settings"):
        op.create_table(
            "platform_security_settings",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("require_root_mfa", sa.Boolean(), server_default="0", nullable=False),
            sa.Column("session_timeout_minutes", sa.Integer(), nullable=False),
            sa.Column("password_min_length", sa.Integer(), nullable=False),
            sa.Column("retention_days", sa.Integer(), nullable=False),
            sa.Column("updated_by", sa.String(length=36), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["updated_by"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        )

    columns = {
        column["name"]
        for column in sa.inspect(op.get_bind()).get_columns("platform_security_settings")
    }
    if "require_login_captcha" not in columns:
        op.add_column(
            "platform_security_settings",
            sa.Column("require_login_captcha", sa.Boolean(), server_default="0", nullable=False),
        )


def downgrade() -> None:
    op.drop_column("platform_security_settings", "require_login_captcha")
