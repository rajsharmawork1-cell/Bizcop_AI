import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.captcha import create_captcha_challenge, verify_captcha_challenge
from app.core.config import get_settings
from app.core.deps import CurrentContext, get_current_context
from app.core.profile_crypto import (
    decode_profile_dict,
    decode_value,
    encode_profile_dict,
    encode_value,
)
from app.core.rate_limit import auth_rate_limiter
from app.core.roles import ROLE_DEFINITIONS
from app.core.security import (
    create_access_token,
    create_refresh_token,
    generate_one_time_token,
    hash_password,
    needs_password_reencode,
    validate_password_strength,
    verify_password,
)
from app.core.timezones import build_login_timezone_details, to_ist_datetime
from app.core.totp import verify_totp_code
from app.db.session import get_db
from app.models.auth import (
    AdminHierarchy,
    Organization,
    OrganizationMember,
    ScoringConfig,
    Subscription,
    User,
)
from app.models.security_monitoring import LoginHistory
from app.schemas.auth import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserOut,
    UserProfileUpdate,
    VerifyEmailRequest,
)
from app.services.activity import log_activity
from app.services.admin_governance import (
    extract_request_metadata,
    get_admin_hierarchy_record,
    get_or_create_security_settings,
    has_any_root_admin,
    record_admin_audit_event,
)
from app.services.profile_images import build_profile_image_url
from app.services.security_monitor import create_user_session, record_auth_event

router = APIRouter(prefix="/auth", tags=["Authentication"])

DEFAULT_SCORING_WEIGHTS: dict[str, float] = {
    "no_website": 30.0,
    "http_only": 18.0,
    "invalid_or_expired_ssl": 18.0,
    "unreachable_website": 12.0,
    "missing_contact_page": 10.0,
    "missing_meta_description": 8.0,
    "broken_internal_links": 10.0,
    "poor_performance": 8.0,
    "missing_mobile_viewport": 10.0,
    "inconsistent_contact_info": 10.0,
    "missing_security_headers": 6.0,
}


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "org"


def _to_user_out(
    user: User,
    org: Organization,
    role: str,
    is_root_admin: bool = False,
    admin_level: str | None = None,
) -> UserOut:
    decoded = decode_profile_dict(user.encoded_profile_data, user.full_name)
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=decoded["full_name"],
        phone=decoded["phone"],
        job_title=decoded["job_title"],
        department=decoded["department"],
        location=decoded["location"],
        bio=decoded["bio"],
        is_profile_encoded_in_db=str(user.full_name or "").startswith("enc:"),
        profile_image_url=build_profile_image_url(user.profile_image_path),
        can_change_profile_image=bool(is_root_admin or role in ("admin", "super_admin")),
        role=role,
        account_status=user.account_status or ("ACTIVE" if user.is_active else "BLOCKED"),
        is_active=user.is_active,
        is_verified=user.is_verified,
        is_root_admin=is_root_admin,
        admin_level=admin_level or ("ROOT_ADMIN" if is_root_admin else None),
        reporting_manager_id=user.reporting_manager_id,
        mfa_enabled=bool(user.mfa_enabled),
        organization_id=org.id,
        organization_name=org.name,
        last_login_at=to_ist_datetime(user.last_login_at),
        created_at=to_ist_datetime(user.created_at) or user.created_at,
    )


@router.get("/captcha")
async def get_auth_captcha(db: AsyncSession = Depends(get_db)) -> dict[str, object]:
    """Generate a single-use visual CAPTCHA challenge and report whether CAPTCHA is required."""
    security_cfg = await get_or_create_security_settings(db)
    await db.commit()
    challenge = create_captcha_challenge()
    return {
        "required": bool(getattr(security_cfg, "require_login_captcha", False)),
        **challenge,
    }


async def _enforce_captcha_if_needed(
    db: AsyncSession,
    captcha_id: str | None,
    captcha_answer: str | None,
) -> None:
    security_cfg = await get_or_create_security_settings(db)
    required = bool(getattr(security_cfg, "require_login_captcha", False))
    if required or captcha_id is not None:
        if not verify_captcha_challenge(captcha_id, captcha_answer):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid or expired CAPTCHA verification code.",
            )


