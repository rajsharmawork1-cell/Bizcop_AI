"""add_lead_assignment_and_branding

Revision ID: 6c89047dca29
Revises: 77d430ad3b1a
Create Date: 2026-12-17 13:32:58.867345
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '6c89047dca29'
down_revision: Union[str, None] = '77d430ad3b1a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('businesses') as batch_op:
        batch_op.add_column(sa.Column('assigned_to_user_id', sa.String(length=36), nullable=True))
        batch_op.create_index(op.f('ix_businesses_assigned_to_user_id'), ['assigned_to_user_id'], unique=False)
        batch_op.create_foreign_key('fk_businesses_assigned_user', 'users', ['assigned_to_user_id'], ['id'], ondelete='SET NULL')

    op.add_column('organizations', sa.Column('brand_name', sa.String(length=200), nullable=True))
    op.add_column('organizations', sa.Column('brand_email', sa.String(length=255), nullable=True))
    op.add_column('organizations', sa.Column('brand_phone', sa.String(length=80), nullable=True))
    op.add_column('organizations', sa.Column('brand_footer', sa.String(length=400), nullable=True))


def downgrade() -> None:
    op.drop_column('organizations', 'brand_footer')
    op.drop_column('organizations', 'brand_phone')
    op.drop_column('organizations', 'brand_email')
    op.drop_column('organizations', 'brand_name')
    with op.batch_alter_table('businesses') as batch_op:
        batch_op.drop_constraint('fk_businesses_assigned_user', type_='foreignkey')
        batch_op.drop_index(op.f('ix_businesses_assigned_to_user_id'))
        batch_op.drop_column('assigned_to_user_id')
