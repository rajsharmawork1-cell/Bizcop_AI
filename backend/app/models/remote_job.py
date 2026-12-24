from datetime import datetime
from typing import Optional

from sqlalchemy import JSON, DateTime, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, new_uuid, utc_now


class RemoteJob(Base, TimestampMixin):
    __tablename__ = "remote_jobs"
    __table_args__ = (
        UniqueConstraint("organization_id", "dedupe_key", name="uq_remote_job_org_dedupe"),
        Index("ix_remote_job_org_posted", "organization_id", "posted_at"),
        Index("ix_remote_job_org_country", "organization_id", "country"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    organization_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    dedupe_key: Mapped[str] = mapped_column(String(500), nullable=False)
    title: Mapped[str] = mapped_column(String(320), nullable=False)
    company: Mapped[str] = mapped_column(String(255), nullable=False)
    location: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    country: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    employment_type: Mapped[str] = mapped_column(String(80), nullable=False, default="Full-time")
    work_mode: Mapped[str] = mapped_column(String(80), nullable=False, default="Remote")
    category: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    source_url: Mapped[str] = mapped_column(String(1000), nullable=False)
    external_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    salary_text: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