@router.get("/registration-status")
async def registration_status(db: AsyncSession = Depends(get_db)) -> dict[str, object]:
    """Expose whether initial Root Admin bootstrap registration is still open."""
    has_root = await has_any_root_admin(db)
    return {
        "public_registration_open": not has_root,
        "root_admin_initialized": has_root,
        "message": (
            "Initial Root Admin setup is open."
            if not has_root
            else "New organization accounts can only be created by the Root Admin via Organization Management."
        ),
    }


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    client_ip = request.client.host if request.client else "unknown"
    auth_rate_limiter.check(f"register:{client_ip}")

    is_initial_root = not await has_any_root_admin(db)
    if not is_initial_root:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="New organization accounts can only be created by the Root Admin via Organization Management.",
        )

    await _enforce_captcha_if_needed(db, payload.captcha_id, payload.captcha_answer)

    email_norm = payload.email.strip().lower()
    existing = await db.execute(select(User).where(User.email == email_norm))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    settings = get_settings()
    base_slug = _slugify(payload.organization_name)
    slug = base_slug
    suffix = 1
    while (
        await db.execute(select(Organization).where(Organization.slug == slug))
    ).scalar_one_or_none() is not None:
        suffix += 1
        slug = f"{base_slug}-{suffix}"

    org = Organization(name=payload.organization_name.strip(), slug=slug)
    db.add(org)
    await db.flush()

    verification_token = generate_one_time_token()
    security_cfg = await get_or_create_security_settings(db)
    try:
        validate_password_strength(payload.password, security_cfg.password_min_length)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    clean_full_name = payload.full_name.strip()
    assigned_admin_level = "ROOT_ADMIN"

    # First user in an organization becomes its admin; first global account is the designated ROOT_ADMIN
    user = User(
        email=email_norm,
        full_name=encode_value(clean_full_name),
        encoded_profile_data=encode_profile_dict({"full_name": clean_full_name}),
        password_hash=hash_password(payload.password),
        role="admin",
        account_status="ACTIVE",
        token_version=1,
        is_active=True,
        is_verified=not settings.REQUIRE_EMAIL_VERIFICATION,
        verification_token=verification_token if settings.REQUIRE_EMAIL_VERIFICATION else None,
        last_login_at=datetime.now(timezone.utc),
    )
    db.add(user)
    await db.flush()

    hierarchy = AdminHierarchy(
        user_id=user.id,
        admin_level=assigned_admin_level,
        created_by=user.id,
        status="ACTIVE",
    )
    db.add(hierarchy)

    membership = OrganizationMember(
        organization_id=org.id,
        user_id=user.id,
        role="admin",
    )
    db.add(membership)
    db.add(Subscription(organization_id=org.id, plan_name="starter", status="active"))
    db.add(ScoringConfig(organization_id=org.id, weights=dict(DEFAULT_SCORING_WEIGHTS)))

    if is_initial_root:
        await record_admin_audit_event(
            db,
            organization_id=org.id,
            actor=user,
            actor_role_label="ROOT_ADMIN",
            target_user=user,
            action_type="ROOT_ADMIN_INITIALIZED",
            new_value={"admin_level": "ROOT_ADMIN", "organization_id": org.id},
            reason="Initial system Root Admin registration",
            metadata=extract_request_metadata(request),
        )

    client_tz = payload.client_timezone or request.headers.get("X-Client-Timezone")
    await log_activity(
        db,
        action="user.register",
        organization_id=org.id,
        user_id=user.id,
        resource_type="user",
        resource_id=user.id,
        ip_address=client_ip,
        details=build_login_timezone_details(client_tz),
    )
    await db.commit()
    await db.refresh(user)
    await db.refresh(org)

    access_token = create_access_token(
        user.id, org.id, "admin", token_version=user.token_version
    )
    refresh_token = create_refresh_token(
        user.id, org.id, token_version=user.token_version
    )
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=_to_user_out(
            user,
            org,
            "admin",
            is_root_admin=is_initial_root,
            admin_level=assigned_admin_level,
        ),
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    client_ip = request.client.host if request.client else "unknown"
    auth_rate_limiter.check(f"login:{client_ip}")
    await _enforce_captcha_if_needed(db, payload.captcha_id, payload.captcha_answer)

    email_norm = payload.email.strip().lower()
    client_tz = payload.client_timezone or request.headers.get("X-Client-Timezone")
    ua = request.headers.get("user-agent")
    res = await db.execute(select(User).where(User.email == email_norm))
    user = res.scalar_one_or_none()

    if user is not None:
        failed_cutoff = datetime.now(timezone.utc) - timedelta(minutes=15)
        failed_count = (
            await db.execute(
                select(func.count(LoginHistory.id)).where(
                    LoginHistory.user_id == user.id,
                    LoginHistory.event_type == "LOGIN_FAILED",
                    LoginHistory.created_at >= failed_cutoff,
                )
            )
        ).scalar_one()
        if int(failed_count or 0) >= 5:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many failed login attempts. Try again after 15 minutes.",
            )

    if user is None or not verify_password(payload.password, user.password_hash):
        await record_auth_event(
            db,
            organization_id=None,
            user_id=user.id if user else None,
            user_name=decode_value(user.full_name) if user else email_norm,
            user_email=email_norm,
            event_type="LOGIN_FAILED",
            status="FAILED",
            failure_reason="Invalid email or password",
            ip_address=client_ip,
            user_agent=ua,
            client_timezone=client_tz,
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if needs_password_reencode(user.password_hash):
        user.password_hash = encode_value(user.password_hash)
    if (user.account_status or "ACTIVE") == "BLOCKED":
        await record_auth_event(
            db,
            organization_id=None,
            user_id=user.id,
            user_name=decode_value(user.full_name),
            user_email=email_norm,
            event_type="LOGIN_FAILED",
            status="FAILED",
            failure_reason="Account blocked",
            ip_address=client_ip,
            user_agent=ua,
            client_timezone=client_tz,
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is blocked by an administrator",
        )
    if not user.is_active or (user.account_status or "ACTIVE") != "ACTIVE":
        await record_auth_event(
            db,
            organization_id=None,
            user_id=user.id,
            user_name=decode_value(user.full_name),
            user_email=email_norm,
            event_type="LOGIN_FAILED",
            status="FAILED",
            failure_reason="Account disabled",
            ip_address=client_ip,
            user_agent=ua,
            client_timezone=client_tz,
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is disabled",
        )

    hierarchy = await get_admin_hierarchy_record(db, user.id)
    is_root = bool(
        hierarchy is not None
        and hierarchy.admin_level == "ROOT_ADMIN"
        and hierarchy.status == "ACTIVE"
    )
    sec_cfg = await get_or_create_security_settings(db)
    if getattr(sec_cfg, "emergency_lockdown", False) and not is_root:
        await record_auth_event(
            db,
            organization_id=None,
            user_id=user.id,
            user_name=decode_value(user.full_name),
            user_email=email_norm,
            event_type="LOGIN_FAILED",
            status="FAILED",
            failure_reason="Emergency Lockdown active",
            ip_address=client_ip,
            user_agent=ua,
            client_timezone=client_tz,
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Emergency Lockdown is active. Only Root Admin recovery access is permitted.",
        )

    if is_root and user.mfa_enabled and user.mfa_secret_encrypted:
        secret = decode_value(user.mfa_secret_encrypted)
        if not payload.mfa_code or not verify_totp_code(secret, payload.mfa_code):
            await record_auth_event(
                db,
                organization_id=None,
                user_id=user.id,
                user_name=decode_value(user.full_name),
                user_email=email_norm,
                event_type="LOGIN_FAILED",
                status="FAILED",
                failure_reason="Invalid MFA code",
                ip_address=client_ip,
                user_agent=ua,
                client_timezone=client_tz,
            )
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Valid 6-digit Root Admin MFA code is required",
            )

    settings = get_settings()
    if settings.REQUIRE_EMAIL_VERIFICATION and not user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email address is not verified",
        )

    mem_res = await db.execute(
        select(OrganizationMember).where(OrganizationMember.user_id == user.id)
    )
    membership = mem_res.scalars().first()
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no organization membership",
        )
    org_res = await db.execute(
        select(Organization).where(Organization.id == membership.organization_id)
    )
    org = org_res.scalar_one()

    now_utc = datetime.now(timezone.utc)
    user.last_login_at = now_utc
    effective_role = user.role if user.role == "super_admin" else membership.role

    await record_auth_event(
        db,
        organization_id=org.id,
        user_id=user.id,
        user_name=decode_value(user.full_name),
        user_email=email_norm,
        event_type="LOGIN_SUCCESS",
        status="SUCCESS",
        ip_address=client_ip,
        user_agent=ua,
        client_timezone=client_tz,
        mfa_verified=bool(is_root and user.mfa_enabled),
    )
    sess = await create_user_session(
        db,
        organization_id=org.id,
        user=user,
        user_name=decode_value(user.full_name),
        user_role=effective_role,
        ip_address=client_ip,
        user_agent=ua,
        ttl_minutes=sec_cfg.session_timeout_minutes if sec_cfg else 60,
    )
    await log_activity(
        db,
        action="user.login",
        organization_id=org.id,
        user_id=user.id,
        resource_type="user",
        resource_id=user.id,
        ip_address=client_ip,
        details=build_login_timezone_details(client_tz, now_utc),
    )
    await db.commit()
    await db.refresh(user)

    access_token = create_access_token(
        user.id,
        org.id,
        effective_role,
        token_version=user.token_version,
        session_id=sess.id,
    )
    refresh_token = create_refresh_token(
        user.id, org.id, token_version=user.token_version
    )
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=_to_user_out(
            user,
            org,
            effective_role,
            is_root_admin=is_root,
            admin_level=hierarchy.admin_level if hierarchy and hierarchy.status == "ACTIVE" else None,
        ),
    )


