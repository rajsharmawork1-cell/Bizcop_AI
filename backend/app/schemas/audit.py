from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


class SSLAuditOut(BaseModel):
    has_https: bool
    certificate_valid: bool
    issuer: Optional[str] = None
    subject: Optional[str] = None
    expires_at: Optional[datetime] = None
    days_until_expiry: Optional[int] = None
    hostname_match: bool
    http_to_https_redirect: Optional[bool] = None
    tls_version: Optional[str] = None
    security_headers: Optional[dict[str, Any]] = None
    verification_error: Optional[str] = None


class SEOAuditOut(BaseModel):
    page_title: Optional[str] = None
    meta_description: Optional[str] = None
    h1_heading: Optional[str] = None
    h1_count: int
    h2_headings: Optional[list[str]] = None
    canonical_url: Optional[str] = None
    has_robots_txt: bool
    has_sitemap_xml: bool
    has_mobile_viewport: bool
    images_total: int
    images_missing_alt: int
    internal_links_count: int
    broken_links_count: int
    broken_links_sample: Optional[list[str]] = None
    has_contact_page: bool
    has_about_page: bool
    has_services_page: bool
    extracted_emails: Optional[list[str]] = None
    extracted_phones: Optional[list[str]] = None
    social_links: Optional[list[str]] = None
    word_count: int
    html_size_bytes: int
    pagespeed_score: Optional[float] = None


class WebsiteFindingOut(BaseModel):
    id: str
    category: str
    code: str
    title: str
    severity: str
    description: str
    evidence: str
    recommendation: str
    source_url: Optional[str] = None
    detected_at: datetime


class BusinessScoreOut(BaseModel):
    technical_health_score: float
    opportunity_score: float
    confidence_score: float
    technical_breakdown: dict[str, Any]
    opportunity_signals: list[dict[str, Any]]
    calculated_at: datetime


class RecommendationOut(BaseModel):
    id: str
    code: str
    title: str
    problem_description: str
    why_it_matters: str
    recommended_fix: str
    implementation_steps: list[str]
    developer_example: Optional[str] = None
    complexity: str
    status: str
    updated_at: datetime


class RecommendationStatusUpdate(BaseModel):
    status: str = Field(pattern="^(New|Reviewed|In Progress|Completed|Rejected)$")


class WebsiteAuditOut(BaseModel):
    id: str
    business_id: str
    website_url: Optional[str] = None
    final_url: Optional[str] = None
    status: str
    classification: str
    dns_resolved: Optional[bool] = None
    http_status: Optional[int] = None
    response_time_ms: Optional[float] = None
    redirect_chain: Optional[list[dict[str, Any]]] = None
    robots_respected: bool
    robots_allowed: Optional[bool] = None
    error_message: Optional[str] = None
    audited_at: datetime
    ssl_audit: Optional[SSLAuditOut] = None
    seo_audit: Optional[SEOAuditOut] = None
    findings: list[WebsiteFindingOut] = []


class AIReportOut(BaseModel):
    id: str
    business_id: str
    provider: str
    model_name: str
    business_overview: str
    verified_company_info: dict[str, Any]
    digital_presence_summary: str
    website_health_summary: str
    main_problems: list[str]
    improvement_opportunities: list[dict[str, Any]]
    suggested_services: list[dict[str, Any]]
    next_steps: list[str]
    followup_message_draft: str
    confidence_level: str
    evidence_references: list[dict[str, Any]]
    generated_at: datetime


class AuditHistoryOut(BaseModel):
    id: str
    previous_audit_id: Optional[str] = None
    current_audit_id: str
    previous_classification: Optional[str] = None
    current_classification: str
    previous_ssl_valid: Optional[bool] = None
    current_ssl_valid: Optional[bool] = None
    resolved_issues_count: int
    new_issues_count: int
    diff_summary: dict[str, Any]
    recorded_at: datetime


class BatchAuditRequest(BaseModel):
    business_ids: list[str] = Field(min_length=1, max_length=100)


class ScoringWeightsUpdate(BaseModel):
    weights: dict[str, float]


class ExportFilterRequest(BaseModel):
    search: Optional[str] = None
    category: Optional[str] = None
    classification: Optional[str] = None
    min_opportunity_score: Optional[float] = None
    business_id: Optional[str] = None
