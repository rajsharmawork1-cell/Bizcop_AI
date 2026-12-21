from datetime import datetime
from typing import Optional

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=8, max_length=128)
    organization_name: str = Field(min_length=2, max_length=200)
    captcha_id: Optional[str] = Field(default=None, max_length=128)
    captcha_answer: Optional[str] = Field(default=None, max_length=24)
    client_timezone: Optional[str] = Field(default=None, max_length=80)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    mfa_code: Optional[str] = Field(default=None, max_length=12)
    captcha_id: Optional[str] = Field(default=None, max_length=128)
    captcha_answer: Optional[str] = Field(default=None, max_length=24)
    client_timezone: Optional[str] = Field(default=None, max_length=80)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr
    captcha_id: Optional[str] = Field(default=None, max_length=128)
    captcha_answer: Optional[str] = Field(default=None, max_length=24)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=8)
    new_password: str = Field(min_length=8, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=8)


class UserProfileUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    phone: Optional[str] = Field(default=None, max_length=60)
    job_title: Optional[str] = Field(default=None, max_length=120)
    department: Optional[str] = Field(default=None, max_length=120)
    location: Optional[str] = Field(default=None, max_length=160)
    bio: Optional[str] = Field(default=None, max_length=600)


class AdminUserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=8, max_length=128)
    role: str = Field(
        default="employee",
        pattern="^(admin|manager|employee|viewer|standard_user)$",
    )
    phone: Optional[str] = Field(default=None, max_length=60)
    job_title: Optional[str] = Field(default=None, max_length=120)
    department: Optional[str] = Field(default=None, max_length=120)
    location: Optional[str] = Field(default=None, max_length=160)
    reporting_manager_id: Optional[str] = None


class AdminUserUpdate(BaseModel):
    role: Optional[str] = Field(
        default=None,
        pattern="^(super_admin|admin|manager|employee|viewer|standard_user)$",
    )
    is_active: Optional[bool] = None
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    phone: Optional[str] = Field(default=None, max_length=60)
    job_title: Optional[str] = Field(default=None, max_length=120)
    department: Optional[str] = Field(default=None, max_length=120)
    location: Optional[str] = Field(default=None, max_length=160)
    reporting_manager_id: Optional[str] = None
    reason: Optional[str] = Field(default=None, max_length=500)


class AdminUserPermissionsUpdate(BaseModel):
    permissions: Optional[list[str]] = Field(
        default=None,
        description="List of permission keys from PERMISSION_CATALOG, or null to reset to role defaults.",
    )
    reason: Optional[str] = Field(default=None, max_length=500)


class AccountBlockRequest(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=500)


class RootTransferRequest(BaseModel):
    target_user_id: str
    password: str = Field(min_length=1, max_length=128)
    reason: Optional[str] = Field(default=None, max_length=500)
    mfa_code: Optional[str] = Field(default=None, max_length=12)


class RootMfaVerifyRequest(BaseModel):
    code: str = Field(min_length=6, max_length=12)


class SecuritySettingsUpdateRequest(BaseModel):
    require_root_mfa: Optional[bool] = None
    require_login_captcha: Optional[bool] = None
    session_timeout_minutes: Optional[int] = Field(default=None, ge=5, le=1440)
    password_min_length: Optional[int] = Field(default=None, ge=8, le=64)
    retention_days: Optional[int] = Field(default=None, ge=30, le=3650)
    reason: Optional[str] = Field(default=None, max_length=500)


class AdminPasswordResetRequest(BaseModel):
    new_password: str = Field(min_length=8, max_length=128)


class BrandingUpdateRequest(BaseModel):
    brand_name: Optional[str] = Field(default=None, max_length=200)
    brand_email: Optional[str] = Field(default=None, max_length=255)
    brand_phone: Optional[str] = Field(default=None, max_length=80)
    brand_footer: Optional[str] = Field(default=None, max_length=400)


class RootOrganizationCreate(BaseModel):
    organization_name: str = Field(min_length=2, max_length=200)
    admin_full_name: str = Field(min_length=2, max_length=200)
    admin_email: EmailStr
    admin_password: str = Field(min_length=8, max_length=128)
    plan_name: str = Field(default="starter", pattern="^(starter|growth|pro|enterprise)$")
    monthly_audit_limit: int = Field(default=500, ge=10, le=1000000)
    monthly_discovery_limit: int = Field(default=1000, ge=10, le=1000000)
    brand_name: Optional[str] = Field(default=None, max_length=200)
    brand_email: Optional[str] = Field(default=None, max_length=255)
    brand_phone: Optional[str] = Field(default=None, max_length=80)
    reason: Optional[str] = Field(default=None, max_length=500)


class RootOrganizationUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    plan_name: Optional[str] = Field(default=None, pattern="^(starter|growth|pro|enterprise)$")
    subscription_status: Optional[str] = Field(
        default=None, pattern="^(active|suspended|trial|cancelled)$"
    )
    monthly_audit_limit: Optional[int] = Field(default=None, ge=10, le=1000000)
    monthly_discovery_limit: Optional[int] = Field(default=None, ge=10, le=1000000)
    brand_name: Optional[str] = Field(default=None, max_length=200)
    brand_email: Optional[str] = Field(default=None, max_length=255)
    brand_phone: Optional[str] = Field(default=None, max_length=80)
    reason: Optional[str] = Field(default=None, max_length=500)


class OrganizationOut(BaseModel):
    id: str
    name: str
    slug: str


class UserOut(BaseModel):
    id: str
    email: str
    full_name: str
    phone: str = ""
    job_title: str = ""
    department: str = ""
    location: str = ""
    bio: str = ""
    is_profile_encoded_in_db: bool = True
    profile_image_url: Optional[str] = None
    can_change_profile_image: bool = False
    role: str
    account_status: str = "ACTIVE"
    is_root_admin: bool = False
    admin_level: Optional[str] = None
    reporting_manager_id: Optional[str] = None
    mfa_enabled: bool = False
    is_active: bool
    is_verified: bool
    organization_id: str
    organization_name: str
    last_login_at: Optional[datetime] = None
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserOut
