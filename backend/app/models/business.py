from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, new_uuid, utc_now


class Business(Base, TimestampMixin):
    __tablename__ = "businesses"
    __table_args__ = (
        Index("ix_biz_org_norm", "organization_id", "normalized_name"),
        Index("ix_biz_org_city_cat", "organization_id", "city", "category"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(160), nullable=False, default="Uncategorized")
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    address: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    locality: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    state: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    country: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    continent: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    postal_code: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    primary_phone: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    primary_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    website_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    normalized_domain: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)

    verification_status: Mapped[str] = mapped_column(
        String(40), default="unverified", nullable=False
    )  # verified | partially_verified | unverified | conflict_detected
    followup_status: Mapped[str] = mapped_column(
        String(40), default="new", nullable=False
    )  # new | reviewing | contacted | qualified | archived
    is_monitored: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0", nullable=False
    )
    monitoring_stage: Mapped[Optional[str]] = mapped_column(
        String(40), nullable=True
    )  # working | selected_future | None
    monitored_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    assigned_to_user_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    business_status: Mapped[str] = mapped_column(
        String(40), default="OPERATIONAL", server_default="OPERATIONAL", nullable=False
    )  # OPERATIONAL | CLOSED_TEMPORARILY | CLOSED_PERMANENTLY | FUTURE_OPENING | UNKNOWN
    established_year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    established_source: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    google_rating: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    google_review_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    authenticity_status: Mapped[str] = mapped_column(
        String(40), default="unverified", server_default="unverified", nullable=False
    )  # verified_signals | suspicious_review | unverified
    authenticity_signals: Mapped[Optional[list[str]]] = mapped_column(JSON, nullable=True)
    is_demo_data: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    discovered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    last_verified_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    sources: Mapped[list["BusinessSource"]] = relationship(
        back_populates="business", cascade="all, delete-orphan"
    )
    contacts: Mapped[list["BusinessContact"]] = relationship(
        back_populates="business", cascade="all, delete-orphan"
    )
    website: Mapped[Optional["BusinessWebsite"]] = relationship(
        back_populates="business", uselist=False, cascade="all, delete-orphan"
    )


class BusinessSource(Base):
    __tablename__ = "business_sources"
    __table_args__ = (Index("ix_source_biz_name", "business_id", "source_name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_name: Mapped[str] = mapped_column(String(100), nullable=False)
    source_record_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    external_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    observed_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    observed_address: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    observed_phone: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    observed_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    observed_website: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    observed_category: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    is_verified_source: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    raw_payload: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    business: Mapped["Business"] = relationship(back_populates="sources")


class BusinessContact(Base):
    __tablename__ = "business_contacts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    contact_type: Mapped[str] = mapped_column(String(40), nullable=False)  # phone | email | social
    value: Mapped[str] = mapped_column(String(320), nullable=False)
    source_name: Mapped[str] = mapped_column(String(100), nullable=False)
    source_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    business: Mapped["Business"] = relationship(back_populates="contacts")


class BusinessWebsite(Base, TimestampMixin):
    __tablename__ = "business_websites"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    normalized_domain: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    classification: Mapped[str] = mapped_column(
        String(60), default="No Website", nullable=False
    )  # No Website | HTTPS Website | HTTP Only | Website Unreachable | DNS Error | Redirect Error | Server Error | Website Requires Manual Review
    dns_resolved: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    resolved_ips: Mapped[Optional[list[str]]] = mapped_column(JSON, nullable=True)
    is_reachable: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_status_code: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    response_time_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    redirect_chain: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    last_checked_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_successful_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    business: Mapped["Business"] = relationship(back_populates="website")
