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


class WebsiteAudit(Base):
    __tablename__ = "website_audits"
    __table_args__ = (Index("ix_audit_biz_time", "business_id", "audited_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    website_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    final_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(
        String(40), default="completed", nullable=False
    )  # completed | blocked_ssrf | unreachable | no_website | error
    classification: Mapped[str] = mapped_column(String(60), nullable=False)
    dns_resolved: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    http_status: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    response_time_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    redirect_chain: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    robots_respected: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    robots_allowed: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    audited_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    ssl_audit: Mapped[Optional["SSLAudit"]] = relationship(
        back_populates="website_audit", uselist=False, cascade="all, delete-orphan"
    )
    seo_audit: Mapped[Optional["SEOAudit"]] = relationship(
        back_populates="website_audit", uselist=False, cascade="all, delete-orphan"
    )
    findings: Mapped[list["WebsiteFinding"]] = relationship(
        back_populates="website_audit", cascade="all, delete-orphan"
    )


class SSLAudit(Base):
    __tablename__ = "ssl_audits"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    audit_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("website_audits.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    has_https: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    certificate_valid: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    issuer: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    subject: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    days_until_expiry: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    hostname_match: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    http_to_https_redirect: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    tls_version: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    security_headers: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    verification_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    website_audit: Mapped["WebsiteAudit"] = relationship(back_populates="ssl_audit")


class SEOAudit(Base):
    __tablename__ = "seo_audits"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    audit_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("website_audits.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    page_title: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    meta_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    h1_heading: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    h1_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    h2_headings: Mapped[Optional[list[str]]] = mapped_column(JSON, nullable=True)
    canonical_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    has_robots_txt: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    has_sitemap_xml: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    has_mobile_viewport: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    images_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    images_missing_alt: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    internal_links_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    broken_links_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    broken_links_sample: Mapped[Optional[list[str]]] = mapped_column(JSON, nullable=True)
    has_contact_page: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    has_about_page: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    has_services_page: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    extracted_emails: Mapped[Optional[list[str]]] = mapped_column(JSON, nullable=True)
    extracted_phones: Mapped[Optional[list[str]]] = mapped_column(JSON, nullable=True)
    social_links: Mapped[Optional[list[str]]] = mapped_column(JSON, nullable=True)
    word_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    html_size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pagespeed_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    website_audit: Mapped["WebsiteAudit"] = relationship(back_populates="seo_audit")


class WebsiteFinding(Base):
    __tablename__ = "website_findings"
    __table_args__ = (Index("ix_finding_biz_sev", "business_id", "severity"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    audit_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("website_audits.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(
        String(60), nullable=False
    )  # availability | security | seo | identity | performance
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    severity: Mapped[str] = mapped_column(
        String(30), nullable=False
    )  # Critical | High | Medium | Low | Informational
    description: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[str] = mapped_column(Text, nullable=False)
    recommendation: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    website_audit: Mapped["WebsiteAudit"] = relationship(back_populates="findings")


class BusinessScore(Base):
    __tablename__ = "business_scores"
    __table_args__ = (Index("ix_score_biz_calc", "business_id", "calculated_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    audit_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("website_audits.id", ondelete="SET NULL"), nullable=True
    )
    technical_health_score: Mapped[float] = mapped_column(Float, nullable=False)
    opportunity_score: Mapped[float] = mapped_column(Float, nullable=False)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False)
    technical_breakdown: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    opportunity_signals: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class AIReport(Base):
    __tablename__ = "ai_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(60), nullable=False)
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    business_overview: Mapped[str] = mapped_column(Text, nullable=False)
    verified_company_info: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    digital_presence_summary: Mapped[str] = mapped_column(Text, nullable=False)
    website_health_summary: Mapped[str] = mapped_column(Text, nullable=False)
    main_problems: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    improvement_opportunities: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    suggested_services: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    next_steps: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    followup_message_draft: Mapped[str] = mapped_column(Text, nullable=False)
    confidence_level: Mapped[str] = mapped_column(String(30), nullable=False)
    evidence_references: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class Recommendation(Base, TimestampMixin):
    __tablename__ = "recommendations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    finding_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("website_findings.id", ondelete="SET NULL"), nullable=True
    )
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    problem_description: Mapped[str] = mapped_column(Text, nullable=False)
    why_it_matters: Mapped[str] = mapped_column(Text, nullable=False)
    recommended_fix: Mapped[str] = mapped_column(Text, nullable=False)
    implementation_steps: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    developer_example: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    complexity: Mapped[str] = mapped_column(String(20), default="Medium", nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), default="New", nullable=False
    )  # New | Reviewed | In Progress | Completed | Rejected


class AuditHistory(Base):
    __tablename__ = "audit_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    previous_audit_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    current_audit_id: Mapped[str] = mapped_column(String(36), nullable=False)
    previous_classification: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    current_classification: Mapped[str] = mapped_column(String(60), nullable=False)
    previous_ssl_valid: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    current_ssl_valid: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    resolved_issues_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    new_issues_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    diff_summary: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class ExportRecord(Base):
    __tablename__ = "exports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    export_type: Mapped[str] = mapped_column(String(20), nullable=False)  # excel | pdf
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    filters_applied: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    row_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class BackgroundJob(Base, TimestampMixin):
    __tablename__ = "background_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    job_type: Mapped[str] = mapped_column(String(60), nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), default="queued", nullable=False
    )  # queued | running | completed | failed
    total_items: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    processed_items: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    result_summary: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class WebsitePerformanceReport(Base):
    """Historical website performance, accessibility, SEO, and best-practices audit reports."""

    __tablename__ = "website_performance_reports"
    __table_args__ = (Index("ix_perf_biz_time", "business_id", "collected_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    audit_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("website_audits.id", ondelete="SET NULL"), nullable=True
    )
    target_url: Mapped[str] = mapped_column(String(500), nullable=False)
    source: Mapped[str] = mapped_column(
        String(120), default="Google Lighthouse CLI", nullable=False
    )
    verification_status: Mapped[str] = mapped_column(
        String(30), default="unavailable", nullable=False
    )  # verified | unavailable | failed
    performance_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    accessibility_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    seo_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    best_practices_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    first_contentful_paint_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    largest_contentful_paint_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    cumulative_layout_shift: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    total_blocking_time_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    raw_metrics: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    error_detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
