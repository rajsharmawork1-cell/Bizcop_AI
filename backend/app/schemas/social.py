from typing import Optional

from pydantic import BaseModel, Field


class SocialProfileBulkInput(BaseModel):
    instagram: Optional[str] = None
    facebook: Optional[str] = None
    linkedin: Optional[str] = None
    youtube: Optional[str] = None
    tiktok: Optional[str] = None
    x: Optional[str] = None
    pinterest: Optional[str] = None
    other: Optional[str] = None
    extra_urls: list[str] = Field(default_factory=list)
    is_verified_match: bool = False
    replace_existing: bool = False


class SocialProfilePatch(BaseModel):
    is_verified_match: Optional[bool] = None
    profile_url: Optional[str] = None
    audit_notes: Optional[str] = None
    verification_status: Optional[str] = None
    identity_match_status: Optional[str] = None


class RunSocialAuditRequest(BaseModel):
    audit_period_days: int = Field(default=90, ge=7, le=365)
    active_days_threshold: int = Field(default=30, ge=1, le=180)
    irregular_days_threshold: int = Field(default=90, ge=7, le=365)
    industry_preset: Optional[str] = None


class SocialPlatformSearchRequest(BaseModel):
    auto_save_matched: bool = True
    probe_handles: bool = True


class ManualAdEvidenceRequest(BaseModel):
    platform: str = Field(default="meta_ads")
    ad_status: str = Field(
        ...,
        description="Active ads found | No ads found in checked sources | Historical ads found | Advertiser identity mismatch | Unable to verify",
    )
    advertiser_name: Optional[str] = Field(default=None, max_length=255)
    identity_match: Optional[bool] = None
    ads_count: Optional[int] = Field(default=None, ge=0)
    evidence_url: Optional[str] = Field(default=None, max_length=700)
    creative_summary: Optional[str] = Field(default=None, max_length=1000)
    region: Optional[str] = Field(default=None, max_length=40)
