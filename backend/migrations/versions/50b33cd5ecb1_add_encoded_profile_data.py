"""add_encoded_profile_data

Revision ID: 50b33cd5ecb1
Revises: 6c89047dca29
Create Date: 2026-12-17 13:45:54.556075
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '50b33cd5ecb1'
down_revision: Union[str, None] = '6c89047dca29'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('users') as batch_op:
        batch_op.add_column(sa.Column('encoded_profile_data', sa.String(length=2000), nullable=True))
        batch_op.alter_column(
            'full_name',
            existing_type=sa.VARCHAR(length=200),
            type_=sa.String(length=500),
            existing_nullable=False,
        )


def downgrade() -> None:
    with op.batch_alter_table('users') as batch_op:
        batch_op.alter_column(
            'full_name',
            existing_type=sa.String(length=500),
            type_=sa.VARCHAR(length=200),
            existing_nullable=False,
        )
        batch_op.drop_column('encoded_profile_data')
