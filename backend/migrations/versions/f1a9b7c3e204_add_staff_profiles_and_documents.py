"""add_staff_profiles_and_documents

Revision ID: f1a9b7c3e204
Revises: e8c2a9d14f05
Create Date: 2026-12-19 15:35:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f1a9b7c3e204"
down_revision: Union[str, None] = "e8c2a9d14f05"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "staff_profiles",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("profile_category", sa.String(length=20), nullable=False),
        sa.Column("record_code", sa.String(length=30), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("profile_photo_path", sa.String(length=500), nullable=True),
        sa.Column("mobile_number", sa.String(length=40), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("college_university", sa.String(length=255), nullable=True),
        sa.Column("department", sa.String(length=120), nullable=False),
        sa.Column("designation", sa.String(length=120), nullable=False),
        sa.Column("date_of_joining", sa.String(length=20), nullable=True),
        sa.Column("monthly_salary", sa.String(length=80), nullable=True),
        sa.Column("salary_stipend", sa.String(length=80), nullable=True),
        sa.Column("internship_start_date", sa.String(length=20), nullable=True),
        sa.Column("internship_end_date", sa.String(length=20), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="ACTIVE", nullable=False),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "record_code", name="uq_staff_org_code"),
    )
    op.create_index("ix_staff_org_category", "staff_profiles", ["organization_id", "profile_category"])
    op.create_index(op.f("ix_staff_profiles_email"), "staff_profiles", ["email"])
    op.create_index(op.f("ix_staff_profiles_organization_id"), "staff_profiles", ["organization_id"])
    op.create_index(op.f("ix_staff_profiles_profile_category"), "staff_profiles", ["profile_category"])
    op.create_index(op.f("ix_staff_profiles_record_code"), "staff_profiles", ["record_code"])
    op.create_index(op.f("ix_staff_profiles_status"), "staff_profiles", ["status"])

    op.create_table(
        "staff_documents",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("staff_profile_id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("stored_filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=120), nullable=True),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("uploaded_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["staff_profile_id"], ["staff_profiles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["uploaded_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_staff_documents_organization_id"), "staff_documents", ["organization_id"])
    op.create_index(op.f("ix_staff_documents_staff_profile_id"), "staff_documents", ["staff_profile_id"])


def downgrade() -> None:
    op.drop_table("staff_documents")
    op.drop_table("staff_profiles")
