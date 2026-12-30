from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field, model_validator


class DiscoverySearchRequest(BaseModel):
    continent: Optional[str] = Field(default=None, max_length=80)
    country: Optional[str] = Field(default=None, max_length=120)
    state: Optional[str] = Field(default=None, max_length=120)
    city: Optional[str] = Field(default=None, max_length=120)
    village: Optional[str] = Field(default=None, max_length=160)
    locality: Optional[str] = Field(default=None, max_length=160)
    category: str = Field(min_length=2, max_length=160)
    keyword: Optional[str] = Field(default=None, max_length=120)
    limit: int = Field(default=25, ge=1, le=100)
    auto_audit: bool = True
    exclude_closed: bool = True
    exclude_suspicious: bool = False

    @model_validator(mode="after")
    def _ensure_location(self) -> "DiscoverySearchRequest":
        if not (self.city or self.village or self.locality or self.state or self.country):
            raise ValueError("Provide at least a Country, State, City, or Village/Locality.")
        return self


class BusinessCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    category: str = Field(default="General Business", min_length=2, max_length=160)
    description: Optional[str] = None
    address: Optional[str] = None
    locality: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    continent: Optional[str] = None
    postal_code: Optional[str] = None
    primary_phone: Optional[str] = None
    primary_email: Optional[str] = None
    website_url: Optional[str] = None
    established_year: Optional[int] = Field(default=None, ge=1800, le=2030)
    assigned_to_user_id: Optional[str] = None
    social_links: Optional[dict[str, Optional[str]]] = None
    source_name: str = Field(default="Manual Entry", max_length=100)

    @model_validator(mode="before")
    @classmethod
    def _clean_blank_strings(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        cleaned = dict(data)
        for key in (
            "description",
            "address",
            "locality",
            "city",
            "state",
            "country",
            "continent",
            "postal_code",
            "primary_phone",
            "primary_email",
            "website_url",
            "assigned_to_user_id",
        ):
            val = cleaned.get(key)
            if isinstance(val, str):
                stripped = val.strip()
                cleaned[key] = stripped or None
        for req_key in ("name", "category"):
            val = cleaned.get(req_key)
            if isinstance(val, str):
                cleaned[req_key] = val.strip()
        if not cleaned.get("category"):
            cleaned["category"] = "General Business"
        return cleaned


class BusinessUpdateRequest(BaseModel):
    verification_status: Optional[str] = Field(
        default=None, pattern="^(verified|partially_verified|unverified|conflict_detected)$"
    )
    followup_status: Optional[str] = Field(
        default=None, pattern="^(new|reviewing|contacted|qualified|archived)$"
    )
    is_monitored: Optional[bool] = None
    monitoring_stage: Optional[str] = Field(
        default=None, pattern="^(working|selected_future|none)$"
    )
    monitored_at: Optional[datetime] = None
    primary_phone: Optional[str] = None
    primary_email: Optional[str] = None
    website_url: Optional[str] = None
    address: Optional[str] = None
    established_year: Optional[int] = Field(default=None, ge=1800, le=2030)
    assigned_to_user_id: Optional[str] = None


class BusinessSourceOut(BaseModel):
    id: str
    source_name: str
    source_record_url: Optional[str] = None
    external_id: Optional[str] = None
    observed_name: Optional[str] = None
    observed_address: Optional[str] = None
    observed_phone: Optional[str] = None
    observed_email: Optional[str] = None
    observed_website: Optional[str] = None
    observed_category: Optional[str] = None
    is_verified_source: bool
    fetched_at: datetime


class BusinessContactOut(BaseModel):
    id: str
    contact_type: str
    value: str
    source_name: str
    source_url: Optional[str] = None
    is_verified: bool
    observed_at: datetime


class BusinessWebsiteOut(BaseModel):
    id: str
    url: Optional[str] = None
    normalized_domain: Optional[str] = None
    classification: str
    dns_resolved: Optional[bool] = None
    is_reachable: bool
    consecutive_failures: int
    last_status_code: Optional[int] = None
    response_time_ms: Optional[float] = None
    redirect_chain: Optional[list[dict[str, Any]]] = None
    last_checked_at: Optional[datetime] = None
    last_successful_at: Optional[datetime] = None


class BusinessSummaryOut(BaseModel):
    id: str
    name: str
    category: str
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    continent: Optional[str] = None
    primary_phone: Optional[str] = None
    primary_email: Optional[str] = None
    website_url: Optional[str] = None
    google_maps_url: Optional[str] = None
    social_search_links: list[dict[str, str]] = []
    verification_status: str
    followup_status: str
    is_monitored: bool = False
    monitoring_stage: Optional[str] = None
    monitored_at: Optional[datetime] = None
    assigned_to_user_id: Optional[str] = None
    assigned_to_name: Optional[str] = None
    business_status: str = "OPERATIONAL"
    established_year: Optional[int] = None
    established_source: Optional[str] = None
    google_rating: Optional[float] = None
    google_review_count: Optional[int] = None
    authenticity_status: str = "unverified"
    authenticity_signals: list[str] = []
    is_demo_data: bool
    website_classification: str
    has_website: str = "No"
    ssl_certified: str = "N/A"
    website_accuracy: Optional[float] = None
    changes_needed: str = ""
    website_activity: str = "Pending Audit"
    company_bio: str = ""
    extra_details_tips: str = ""
    technical_health_score: Optional[float] = None
    technical_health_raw: Optional[float] = None
    technical_maximum_score: int = 65
    social_score_raw: Optional[float] = None
    social_score_display: Optional[int] = None
    combined_average_raw: Optional[float] = None
    combined_average_display: Optional[int] = None
    social_averages: Optional[dict[str, Any]] = None
    opportunity_score: Optional[float] = None
    opportunity_raw: Optional[float] = None
    opportunity_maximum_score: int = 65
    findings_count: int = 0
    discovered_at: datetime
    last_audited_at: Optional[datetime] = None


class PaginatedBusinessesOut(BaseModel):
    items: list[BusinessSummaryOut]
    total: int
    page: int
    page_size: int


class DiscoveryResultOut(BaseModel):
    query: dict[str, Any]
    source: str
    attribution: str
    discovered_count: int
    created_count: int
    duplicate_merged_count: int
    businesses: list[BusinessSummaryOut]
    warning: Optional[str] = None


class PlaceCandidateOut(BaseModel):
    candidate_id: str
    already_saved: bool = False
    business_id: Optional[str] = None
    name: str
    category: str = "General Business"
    description: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    primary_phone: Optional[str] = None
    website_url: Optional[str] = None
    business_status: str = "OPERATIONAL"
    google_rating: Optional[float] = None
    google_review_count: Optional[int] = None
    source_name: str
    source_record_url: Optional[str] = None
    external_id: Optional[str] = None


class PlaceLookupOut(BaseModel):
    query: str
    google_places_enabled: bool
    items: list[PlaceCandidateOut]
    warning: Optional[str] = None


class SelectCandidateRequest(BaseModel):
    business_id: Optional[str] = None
    name: str = Field(min_length=2, max_length=255)
    category: str = Field(default="General Business", min_length=1, max_length=160)
    description: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    primary_phone: Optional[str] = None
    website_url: Optional[str] = None
    business_status: str = "OPERATIONAL"
    google_rating: Optional[float] = None
    google_review_count: Optional[int] = None
    source_name: str = "Google Places API"
    source_record_url: Optional[str] = None
    external_id: Optional[str] = None
    run_audit: bool = True
