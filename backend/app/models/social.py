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
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, new_uuid, utc_now


class SocialProfile(Base, TimestampMixin):
    __tablename__ = "social_profiles"
    __table_args__ = (
        Index("ix_social_profile_biz_plat", "business_id", "platform"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform: Mapped[str] = mapped_column(
        String(40), nullable=False
    )  # instagram | facebook | linkedin | youtube | tiktok | x | pinterest | other
    profile_url: Mapped[str] = mapped_column(String(600), nullable=False)
    normalized_url: Mapped[Optional[str]] = mapped_column(String(600), nullable=True, index=True)
    username: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    display_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    source_page_url: Mapped[Optional[str]] = mapped_column(String(600), nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(40), default="Pending", nullable=False
    )  # Verified | Pending | Manual Review | Private | Unavailable | Invalid
    identity_match_status: Mapped[str] = mapped_column(
        String(40), default="Pending", nullable=False
    )  # Matched | Mismatch | Manual Review | Pending
    is_verified_match: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(
        String(40), default="Not Verified", nullable=False
    )  # Active | Inactive | Irregular | Not Verified | Private | Not Provided | Unable to Access
    source: Mapped[str] = mapped_column(String(120), default="Manual Entry", nullable=False)
    corrected_by_user_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    corrected_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    audit_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class SocialProfileAudit(Base):
    __tablename__ = "social_profile_audits"
    __table_args__ = (Index("ix_social_audit_biz_time", "business_id", "observed_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    social_profile_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("social_profiles.id", ondelete="SET NULL"), nullable=True
    )
    audit_session_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("website_audits.id", ondelete="SET NULL"), nullable=True, index=True
    )
    platform: Mapped[str] = mapped_column(String(40), nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    evidence_url: Mapped[Optional[str]] = mapped_column(String(600), nullable=True)
    audit_period_days: Mapped[int] = mapped_column(Integer, default=90, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(40), nullable=False)
    status_label: Mapped[str] = mapped_column(String(40), nullable=False)
    activity_status: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    last_post_date: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    posts_30_days: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    posts_90_days: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    follower_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    engagement_metrics: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    evidence_coverage: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    audited_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=True
    )
    profile_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    username: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    has_profile_picture: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    bio_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    website_link: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    website_link_works: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    contact_info: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    profile_completeness_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    identity_match: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    collected_metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    coverage: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class SocialActivityMetric(Base):
    __tablename__ = "social_activity_metrics"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    audit_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("social_profile_audits.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform: Mapped[str] = mapped_column(String(40), nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    evidence_url: Mapped[Optional[str]] = mapped_column(String(600), nullable=True)
    audit_period_days: Mapped[int] = mapped_column(Integer, default=90, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(40), nullable=False)
    posts_30d: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    posts_90d: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    latest_post_date: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    posting_frequency_per_week: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    activity_status: Mapped[str] = mapped_column(String(40), nullable=False)
    collected_metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    coverage: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class SocialEngagementMetric(Base):
    __tablename__ = "social_engagement_metrics"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    audit_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("social_profile_audits.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform: Mapped[str] = mapped_column(String(40), nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    evidence_url: Mapped[Optional[str]] = mapped_column(String(600), nullable=True)
    audit_period_days: Mapped[int] = mapped_column(Integer, default=90, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(40), nullable=False)
    followers_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    recent_likes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    recent_comments: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    recent_views: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    engagement_rate: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    collected_metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    coverage: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class AdvertisingAudit(Base):
    __tablename__ = "advertising_audits"
    __table_args__ = (Index("ix_ad_audit_biz_plat", "business_id", "platform"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform: Mapped[str] = mapped_column(
        String(40), nullable=False
    )  # google_ads | meta_ads | linkedin_ads | tiktok_ads | youtube_ads
    source: Mapped[str] = mapped_column(String(160), nullable=False)
    evidence_url: Mapped[Optional[str]] = mapped_column(String(600), nullable=True)
    audit_period_days: Mapped[int] = mapped_column(Integer, default=90, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(40), nullable=False)
    ad_status: Mapped[str] = mapped_column(
        String(60), nullable=False
    )  # Active ads found | No ads found in checked sources | Historical ads found | Advertiser identity mismatch | Unable to verify | Source unavailable
    advertiser_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    identity_match: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    ads_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    regions: Mapped[Optional[list[str]]] = mapped_column(JSON, nullable=True)
    latest_ad_date: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    collected_metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    coverage: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class AdvertisingEvidence(Base):
    __tablename__ = "advertising_evidence"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    advertising_audit_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("advertising_audits.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform: Mapped[str] = mapped_column(String(40), nullable=False)
    source: Mapped[str] = mapped_column(String(160), nullable=False)
    evidence_url: Mapped[Optional[str]] = mapped_column(String(600), nullable=True)
    audit_period_days: Mapped[int] = mapped_column(Integer, default=90, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(40), nullable=False)
    creative_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ad_start_date: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    ad_end_date: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    region: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    collected_metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    coverage: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class DigitalPresenceScore(Base):
    __tablename__ = "digital_presence_scores"
    __table_args__ = (Index("ix_dp_score_biz_time", "business_id", "calculated_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    raw_score: Mapped[float] = mapped_column(Float, nullable=False)  # out of 65
    maximum_score: Mapped[int] = mapped_column(Integer, default=65, nullable=False)  # always 65
    display_score: Mapped[int] = mapped_column(Integer, nullable=False)  # round((raw/65)*100)
    component_breakdown: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    evidence_coverage: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    audit_period_days: Mapped[int] = mapped_column(Integer, default=90, nullable=False)
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class SocialRecommendation(Base, TimestampMixin):
    __tablename__ = "social_recommendations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform: Mapped[str] = mapped_column(String(40), nullable=False)
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    verified_observation: Mapped[str] = mapped_column(Text, nullable=False)
    recommendation: Mapped[str] = mapped_column(Text, nullable=False)
    ai_explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    priority: Mapped[str] = mapped_column(String(30), default="Medium", nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="New", nullable=False)


class AuditSource(Base):
    __tablename__ = "audit_sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform: Mapped[str] = mapped_column(String(40), nullable=False)
    source: Mapped[str] = mapped_column(String(160), nullable=False)
    evidence_url: Mapped[Optional[str]] = mapped_column(String(600), nullable=True)
    audit_period_days: Mapped[int] = mapped_column(Integer, default=90, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(40), nullable=False)
    http_status: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    error_detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    collected_metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    coverage: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class WebsiteCrawlJob(Base):
    __tablename__ = "website_crawl_jobs"
    __table_args__ = (Index("ix_crawl_job_biz_time", "business_id", "started_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    audit_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("website_audits.id", ondelete="SET NULL"), nullable=True, index=True
    )
    website_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(
        String(40), default="Queued", nullable=False
    )  # Queued | Running | Completed | Unable to Complete | Failed
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    pages_discovered: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pages_processed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_pages: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    social_profiles_detected: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class WebsiteCrawledPage(Base):
    __tablename__ = "website_crawled_pages"
    __table_args__ = (Index("ix_crawled_page_job_url", "crawl_job_id", "page_url"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    crawl_job_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("website_crawl_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    page_url: Mapped[str] = mapped_column(String(700), nullable=False)
    page_title: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    http_status: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    discovered_from: Mapped[str] = mapped_column(String(60), default="homepage", nullable=False)
    contains_social_links: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    social_links_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    crawled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class SocialAuditHistory(Base):
    __tablename__ = "social_audit_history"
    __table_args__ = (Index("ix_social_hist_biz_time", "business_id", "started_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    audit_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("website_audits.id", ondelete="SET NULL"), nullable=True, index=True
    )
    crawl_job_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("website_crawl_jobs.id", ondelete="SET NULL"), nullable=True
    )
    initiated_by: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(40), default="Queued", nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
