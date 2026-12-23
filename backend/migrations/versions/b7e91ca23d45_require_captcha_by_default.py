"""require_captcha_by_default

Revision ID: b7e91ca23d45
Revises: 8c4f2a1d6e90
Create Date: 2026-12-23 13:23:00.000000
"""
from typing import Sequence, Union

from alembic import op


revision: str = "b7e91ca23d45"
down_revision: Union[str, None] = "8c4f2a1d6e90"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "UPDATE platform_security_settings "
        "SET require_login_captcha = TRUE "
        "WHERE require_login_captcha = FALSE"
    )


def downgrade() -> None:
    # Keep admin-selected security settings intact when rolling back application code.
    pass