@router.post("/logout")
async def logout(
    request: Request,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    client_ip = request.client.host if request.client else "unknown"
    client_tz = request.headers.get("X-Client-Timezone")
    await log_activity(
        db,
        action="user.logout",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        ip_address=client_ip,
        details=build_login_timezone_details(client_tz),
    )
    await db.commit()
    return {"message": "Logged out successfully"}


@router.post("/forgot-password")
async def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    client_ip = request.client.host if request.client else "unknown"
    auth_rate_limiter.check(f"forgot:{client_ip}")
    await _enforce_captcha_if_needed(db, payload.captcha_id, payload.captcha_answer)

    res = await db.execute(select(User).where(User.email == payload.email.strip().lower()))
    user = res.scalar_one_or_none()
    if user is not None:
        user.reset_token = generate_one_time_token()
        user.reset_token_expires_at = datetime.now(timezone.utc) + timedelta(hours=1)
        await log_activity(
            db,
            action="user.forgot_password_requested",
            user_id=user.id,
            ip_address=client_ip,
        )
        await db.commit()
    # Always return generic message to prevent email enumeration
    return {
        "message": "If an account exists for that email, a password reset instruction has been issued."
    }


@router.post("/reset-password")
async def reset_password(
    payload: ResetPasswordRequest,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    res = await db.execute(select(User).where(User.reset_token == payload.token))
    user = res.scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if (
        user is None
        or user.reset_token_expires_at is None
        or user.reset_token_expires_at.replace(tzinfo=timezone.utc) < now
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset token",
        )
    security_cfg = await get_or_create_security_settings(db)
    try:
        validate_password_strength(payload.new_password, security_cfg.password_min_length)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    user.password_hash = hash_password(payload.new_password)
    user.reset_token = None
    user.reset_token_expires_at = None
    user.token_version += 1
    await log_activity(db, action="user.password_reset", user_id=user.id)
    await db.commit()
    return {"message": "Password updated successfully"}


@router.post("/change-password")
async def change_own_password(
    payload: ChangePasswordRequest,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    if not verify_password(payload.current_password, ctx.user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )
    if payload.current_password == payload.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be different from your current password.",
        )
    security_cfg = await get_or_create_security_settings(db)
    try:
        validate_password_strength(payload.new_password, security_cfg.password_min_length)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    ctx.user.password_hash = hash_password(payload.new_password)
    await log_activity(
        db,
        action="user.password_changed",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
    )
    await db.commit()
    return {"message": "Password updated and stored securely in encoded format."}


@router.post("/verify-email")
async def verify_email(
    payload: VerifyEmailRequest,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    res = await db.execute(select(User).where(User.verification_token == payload.token))
    user = res.scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid verification token",
        )
    user.is_verified = True
    user.verification_token = None
    await db.commit()
    return {"message": "Email verified successfully"}


@router.get("/roles")
async def list_roles() -> dict[str, dict[str, object]]:
    return ROLE_DEFINITIONS


@router.get("/me", response_model=UserOut)
async def get_me(ctx: CurrentContext = Depends(get_current_context)) -> UserOut:
    return _to_user_out(
        ctx.user,
        ctx.organization,
        ctx.role,
        is_root_admin=ctx.is_root_admin,
        admin_level=ctx.admin_level,
    )


@router.patch("/me", response_model=UserOut)
async def update_me(
    payload: UserProfileUpdate,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    current_profile = decode_profile_dict(ctx.user.encoded_profile_data, ctx.user.full_name)
    changed = False
    for field_name in ("full_name", "phone", "job_title", "department", "location", "bio"):
        val = getattr(payload, field_name)
        if val is not None:
            current_profile[field_name] = val.strip()
            changed = True

    if changed:
        ctx.user.full_name = encode_value(current_profile["full_name"])
        ctx.user.encoded_profile_data = encode_profile_dict(current_profile)
        await log_activity(
            db,
            action="user.profile_updated",
            organization_id=ctx.organization.id,
            user_id=ctx.user.id,
            details={"encoded_at_rest": True},
        )
        await db.commit()
        await db.refresh(ctx.user)
    return _to_user_out(
        ctx.user,
        ctx.organization,
        ctx.role,
        is_root_admin=ctx.is_root_admin,
        admin_level=ctx.admin_level,
    )
