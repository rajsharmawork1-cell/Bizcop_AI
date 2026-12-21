"""add_website_performance_reports

Revision ID: b1d9c4e2a701
Revises: f08988a08b00
Create Date: 2026-12-18 17:35:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b1d9c4e2a701"
down_revision: Union[str, None] = "f08988a08b00"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "website_performance_reports",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("business_id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("audit_id", sa.String(length=36), nullable=True),
        sa.Column("target_url", sa.String(length=500), nullable=False),
        sa.Column("source", sa.String(length=120), nullable=False),
        sa.Column("verification_status", sa.String(length=30), nullable=False),
        sa.Column("performance_score", sa.Float(), nullable=True),
        sa.Column("accessibility_score", sa.Float(), nullable=True),
        sa.Column("seo_score", sa.Float(), nullable=True),
        sa.Column("best_practices_score", sa.Float(), nullable=True),
        sa.Column("first_contentful_paint_ms", sa.Float(), nullable=True),
        sa.Column("largest_contentful_paint_ms", sa.Float(), nullable=True),
        sa.Column("cumulative_layout_shift", sa.Float(), nullable=True),
        sa.Column("total_blocking_time_ms", sa.Float(), nullable=True),
        sa.Column("raw_metrics", sa.JSON(), nullable=True),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["audit_id"], ["website_audits.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_perf_biz_time", "website_performance_reports", ["business_id", "collected_at"], unique=False)
    op.create_index(op.f("ix_website_performance_reports_business_id"), "website_performance_reports", ["business_id"], unique=False)
    op.create_index(op.f("ix_website_performance_reports_organization_id"), "website_performance_reports", ["organization_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_website_performance_reports_organization_id"), table_name="website_performance_reports")
    op.drop_index(op.f("ix_website_performance_reports_business_id"), table_name="website_performance_reports")
    op.drop_index("ix_perf_biz_time", table_name="website_performance_reports")
    op.drop_table("website_performance_reports")
