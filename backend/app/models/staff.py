from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, new_uuid, utc_now


class StaffProfile(Base, TimestampMixin):
    """Separate HR profile directory for Employees (EMP-XXXX) and Interns (INT-XXXX)."""

    __tablename__ = "staff_profiles"
    __table_args__ = (
        UniqueConstraint("organization_id", "record_code", name="uq_staff_org_code"),
        Index("ix_staff_org_category", "organization_id", "profile_category"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    profile_category: Mapped[str] = mapped_column(
        String(20), nullable=False, index=True
    )  # employee | intern
    record_code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    profile_photo_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    mobile_number: Mapped[str] = mapped_column(String(40), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    college_university: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    department: Mapped[str] = mapped_column(String(120), nullable=False)
    designation: Mapped[str] = mapped_column(String(120), nullable=False)
    date_of_joining: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    monthly_salary: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    salary_stipend: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    internship_start_date: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    internship_end_date: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), default="ACTIVE", server_default="ACTIVE", nullable=False, index=True
    )  # ACTIVE | DEACTIVATED
    created_by_user_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    documents: Mapped[list["StaffDocument"]] = relationship(
        back_populates="staff_profile",
        cascade="all, delete-orphan",
        order_by="StaffDocument.created_at.desc()",
    )


class StaffDocument(Base):
    """Documents attached to an Employee or Intern profile."""

    __tablename__ = "staff_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    staff_profile_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("staff_profiles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    uploaded_by_user_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    staff_profile: Mapped["StaffProfile"] = relationship(back_populates="documents")
