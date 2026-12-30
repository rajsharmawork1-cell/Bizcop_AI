from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import DEFAULT_SCORING_WEIGHTS, _slugify
from app.core.config import get_settings
from app.core.deps import CurrentContext, get_current_context, require_roles, require_root_admin
from app.core.profile_crypto import (
    decode_profile_dict,
    decode_value,
    encode_profile_dict,
    encode_value,
)
from app.core.roles import (
    ADMIN_ROLES,
    ALL_ROLES,
    MANAGER_AND_ABOVE,
    PERMISSION_CATALOG,
    ROLE_DEFAULT_PERMISSIONS,
    VALID_PERMISSION_KEYS,
    get_effective_permissions,
)
from app.core.security import hash_password, validate_password_strength, verify_password
from app.core.timezones import extract_login_time_fields, to_ist_iso
from app.core.totp import build_otpauth_uri, generate_totp_secret, verify_totp_code
from app.db.session import get_db
from app.models.audit import WebsiteAudit
from app.models.auth import (
    AccountStatusHistory,
    AdminHierarchy,
    AdministrativeAuditLog,
    Organization,
    OrganizationMember,
    ScoringConfig,
    Subscription,
    UsageRecord,
    User,
    UserActivityLog,
)
from app.models.business import Business
from app.schemas.audit import ScoringWeightsUpdate
from app.schemas.auth import (
    AccountBlockRequest,
    AdminPasswordResetRequest,
    AdminUserCreate,
    AdminUserPermissionsUpdate,
    AdminUserUpdate,
    BrandingUpdateRequest,
    RootMfaVerifyRequest,
    RootOrganizationCreate,
    RootOrganizationUpdate,
    RootTransferRequest,
    SecuritySettingsUpdateRequest,
)
from app.services.activity import log_activity
from app.services.admin_governance import (
    assert_actor_can_change_profile_image,
    assert_actor_can_manage_target,
    can_actor_change_profile_image,
    extract_request_metadata,
    get_admin_hierarchy_record,
    get_or_create_security_settings,
    is_in_reporting_chain,
    record_account_status_change,
    record_admin_audit_event,
)
from app.services.api_connection_tester import (
    get_api_configuration_summary,
    test_all_api_connections,
    test_single_api_connection,
)
from app.services.profile_images import (
    build_profile_image_url,
    delete_profile_image_file,
    resolve_profile_image_file,
    save_uploaded_profile_image,
)

router = APIRouter(tags=["Admin & Settings"])


@router.get("/settings/scoring")
async def get_scoring_weights(
    ctx: CurrentContext = Depends(require_roles(*ALL_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(
        select(ScoringConfig).where(ScoringConfig.organization_id == ctx.organization.id)
    )
    cfg = res.scalar_one_or_none()
    weights = cfg.weights if cfg else dict(DEFAULT_SCORING_WEIGHTS)
    return {"organization_id": ctx.organization.id, "weights": weights}


@router.put("/settings/scoring")
async def update_scoring_weights(
    payload: ScoringWeightsUpdate,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    sanitized: dict[str, float] = {}
    for k, v in payload.weights.items():
        if k in DEFAULT_SCORING_WEIGHTS:
            sanitized[k] = max(0.0, min(100.0, float(v)))
    for k, default_val in DEFAULT_SCORING_WEIGHTS.items():
        sanitized.setdefault(k, default_val)

    res = await db.execute(
        select(ScoringConfig).where(ScoringConfig.organization_id == ctx.organization.id)
    )
    cfg = res.scalar_one_or_none()
    if cfg is None:
        cfg = ScoringConfig(organization_id=ctx.organization.id, weights=sanitized)
        db.add(cfg)
    else:
        cfg.weights = sanitized

    await log_activity(
        db,
        action="settings.scoring_updated",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        details={"weights": sanitized},
    )
    await db.commit()
    return {"organization_id": ctx.organization.id, "weights": sanitized}


@router.get("/admin/users")
async def list_users(
    ctx: CurrentContext = Depends(require_roles(*MANAGER_AND_ABOVE)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    query = (
        select(User, OrganizationMember, Organization)
        .join(OrganizationMember, OrganizationMember.user_id == User.id)
        .join(Organization, Organization.id == OrganizationMember.organization_id)
    )
    if not ctx.is_root_admin and ctx.role != "super_admin":
        query = query.where(OrganizationMember.organization_id == ctx.organization.id)

    rows = (await db.execute(query.order_by(User.created_at.desc()))).all()
    ah_rows = (await db.execute(select(AdminHierarchy))).scalars().all()
    ah_by_user = {ah.user_id: ah for ah in ah_rows}

    users_by_id = {u.id: u for u, _, _ in rows}
    items: list[dict[str, Any]] = []
    for user, member, org in rows:
        prof = decode_profile_dict(user.encoded_profile_data, user.full_name)
        ah = ah_by_user.get(user.id)
        admin_level = ah.admin_level if ah else None
        mgr_name: Optional[str] = None
        if user.reporting_manager_id:
            mgr_u = users_by_id.get(user.reporting_manager_id)
            if mgr_u is None:
                mgr_u = (
                    await db.execute(select(User).where(User.id == user.reporting_manager_id))
                ).scalar_one_or_none()
            if mgr_u is not None:
                mgr_name = decode_value(mgr_u.full_name)
        effective_role = user.role if user.role == "super_admin" else member.role
        target_is_root = bool(admin_level == "ROOT_ADMIN" and ah is not None and ah.status == "ACTIVE")
        items.append(
            {
                "id": user.id,
                "email": user.email,
                "full_name": prof["full_name"],
                "phone": prof["phone"],
                "job_title": prof["job_title"],
                "department": prof["department"],
                "location": prof["location"],
                "profile_image_url": build_profile_image_url(user.profile_image_path),
                "can_change_profile_image": can_actor_change_profile_image(
                    actor_user_id=ctx.user.id,
                    actor_role=ctx.role,
                    actor_is_root=ctx.is_root_admin,
                    target_user=user,
                    target_role=effective_role,
                    target_is_root=target_is_root,
                    target_admin_level=admin_level,
                    users_by_id=users_by_id,
                ),
                "role": effective_role,
                "permissions": get_effective_permissions(effective_role, member.permissions),
                "has_custom_permissions": member.permissions is not None,
                "account_status": getattr(user, "account_status", "ACTIVE"),
                "is_root_admin": admin_level == "ROOT_ADMIN" and (ah.status == "ACTIVE"),
                "admin_level": admin_level,
                "reporting_manager_id": user.reporting_manager_id,
                "reporting_manager_name": mgr_name,
                "mfa_enabled": bool(user.mfa_enabled),
                "is_active": user.is_active,
                "is_verified": user.is_verified,
                "organization_id": org.id,
                "organization_name": org.name,
                "last_login_at": to_ist_iso(user.last_login_at),
                "created_at": to_ist_iso(user.created_at),
            }
        )
    return items


@router.post("/admin/users", status_code=status.HTTP_201_CREATED)
async def create_org_user(
    payload: AdminUserCreate,
    request: Request,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if payload.role in ("admin", "super_admin") and not ctx.is_root_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the Root Admin can create additional Admin accounts.",
        )

    sec_cfg = await get_or_create_security_settings(db)
    try:
        validate_password_strength(payload.password, sec_cfg.password_min_length)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    email_norm = payload.email.strip().lower()
    existing = (
        await db.execute(select(User).where(User.email == email_norm))
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists.",
        )

    clean_name = payload.full_name.strip()
    prof_dict = {
        "full_name": clean_name,
        "phone": (payload.phone or "").strip(),
        "job_title": (payload.job_title or "").strip(),
        "department": (payload.department or "").strip(),
        "location": (payload.location or "").strip(),
    }
    user = User(
        email=email_norm,
        full_name=encode_value(clean_name),
        encoded_profile_data=encode_profile_dict(prof_dict),
        password_hash=hash_password(payload.password),
        role=payload.role,
        account_status="ACTIVE",
        token_version=1,
        reporting_manager_id=payload.reporting_manager_id or None,
        is_active=True,
        is_verified=True,
    )
    db.add(user)
    await db.flush()

    db.add(
        OrganizationMember(
            organization_id=ctx.organization.id,
            user_id=user.id,
            role=payload.role,
        )
    )

    admin_level: Optional[str] = None
    if payload.role in ("admin", "super_admin"):
        admin_level = "ADMIN"
        db.add(
            AdminHierarchy(
                user_id=user.id,
                admin_level="ADMIN",
                created_by=ctx.user.id,
                status="ACTIVE",
            )
        )

    await record_account_status_change(
        db,
        user_id=user.id,
        previous_status="NONE",
        new_status="ACTIVE",
        changed_by=ctx.user.id,
        reason="Created by administrator",
    )
    await record_admin_audit_event(
        db,
        organization_id=ctx.organization.id,
        actor=ctx.user,
        actor_role_label="ROOT_ADMIN" if ctx.is_root_admin else ctx.role,
        target_user=user,
        action_type="ADMIN_CREATED" if admin_level else "USER_CREATED",
        new_value={"role": user.role, "admin_level": admin_level, "job_title": prof_dict["job_title"]},
        metadata=extract_request_metadata(request),
    )
    await log_activity(
        db,
        action="admin.user_created",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        resource_type="user",
        resource_id=user.id,
        ip_address=request.client.host if request.client else None,
        details={"email": user.email, "role": user.role, "admin_level": admin_level},
    )
    await db.commit()
    await db.refresh(user)
    return {
        "id": user.id,
        "email": user.email,
        "full_name": clean_name,
        "job_title": prof_dict["job_title"],
        "department": prof_dict["department"],
        "location": prof_dict["location"],
        "profile_image_url": build_profile_image_url(user.profile_image_path),
        "can_change_profile_image": True,
        "role": user.role,
        "account_status": user.account_status,
        "is_root_admin": False,
        "admin_level": admin_level,
        "reporting_manager_id": user.reporting_manager_id,
        "is_active": user.is_active,
        "is_verified": user.is_verified,
        "organization_id": ctx.organization.id,
        "organization_name": ctx.organization.name,
        "created_at": user.created_at,
    }


async def _load_target_member_and_user(
    db: AsyncSession,
    *,
    user_id: str,
    ctx: CurrentContext,
) -> tuple[OrganizationMember, User]:
    mem_query = select(OrganizationMember).where(OrganizationMember.user_id == user_id)
    if not ctx.is_root_admin and ctx.role != "super_admin":
        mem_query = mem_query.where(OrganizationMember.organization_id == ctx.organization.id)
    member = (await db.execute(mem_query)).scalars().first()
    if member is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one()
    return member, user


@router.patch("/admin/users/{user_id}/role")
@router.patch("/admin/users/{user_id}")
async def update_user_role(
    user_id: str,
    payload: AdminUserUpdate,
    request: Request,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    member, user = await _load_target_member_and_user(db, user_id=user_id, ctx=ctx)
    target_ah = await assert_actor_can_manage_target(
        db,
        actor_user_id=ctx.user.id,
        actor_is_root=ctx.is_root_admin,
        target_user=user,
        target_role=member.role,
        allow_self=True,
    )

    prev_profile = decode_profile_dict(user.encoded_profile_data, user.full_name)
    prev_snapshot = {
        "role": member.role,
        "account_status": user.account_status,
        "is_active": user.is_active,
        "full_name": prev_profile["full_name"],
        "job_title": prev_profile["job_title"],
        "department": prev_profile["department"],
        "reporting_manager_id": user.reporting_manager_id,
    }

    action_types: list[str] = []
    if payload.role is not None and payload.role != member.role:
        if payload.role in ("admin", "super_admin") and not ctx.is_root_admin:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the Root Admin can grant Admin privileges",
            )
        if target_ah and target_ah.admin_level == "ROOT_ADMIN":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Root Admin identity cannot be downgraded here",
            )
        member.role = payload.role
        user.role = payload.role
        if payload.role in ("admin", "super_admin") and target_ah is None:
            db.add(
                AdminHierarchy(
                    user_id=user.id,
                    admin_level="ADMIN",
                    created_by=ctx.user.id,
                    status=user.account_status,
                )
            )
        action_types.append("ROLE_CHANGED")

    if payload.is_active is not None:
        if target_ah and target_ah.admin_level == "ROOT_ADMIN" and not payload.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Root Admin account cannot be disabled or blocked",
            )
        prev_st = user.account_status
        new_st = "ACTIVE" if payload.is_active else "BLOCKED"
        user.is_active = payload.is_active
        user.account_status = new_st
        if not payload.is_active:
            user.token_version += 1
        if target_ah is not None:
            target_ah.status = new_st
        if prev_st != new_st:
            await record_account_status_change(
                db,
                user_id=user.id,
                previous_status=prev_st,
                new_status=new_st,
                changed_by=ctx.user.id,
                reason=payload.reason or "Status toggled by administrator",
            )
            action_types.append("USER_UNBLOCKED" if payload.is_active else "USER_BLOCKED")

    prof_changed = False
    for key in ("full_name", "phone", "job_title", "department", "location"):
        val = getattr(payload, key)
        if val is not None:
            prev_profile[key] = val.strip()
            prof_changed = True
    if prof_changed:
        user.full_name = encode_value(prev_profile["full_name"])
        user.encoded_profile_data = encode_profile_dict(prev_profile)
        action_types.append("DESIGNATION_CHANGED")

    if payload.reporting_manager_id is not None:
        mgr_val = payload.reporting_manager_id.strip() or None
        if mgr_val != user.reporting_manager_id:
            user.reporting_manager_id = mgr_val
            action_types.append("REPORTING_MANAGER_CHANGED")

    new_snapshot = {
        "role": member.role,
        "account_status": user.account_status,
        "is_active": user.is_active,
        "full_name": prev_profile["full_name"],
        "job_title": prev_profile["job_title"],
        "department": prev_profile["department"],
        "reporting_manager_id": user.reporting_manager_id,
    }
    for act_type in (action_types or ["USER_UPDATED"]):
        await record_admin_audit_event(
            db,
            organization_id=member.organization_id,
            actor=ctx.user,
            actor_role_label="ROOT_ADMIN" if ctx.is_root_admin else ctx.role,
            target_user=user,
            action_type=act_type,
            previous_value=prev_snapshot,
            new_value=new_snapshot,
            reason=payload.reason,
            metadata=extract_request_metadata(request),
        )
    await log_activity(
        db,
        action="admin.user_updated",
        organization_id=member.organization_id,
        user_id=ctx.user.id,
        resource_type="user",
        resource_id=user.id,
        details={"role": member.role, "account_status": user.account_status},
    )
    await db.commit()
    return {
        "id": user.id,
        "full_name": prev_profile["full_name"],
        "phone": prev_profile["phone"],
        "role": member.role,
        "account_status": user.account_status,
        "is_active": user.is_active,
        "reporting_manager_id": user.reporting_manager_id,
        "job_title": prev_profile["job_title"],
        "department": prev_profile["department"],
        "location": prev_profile["location"],
        "profile_image_url": build_profile_image_url(user.profile_image_path),
    }


@router.post("/admin/users/{user_id}/block")
async def block_user_account(
    user_id: str,
    payload: AccountBlockRequest,
    request: Request,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    member, user = await _load_target_member_and_user(db, user_id=user_id, ctx=ctx)
    target_ah = await assert_actor_can_manage_target(
        db,
        actor_user_id=ctx.user.id,
        actor_is_root=ctx.is_root_admin,
        target_user=user,
        target_role=member.role,
        allow_self=False,
    )
    if user.id == ctx.user.id:
        raise HTTPException(status_code=403, detail="Cannot block your own account")

    prev_status = user.account_status
    user.account_status = "BLOCKED"
    user.is_active = False
    user.token_version += 1
    if target_ah is not None:
        target_ah.status = "BLOCKED"

    await record_account_status_change(
        db,
        user_id=user.id,
        previous_status=prev_status,
        new_status="BLOCKED",
        changed_by=ctx.user.id,
        reason=payload.reason or "Blocked by administrator",
    )
    await record_admin_audit_event(
        db,
        organization_id=member.organization_id,
        actor=ctx.user,
        actor_role_label="ROOT_ADMIN" if ctx.is_root_admin else ctx.role,
        target_user=user,
        action_type="USER_BLOCKED",
        previous_value={"account_status": prev_status, "is_active": True},
        new_value={"account_status": "BLOCKED", "is_active": False, "sessions_revoked": True},
        reason=payload.reason or "Blocked by administrator",
        metadata=extract_request_metadata(request),
    )
    await log_activity(
        db,
        action="admin.user_blocked",
        organization_id=member.organization_id,
        user_id=ctx.user.id,
        resource_type="user",
        resource_id=user.id,
        ip_address=request.client.host if request.client else None,
        details={"reason": payload.reason},
    )
    await db.commit()
    return {"id": user.id, "account_status": user.account_status, "is_active": user.is_active}


@router.post("/admin/users/{user_id}/unblock")
async def unblock_user_account(
    user_id: str,
    payload: AccountBlockRequest,
    request: Request,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    member, user = await _load_target_member_and_user(db, user_id=user_id, ctx=ctx)
    target_ah = await assert_actor_can_manage_target(
        db,
        actor_user_id=ctx.user.id,
        actor_is_root=ctx.is_root_admin,
        target_user=user,
        target_role=member.role,
        allow_self=False,
    )
    prev_status = user.account_status
    user.account_status = "ACTIVE"
    user.is_active = True
    if target_ah is not None:
        target_ah.status = "ACTIVE"

    await record_account_status_change(
        db,
        user_id=user.id,
        previous_status=prev_status,
        new_status="ACTIVE",
        changed_by=ctx.user.id,
        reason=payload.reason or "Unblocked by administrator",
    )
    await record_admin_audit_event(
        db,
        organization_id=member.organization_id,
        actor=ctx.user,
        actor_role_label="ROOT_ADMIN" if ctx.is_root_admin else ctx.role,
        target_user=user,
        action_type="USER_UNBLOCKED",
        previous_value={"account_status": prev_status, "is_active": False},
        new_value={"account_status": "ACTIVE", "is_active": True},
        reason=payload.reason or "Unblocked by administrator",
        metadata=extract_request_metadata(request),
    )
    await log_activity(
        db,
        action="admin.user_unblocked",
        organization_id=member.organization_id,
        user_id=ctx.user.id,
        resource_type="user",
        resource_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return {"id": user.id, "account_status": user.account_status, "is_active": user.is_active}


@router.post("/admin/users/{user_id}/deactivate")
async def deactivate_user_account(
    user_id: str,
    payload: AccountBlockRequest,
    request: Request,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    member, user = await _load_target_member_and_user(db, user_id=user_id, ctx=ctx)
    target_ah = await assert_actor_can_manage_target(
        db,
        actor_user_id=ctx.user.id,
        actor_is_root=ctx.is_root_admin,
        target_user=user,
        target_role=member.role,
        allow_self=False,
    )
    prev_status = user.account_status or ("ACTIVE" if user.is_active else "DEACTIVATED")
    user.account_status = "DEACTIVATED"
    user.is_active = False
    user.token_version += 1
    if target_ah is not None:
        target_ah.status = "DEACTIVATED"

    await record_account_status_change(
        db,
        user_id=user.id,
        previous_status=prev_status,
        new_status="DEACTIVATED",
        changed_by=ctx.user.id,
        reason=payload.reason or "Deactivated by administrator",
    )
    await record_admin_audit_event(
        db,
        organization_id=member.organization_id,
        actor=ctx.user,
        actor_role_label="ROOT_ADMIN" if ctx.is_root_admin else ctx.role,
        target_user=user,
        action_type="USER_DEACTIVATED",
        previous_value={"account_status": prev_status, "is_active": True},
        new_value={"account_status": "DEACTIVATED", "is_active": False},
        reason=payload.reason or "Deactivated by administrator",
        metadata=extract_request_metadata(request),
    )
    await log_activity(
        db,
        action="admin.user_deactivated",
        organization_id=member.organization_id,
        user_id=ctx.user.id,
        resource_type="user",
        resource_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return {"id": user.id, "account_status": user.account_status, "is_active": user.is_active}


@router.post("/admin/users/{user_id}/activate")
async def activate_user_account(
    user_id: str,
    payload: AccountBlockRequest,
    request: Request,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    member, user = await _load_target_member_and_user(db, user_id=user_id, ctx=ctx)
    target_ah = await assert_actor_can_manage_target(
        db,
        actor_user_id=ctx.user.id,
        actor_is_root=ctx.is_root_admin,
        target_user=user,
        target_role=member.role,
        allow_self=False,
    )
    prev_status = user.account_status or ("ACTIVE" if user.is_active else "DEACTIVATED")
    user.account_status = "ACTIVE"
    user.is_active = True
    if target_ah is not None:
        target_ah.status = "ACTIVE"

    await record_account_status_change(
        db,
        user_id=user.id,
        previous_status=prev_status,
        new_status="ACTIVE",
        changed_by=ctx.user.id,
        reason=payload.reason or "Activated by administrator",
    )
    await record_admin_audit_event(
        db,
        organization_id=member.organization_id,
        actor=ctx.user,
        actor_role_label="ROOT_ADMIN" if ctx.is_root_admin else ctx.role,
        target_user=user,
        action_type="USER_ACTIVATED",
        previous_value={"account_status": prev_status, "is_active": False},
        new_value={"account_status": "ACTIVE", "is_active": True},
        reason=payload.reason or "Activated by administrator",
        metadata=extract_request_metadata(request),
    )
    await log_activity(
        db,
        action="admin.user_activated",
        organization_id=member.organization_id,
        user_id=ctx.user.id,
        resource_type="user",
        resource_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return {"id": user.id, "account_status": user.account_status, "is_active": user.is_active}


@router.get("/admin/permissions/catalog")
async def get_permission_catalog(
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
) -> dict[str, Any]:
    return {
        "catalog": PERMISSION_CATALOG,
        "role_defaults": ROLE_DEFAULT_PERMISSIONS,
    }


@router.patch("/admin/users/{user_id}/permissions")
async def update_user_permissions(
    user_id: str,
    payload: AdminUserPermissionsUpdate,
    request: Request,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    member, user = await _load_target_member_and_user(db, user_id=user_id, ctx=ctx)
    await assert_actor_can_manage_target(
        db,
        actor_user_id=ctx.user.id,
        actor_is_root=ctx.is_root_admin,
        target_user=user,
        target_role=member.role,
        allow_self=True,
    )
    effective_role = user.role if user.role == "super_admin" else member.role
    prev_perms = get_effective_permissions(effective_role, member.permissions)

    if payload.permissions is None:
        member.permissions = None
    else:
        invalid = [p for p in payload.permissions if p not in VALID_PERMISSION_KEYS]
        if invalid:
            raise HTTPException(status_code=400, detail=f"Invalid permission key(s): {', '.join(invalid)}")
        member.permissions = sorted(set(payload.permissions))

    new_perms = get_effective_permissions(effective_role, member.permissions)
    await record_admin_audit_event(
        db,
        organization_id=member.organization_id,
        actor=ctx.user,
        actor_role_label="ROOT_ADMIN" if ctx.is_root_admin else ctx.role,
        target_user=user,
        action_type="PERMISSIONS_UPDATED",
        previous_value={"permissions": prev_perms},
        new_value={"permissions": new_perms, "custom": member.permissions is not None},
        reason=payload.reason or "Permissions updated by administrator",
        metadata=extract_request_metadata(request),
    )
    await log_activity(
        db,
        action="admin.permissions_updated",
        organization_id=member.organization_id,
        user_id=ctx.user.id,
        resource_type="user",
        resource_id=user.id,
        details={"permissions": new_perms},
    )
    await db.commit()
    return {
        "id": user.id,
        "role": effective_role,
        "permissions": new_perms,
        "has_custom_permissions": member.permissions is not None,
    }


@router.post("/admin/users/{user_id}/revoke-sessions")
async def revoke_user_sessions(
    user_id: str,
    request: Request,
    ctx: CurrentContext = Depends(require_root_admin()),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    member, user = await _load_target_member_and_user(db, user_id=user_id, ctx=ctx)
    prev_ver = user.token_version
    user.token_version += 1
    await record_admin_audit_event(
        db,
        organization_id=member.organization_id,
        actor=ctx.user,
        actor_role_label="ROOT_ADMIN",
        target_user=user,
        action_type="SESSION_REVOKED",
        previous_value={"token_version": prev_ver},
        new_value={"token_version": user.token_version},
        reason="Active sessions revoked by Root Admin",
        metadata=extract_request_metadata(request),
    )
    await log_activity(
        db,
        action="admin.sessions_revoked",
        organization_id=member.organization_id,
        user_id=ctx.user.id,
        resource_type="user",
        resource_id=user.id,
    )
    await db.commit()
    return {"id": user.id, "token_version": user.token_version, "revoked": True}


@router.delete("/admin/users/{user_id}")
async def delete_user_account(
    user_id: str,
    request: Request,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    member, user = await _load_target_member_and_user(db, user_id=user_id, ctx=ctx)
    target_ah = await assert_actor_can_manage_target(
        db,
        actor_user_id=ctx.user.id,
        actor_is_root=ctx.is_root_admin,
        target_user=user,
        target_role=member.role,
        allow_self=False,
    )
    if user.id == ctx.user.id:
        raise HTTPException(status_code=403, detail="Cannot delete your own account")

    target_is_admin = target_ah is not None and target_ah.admin_level == "ADMIN"
    await record_admin_audit_event(
        db,
        organization_id=member.organization_id,
        actor=ctx.user,
        actor_role_label="ROOT_ADMIN" if ctx.is_root_admin else ctx.role,
        target_user=user,
        action_type="ADMIN_DELETED" if target_is_admin else "USER_DELETED",
        previous_value={"email": user.email, "role": member.role, "status": user.account_status},
        new_value={"deleted": True},
        reason="Deleted according to administrative retention action",
        metadata=extract_request_metadata(request),
    )
    await log_activity(
        db,
        action="admin.user_deleted",
        organization_id=member.organization_id,
        user_id=ctx.user.id,
        resource_type="user",
        resource_id=user.id,
        details={"email": user.email, "role": member.role},
    )
    await db.flush()
    await db.execute(delete(User).where(User.id == user.id))
    await db.commit()
    return {"deleted": True, "user_id": user_id}


@router.post("/admin/users/{user_id}/reset-password")
async def admin_reset_user_password(
    user_id: str,
    payload: AdminPasswordResetRequest,
    request: Request,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    member, user = await _load_target_member_and_user(db, user_id=user_id, ctx=ctx)
    await assert_actor_can_manage_target(
        db,
        actor_user_id=ctx.user.id,
        actor_is_root=ctx.is_root_admin,
        target_user=user,
        target_role=member.role,
        allow_self=False,
    )
    sec_cfg = await get_or_create_security_settings(db)
    try:
        validate_password_strength(payload.new_password, sec_cfg.password_min_length)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    user.password_hash = hash_password(payload.new_password)
    user.token_version += 1
    await record_admin_audit_event(
        db,
        organization_id=member.organization_id,
        actor=ctx.user,
        actor_role_label="ROOT_ADMIN" if ctx.is_root_admin else ctx.role,
        target_user=user,
        action_type="PASSWORD_RESET_INITIATED",
        reason="Administrator password reset",
        metadata=extract_request_metadata(request),
    )
    await log_activity(
        db,
        action="admin.user_password_reset",
        organization_id=member.organization_id,
        user_id=ctx.user.id,
        resource_type="user",
        resource_id=user.id,
    )
    await db.commit()
    return {"message": f"Password updated for {user.email}"}


@router.get("/admin/audit-history")
async def get_admin_audit_history(
    limit: int = 100,
    ctx: CurrentContext = Depends(require_root_admin()),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Protected immutable administrative audit history & account status history (Root Admin ONLY)."""
    audit_rows = list(
        (
            await db.execute(
                select(AdministrativeAuditLog)
                .order_by(AdministrativeAuditLog.created_at.desc())
                .limit(min(limit, 300))
            )
        )
        .scalars()
        .all()
    )
    status_rows = list(
        (
            await db.execute(
                select(AccountStatusHistory)
                .order_by(AccountStatusHistory.created_at.desc())
                .limit(min(limit, 300))
            )
        )
        .scalars()
        .all()
    )
    return {
        "audit_events": [
            {
                "id": r.id,
                "organization_id": r.organization_id,
                "actor_user_id": r.actor_user_id,
                "actor_name": r.actor_name_snapshot,
                "actor_role": r.actor_role,
                "target_user_id": r.target_user_id,
                "target_name": r.target_name_snapshot,
                "action_type": r.action_type,
                "previous_value": r.previous_value,
                "new_value": r.new_value,
                "reason": r.reason,
                "metadata": r.audit_metadata,
                "created_at": to_ist_iso(r.created_at),
            }
            for r in audit_rows
        ],
        "account_status_history": [
            {
                "id": s.id,
                "user_id": s.user_id,
                "previous_status": s.previous_status,
                "new_status": s.new_status,
                "changed_by": s.changed_by,
                "reason": s.reason,
                "created_at": to_ist_iso(s.created_at),
            }
            for s in status_rows
        ],
    }


@router.api_route("/admin/audit-history", methods=["PUT", "PATCH", "DELETE"])
@router.api_route("/admin/audit-history/{event_id}", methods=["PUT", "PATCH", "DELETE"])
async def reject_audit_history_mutation(
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
) -> None:
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Administrative audit history is immutable and cannot be modified or deleted.",
    )


@router.get("/admin/login-history")
async def get_system_login_history(
    limit: int = 100,
    ctx: CurrentContext = Depends(require_root_admin()),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(UserActivityLog)
            .where(UserActivityLog.action.in_(["user.login", "user.logout", "user.register"]))
            .order_by(UserActivityLog.created_at.desc())
            .limit(min(limit, 300))
        )
    ).scalars().all()
    return [
        {
            "id": r.id,
            "user_id": r.user_id,
            "organization_id": r.organization_id,
            "action": r.action,
            "ip_address": r.ip_address,
            **extract_login_time_fields(r.created_at, r.details),
        }
        for r in rows
    ]


@router.get("/admin/team-login-history")
async def get_team_login_history(
    limit: int = 100,
    user_id: Optional[str] = None,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    """
    Admin-accessible login and logout history for their organization's team.
    Additional Admins only see non-Root-Admin/non-protected-Admin team records.
    """
    protected_admin_ids: set[str] = set()
    if not ctx.is_root_admin:
        ah_rows = (await db.execute(select(AdminHierarchy))).scalars().all()
        protected_admin_ids = {a.user_id for a in ah_rows if a.user_id != ctx.user.id}

    q = (
        select(UserActivityLog, User, OrganizationMember)
        .outerjoin(User, User.id == UserActivityLog.user_id)
        .outerjoin(
            OrganizationMember,
            (OrganizationMember.user_id == User.id)
            & (OrganizationMember.organization_id == UserActivityLog.organization_id),
        )
        .where(
            UserActivityLog.organization_id == ctx.organization.id,
            UserActivityLog.action.in_(["user.login", "user.logout", "user.register"]),
        )
        .order_by(UserActivityLog.created_at.desc())
        .limit(min(limit, 300))
    )
    if user_id:
        q = q.where(UserActivityLog.user_id == user_id)

    rows = (await db.execute(q)).all()
    items: list[dict[str, Any]] = []
    for log_row, u_row, m_row in rows:
        if log_row.user_id and log_row.user_id in protected_admin_ids:
            continue
        items.append(
            {
                "id": log_row.id,
                "user_id": log_row.user_id,
                "user_name": decode_value(u_row.full_name) if u_row else "Unknown",
                "user_email": u_row.email if u_row else None,
                "user_role": m_row.role if m_row else (u_row.role if u_row else None),
                "action": log_row.action,
                "ip_address": log_row.ip_address,
                **extract_login_time_fields(log_row.created_at, log_row.details),
            }
        )
    return items


@router.get("/admin/role-changes")
async def get_team_role_changes(
    limit: int = 100,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    """
    Track job role, designation, reporting manager, permission, and status changes
    within the organization. Excludes protected Root Admin/Admin records for additional Admins.
    """
    protected_admin_ids: set[str] = set()
    if not ctx.is_root_admin:
        ah_rows = (await db.execute(select(AdminHierarchy))).scalars().all()
        protected_admin_ids = {a.user_id for a in ah_rows}

    tracked_actions = [
        "ROLE_CHANGED",
        "DESIGNATION_CHANGED",
        "REPORTING_MANAGER_CHANGED",
        "PERMISSIONS_UPDATED",
        "USER_CREATED",
        "USER_BLOCKED",
        "USER_UNBLOCKED",
        "USER_ACTIVATED",
        "USER_DEACTIVATED",
        "PASSWORD_RESET_INITIATED",
    ]
    rows = (
        await db.execute(
            select(AdministrativeAuditLog)
            .where(
                AdministrativeAuditLog.organization_id == ctx.organization.id,
                AdministrativeAuditLog.action_type.in_(tracked_actions),
            )
            .order_by(AdministrativeAuditLog.created_at.desc())
            .limit(min(limit, 300))
        )
    ).scalars().all()

    items: list[dict[str, Any]] = []
    for ev in rows:
        if not ctx.is_root_admin:
            if (ev.target_user_id and ev.target_user_id in protected_admin_ids) or (
                ev.actor_role == "ROOT_ADMIN"
            ):
                continue
        items.append(
            {
                "id": ev.id,
                "actor_name": ev.actor_name_snapshot,
                "actor_role": ev.actor_role,
                "target_user_id": ev.target_user_id,
                "target_name": ev.target_name_snapshot,
                "action_type": ev.action_type,
                "previous_value": ev.previous_value,
                "new_value": ev.new_value,
                "reason": ev.reason,
                "created_at": to_ist_iso(ev.created_at),
            }
        )
    return items


@router.get("/admin/security-settings")
async def get_security_settings(
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    cfg = await get_or_create_security_settings(db)
    await db.commit()
    return {
        "require_root_mfa": cfg.require_root_mfa,
        "require_login_captcha": bool(getattr(cfg, "require_login_captcha", False)),
        "session_timeout_minutes": cfg.session_timeout_minutes,
        "password_min_length": cfg.password_min_length,
        "retention_days": cfg.retention_days,
        "updated_at": cfg.updated_at,
    }


@router.put("/admin/security-settings")
async def update_security_settings(
    payload: SecuritySettingsUpdateRequest,
    request: Request,
    ctx: CurrentContext = Depends(require_root_admin()),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    cfg = await get_or_create_security_settings(db)
    prev = {
        "require_root_mfa": cfg.require_root_mfa,
        "require_login_captcha": bool(getattr(cfg, "require_login_captcha", False)),
        "session_timeout_minutes": cfg.session_timeout_minutes,
        "password_min_length": cfg.password_min_length,
        "retention_days": cfg.retention_days,
    }
    if payload.require_root_mfa is not None:
        cfg.require_root_mfa = payload.require_root_mfa
    if payload.require_login_captcha is not None:
        cfg.require_login_captcha = payload.require_login_captcha
    if payload.session_timeout_minutes is not None:
        cfg.session_timeout_minutes = payload.session_timeout_minutes
    if payload.password_min_length is not None:
        cfg.password_min_length = payload.password_min_length
    if payload.retention_days is not None:
        cfg.retention_days = payload.retention_days
    cfg.updated_by = ctx.user.id

    new_vals = {
        "require_root_mfa": cfg.require_root_mfa,
        "require_login_captcha": bool(getattr(cfg, "require_login_captcha", False)),
        "session_timeout_minutes": cfg.session_timeout_minutes,
        "password_min_length": cfg.password_min_length,
        "retention_days": cfg.retention_days,
    }
    await record_admin_audit_event(
        db,
        organization_id=ctx.organization.id,
        actor=ctx.user,
        actor_role_label="ROOT_ADMIN",
        target_user=None,
        target_name_fallback="Platform Security Settings",
        action_type="SECURITY_SETTINGS_UPDATED",
        previous_value=prev,
        new_value=new_vals,
        reason=payload.reason or "Updated by Root Admin",
        metadata=extract_request_metadata(request),
    )
    await db.commit()
    await db.refresh(cfg)
    return {**new_vals, "updated_at": cfg.updated_at}


@router.post("/admin/root/mfa/setup")
async def setup_root_mfa(
    request: Request,
    ctx: CurrentContext = Depends(require_root_admin()),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    secret = generate_totp_secret()
    ctx.user.mfa_secret_encrypted = encode_value(secret)
    await record_admin_audit_event(
        db,
        organization_id=ctx.organization.id,
        actor=ctx.user,
        actor_role_label="ROOT_ADMIN",
        target_user=ctx.user,
        action_type="ROOT_MFA_SETUP_INITIATED",
        metadata=extract_request_metadata(request),
    )
    await db.commit()
    return {
        "secret": secret,
        "otpauth_uri": build_otpauth_uri(secret, ctx.user.email),
    }


@router.post("/admin/root/mfa/verify")
async def verify_and_enable_root_mfa(
    payload: RootMfaVerifyRequest,
    request: Request,
    ctx: CurrentContext = Depends(require_root_admin()),
    db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    if not ctx.user.mfa_secret_encrypted:
        raise HTTPException(status_code=400, detail="Run MFA setup first")
    secret = decode_value(ctx.user.mfa_secret_encrypted)
    if not verify_totp_code(secret, payload.code):
        raise HTTPException(status_code=400, detail="Invalid 6-digit MFA code")
    ctx.user.mfa_enabled = True
    await record_admin_audit_event(
        db,
        organization_id=ctx.organization.id,
        actor=ctx.user,
        actor_role_label="ROOT_ADMIN",
        target_user=ctx.user,
        action_type="ROOT_MFA_ENABLED",
        metadata=extract_request_metadata(request),
    )
    await db.commit()
    return {"mfa_enabled": True}


@router.post("/admin/root/transfer")
async def transfer_root_admin_ownership(
    payload: RootTransferRequest,
    request: Request,
    ctx: CurrentContext = Depends(require_root_admin()),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if not verify_password(payload.password, ctx.user.password_hash):
        raise HTTPException(status_code=403, detail="Current password verification failed")
    if ctx.user.mfa_enabled and ctx.user.mfa_secret_encrypted:
        secret = decode_value(ctx.user.mfa_secret_encrypted)
        if not payload.mfa_code or not verify_totp_code(secret, payload.mfa_code):
            raise HTTPException(status_code=403, detail="Valid 6-digit MFA code required for ownership transfer")

    if payload.target_user_id == ctx.user.id:
        raise HTTPException(status_code=400, detail="Already the Root Admin")

    target_user = (
        await db.execute(select(User).where(User.id == payload.target_user_id))
    ).scalar_one_or_none()
    if target_user is None or not target_user.is_active or target_user.account_status != "ACTIVE":
        raise HTTPException(status_code=400, detail="Target Admin must be an active user")

    target_ah = await get_admin_hierarchy_record(db, target_user.id)
    if target_ah is None or target_ah.admin_level != "ADMIN":
        raise HTTPException(
            status_code=400,
            detail="Ownership can only be transferred to an active Admin account",
        )

    actor_ah = await get_admin_hierarchy_record(db, ctx.user.id)
    if actor_ah is None:
        raise HTTPException(status_code=500, detail="Root hierarchy record missing")

    actor_ah.admin_level = "ADMIN"
    target_ah.admin_level = "ROOT_ADMIN"

    await record_admin_audit_event(
        db,
        organization_id=ctx.organization.id,
        actor=ctx.user,
        actor_role_label="ROOT_ADMIN",
        target_user=target_user,
        action_type="ROOT_ADMIN_OWNERSHIP_TRANSFERRED",
        previous_value={"root_admin_user_id": ctx.user.id},
        new_value={"root_admin_user_id": target_user.id},
        reason=payload.reason or "Authorized Root Admin transfer",
        metadata=extract_request_metadata(request),
    )
    await db.commit()
    return {"transferred": True, "new_root_admin_id": target_user.id}


@router.get("/admin/usage")
async def get_usage_and_quotas(
    ctx: CurrentContext = Depends(require_roles(*MANAGER_AND_ABOVE)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    period_month = datetime.now(timezone.utc).strftime("%Y-%m")
    sub = (
        await db.execute(
            select(Subscription).where(Subscription.organization_id == ctx.organization.id)
        )
    ).scalar_one_or_none()

    usage_rows = (
        await db.execute(
            select(UsageRecord.metric_name, func.coalesce(func.sum(UsageRecord.quantity), 0))
            .where(
                UsageRecord.organization_id == ctx.organization.id,
                UsageRecord.period_month == period_month,
            )
            .group_by(UsageRecord.metric_name)
        )
    ).all()
    metrics = {name: int(total or 0) for name, total in usage_rows}

    return {
        "period_month": period_month,
        "plan_name": sub.plan_name if sub else "starter",
        "status": sub.status if sub else "active",
        "limits": {
            "monthly_audit_limit": sub.monthly_audit_limit if sub else 500,
            "monthly_discovery_limit": sub.monthly_discovery_limit if sub else 1000,
        },
        "used": {
            "website_audit": metrics.get("website_audit", 0),
            "discovery_search": metrics.get("discovery_search", 0),
            "csv_import": metrics.get("csv_import", 0),
            "ai_report": metrics.get("ai_report", 0),
        },
    }


@router.get("/admin/branding")
async def get_branding(
    ctx: CurrentContext = Depends(require_roles(*ALL_ROLES)),
) -> dict[str, Any]:
    org = ctx.organization
    return {
        "organization_name": org.name,
        "brand_name": org.brand_name or org.name,
        "brand_email": org.brand_email or "",
        "brand_phone": org.brand_phone or "",
        "brand_footer": org.brand_footer or "",
    }


@router.put("/admin/branding")
async def update_branding(
    payload: BrandingUpdateRequest,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    org = (
        await db.execute(select(Organization).where(Organization.id == ctx.organization.id))
    ).scalar_one()
    org.brand_name = (payload.brand_name or "").strip() or None
    org.brand_email = (payload.brand_email or "").strip() or None
    org.brand_phone = (payload.brand_phone or "").strip() or None
    org.brand_footer = (payload.brand_footer or "").strip() or None

    await log_activity(
        db,
        action="admin.branding_updated",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        details={"brand_name": org.brand_name},
    )
    await db.commit()
    await db.refresh(org)
    return {
        "organization_name": org.name,
        "brand_name": org.brand_name or org.name,
        "brand_email": org.brand_email or "",
        "brand_phone": org.brand_phone or "",
        "brand_footer": org.brand_footer or "",
    }


@router.delete("/admin/demo-data")
async def clear_demo_data(
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(
        delete(Business).where(
            Business.organization_id == ctx.organization.id,
            Business.is_demo_data.is_(True),
        )
    )
    deleted_count = int(res.rowcount or 0)
    await log_activity(
        db,
        action="admin.demo_data_cleared",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        details={"deleted_count": deleted_count},
    )
    await db.commit()
    return {"deleted_count": deleted_count}


@router.get("/admin/activity")
async def list_activity_logs(
    action: Optional[str] = None,
    user_id: Optional[str] = None,
    limit: int = 50,
    ctx: CurrentContext = Depends(require_roles(*MANAGER_AND_ABOVE)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    query = select(UserActivityLog)
    if not ctx.is_root_admin and ctx.role != "super_admin":
        query = query.where(UserActivityLog.organization_id == ctx.organization.id)
        # Non-Root Admins and Managers cannot view protected Root Admin administrative audit activity
        root_ids_subq = select(AdminHierarchy.user_id).where(
            AdminHierarchy.admin_level == "ROOT_ADMIN"
        )
        query = query.where(
            ~(
                UserActivityLog.user_id.in_(root_ids_subq)
                & (
                    UserActivityLog.action.like("admin.%")
                    | UserActivityLog.action.like("root.%")
                )
            )
        )
    if action:
        query = query.where(UserActivityLog.action.ilike(f"%{action.strip()}%"))
    if user_id:
        query = query.where(UserActivityLog.user_id == user_id)
    query = query.order_by(UserActivityLog.created_at.desc()).limit(min(limit, 200))
    res = await db.execute(query)
    return [
        {
            "id": row.id,
            "user_id": row.user_id,
            "organization_id": row.organization_id,
            "action": row.action,
            "resource_type": row.resource_type,
            "resource_id": row.resource_id,
            "ip_address": row.ip_address,
            "details": row.details,
            "created_at": to_ist_iso(row.created_at),
        }
        for row in res.scalars().all()
    ]


class BulkDeleteActivityRequest(BaseModel):
    log_ids: list[str] = Field(min_length=1, max_length=200)


@router.post("/admin/activity/bulk-delete")
async def bulk_delete_activity_logs(
    payload: BulkDeleteActivityRequest,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if not ctx.is_root_admin:
        # Ordinary Admins cannot delete administrative/audit activity records
        protected_check = (
            await db.execute(
                select(UserActivityLog.id).where(
                    UserActivityLog.id.in_(payload.log_ids),
                    UserActivityLog.organization_id == ctx.organization.id,
                    (
                        UserActivityLog.action.like("admin.%")
                        | UserActivityLog.action.like("root.%")
                    ),
                )
            )
        ).first()
        if protected_check is not None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only Root Admin may manage administrative activity records",
            )
    stmt = delete(UserActivityLog).where(UserActivityLog.id.in_(payload.log_ids))
    if not ctx.is_root_admin and ctx.role != "super_admin":
        stmt = stmt.where(UserActivityLog.organization_id == ctx.organization.id)
    res = await db.execute(stmt)
    await db.commit()
    return {"deleted_count": int(res.rowcount or 0)}


@router.get("/admin/system-health")
async def get_system_health(
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    settings = get_settings()
    db_ok = True
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False

    biz_count = (
        await db.execute(
            select(func.count(Business.id)).where(Business.organization_id == ctx.organization.id)
        )
    ).scalar_one()
    audit_count = (
        await db.execute(
            select(func.count(WebsiteAudit.id)).where(
                WebsiteAudit.organization_id == ctx.organization.id
            )
        )
    ).scalar_one()
    sub = (
        await db.execute(
            select(Subscription).where(Subscription.organization_id == ctx.organization.id)
        )
    ).scalar_one_or_none()
    usage_total = (
        await db.execute(
            select(func.coalesce(func.sum(UsageRecord.quantity), 0)).where(
                UsageRecord.organization_id == ctx.organization.id
            )
        )
    ).scalar_one()

    return {
        "status": "healthy" if db_ok else "degraded",
        "database_connected": db_ok,
        "app_env": settings.APP_ENV,
        "ai_provider": settings.AI_PROVIDER,
        "playwright_enabled": settings.ENABLE_PLAYWRIGHT_FALLBACK,
        "scanner_user_agent": settings.SCANNER_USER_AGENT,
        "robots_respected": settings.SCANNER_RESPECT_ROBOTS_TXT,
        "organization_businesses": biz_count,
        "organization_audits": audit_count,
        "organization_usage_events": int(usage_total or 0),
        "subscription_plan": sub.plan_name if sub else "starter",
    }


@router.get("/admin/api-connections")
async def list_api_connections(
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
) -> list[dict[str, Any]]:
    """Return configured status and setup docs for all official API integrations (keys are never returned)."""
    return get_api_configuration_summary()


@router.post("/admin/api-connections/test")
async def test_api_connections(
    provider_id: Optional[str] = None,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    """Run live connection verification against configured external API providers."""
    if provider_id:
        res = [await test_single_api_connection(provider_id)]
    else:
        res = await test_all_api_connections()
    await log_activity(
        db,
        action="admin.api_connections_tested",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        details={
            "provider_id": provider_id or "all",
            "statuses": {item["id"]: item["status"] for item in res},
        },
    )
    await db.commit()
    return res


@router.get("/profile-images/{filename}")
async def serve_profile_image(filename: str) -> FileResponse:
    """Serve a validated, EXIF-stripped user profile image safely."""
    file_path = resolve_profile_image_file(filename)
    if file_path is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Profile image not found")
    ext = file_path.suffix.lower()
    media_type = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }.get(ext, "application/octet-stream")
    return FileResponse(
        path=file_path,
        media_type=media_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "public, max-age=300",
        },
    )


@router.get("/users/team-profiles")
async def list_team_profiles_for_supervisor(
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    """Return profile summaries for users overseen by the current Admin, Manager, or Reporting Supervisor."""
    query = (
        select(User, OrganizationMember, Organization)
        .join(OrganizationMember, OrganizationMember.user_id == User.id)
        .join(Organization, Organization.id == OrganizationMember.organization_id)
        .where(OrganizationMember.organization_id == ctx.organization.id)
    )
    rows = (await db.execute(query.order_by(User.created_at.desc()))).all()
    ah_rows = (await db.execute(select(AdminHierarchy))).scalars().all()
    ah_by_user = {ah.user_id: ah for ah in ah_rows}
    users_by_id = {u.id: u for u, _, _ in rows}

    is_admin_or_mgr = ctx.is_root_admin or ctx.role in ("super_admin", "admin", "manager")
    results: list[dict[str, Any]] = []
    for target_user, member, org in rows:
        effective_role = target_user.role if target_user.role == "super_admin" else member.role
        ah = ah_by_user.get(target_user.id)
        admin_level = ah.admin_level if ah else None
        target_is_root = bool(admin_level == "ROOT_ADMIN" and ah is not None and ah.status == "ACTIVE")
        can_edit = can_actor_change_profile_image(
            actor_user_id=ctx.user.id,
            actor_role=ctx.role,
            actor_is_root=ctx.is_root_admin,
            target_user=target_user,
            target_role=effective_role,
            target_is_root=target_is_root,
            target_admin_level=admin_level,
            users_by_id=users_by_id,
        )
        is_subordinate = is_in_reporting_chain(ctx.user.id, target_user, users_by_id)
        if not is_admin_or_mgr and not is_subordinate and target_user.id != ctx.user.id:
            continue
        prof = decode_profile_dict(target_user.encoded_profile_data, target_user.full_name)
        results.append(
            {
                "id": target_user.id,
                "email": target_user.email,
                "full_name": prof["full_name"],
                "job_title": prof["job_title"],
                "department": prof["department"],
                "location": prof["location"],
                "role": effective_role,
                "is_root_admin": target_is_root,
                "admin_level": admin_level,
                "reporting_manager_id": target_user.reporting_manager_id,
                "organization_name": org.name,
                "profile_image_url": build_profile_image_url(target_user.profile_image_path),
                "can_change_profile_image": can_edit,
            }
        )
    return results


@router.post("/users/{user_id}/profile-image")
async def upload_user_profile_image(
    user_id: str,
    request: Request,
    file: UploadFile = File(...),
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Upload/replace a user's profile image (permitted for Admins and the user's higher-level manager)."""
    target_member, target_user, _ = await assert_actor_can_change_profile_image(
        db,
        actor_user_id=ctx.user.id,
        actor_role=ctx.role,
        actor_is_root=ctx.is_root_admin,
        actor_org_id=ctx.organization.id,
        target_user_id=user_id,
    )

    raw_bytes = await file.read()
    new_filename = save_uploaded_profile_image(
        user_id=target_user.id,
        raw_bytes=raw_bytes,
        content_type=file.content_type,
    )
    old_filename = target_user.profile_image_path
    target_user.profile_image_path = new_filename

    await record_admin_audit_event(
        db,
        organization_id=target_member.organization_id,
        actor=ctx.user,
        actor_role_label="ROOT_ADMIN" if ctx.is_root_admin else ctx.role,
        target_user=target_user,
        action_type="PROFILE_IMAGE_UPDATED",
        previous_value={"had_image": bool(old_filename)},
        new_value={"has_image": True, "filename": new_filename},
        metadata=extract_request_metadata(request),
    )
    await log_activity(
        db,
        action="user.profile_image_updated",
        organization_id=target_member.organization_id,
        user_id=ctx.user.id,
        resource_type="user",
        resource_id=target_user.id,
        ip_address=request.client.host if request.client else None,
        details={"target_user_id": target_user.id},
    )
    await db.commit()
    if old_filename and old_filename != new_filename:
        delete_profile_image_file(old_filename)

    prof = decode_profile_dict(target_user.encoded_profile_data, target_user.full_name)
    return {
        "id": target_user.id,
        "full_name": prof["full_name"],
        "profile_image_url": build_profile_image_url(target_user.profile_image_path),
        "can_change_profile_image": True,
    }


@router.delete("/users/{user_id}/profile-image")
async def delete_user_profile_image(
    user_id: str,
    request: Request,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Remove a user's profile image (permitted for Admins and the user's higher-level manager)."""
    target_member, target_user, _ = await assert_actor_can_change_profile_image(
        db,
        actor_user_id=ctx.user.id,
        actor_role=ctx.role,
        actor_is_root=ctx.is_root_admin,
        actor_org_id=ctx.organization.id,
        target_user_id=user_id,
    )

    old_filename = target_user.profile_image_path
    target_user.profile_image_path = None
    await record_admin_audit_event(
        db,
        organization_id=target_member.organization_id,
        actor=ctx.user,
        actor_role_label="ROOT_ADMIN" if ctx.is_root_admin else ctx.role,
        target_user=target_user,
        action_type="PROFILE_IMAGE_REMOVED",
        previous_value={"had_image": bool(old_filename)},
        new_value={"has_image": False},
        metadata=extract_request_metadata(request),
    )
    await log_activity(
        db,
        action="user.profile_image_removed",
        organization_id=target_member.organization_id,
        user_id=ctx.user.id,
        resource_type="user",
        resource_id=target_user.id,
        ip_address=request.client.host if request.client else None,
        details={"target_user_id": target_user.id},
    )
    await db.commit()
    if old_filename:
        delete_profile_image_file(old_filename)

    return {"id": target_user.id, "profile_image_url": None}


# ---------------------------------------------------------------------------
# Root Admin Exclusive Organization Management
# ---------------------------------------------------------------------------


@router.get("/admin/organizations")
async def list_organizations_for_root_admin(
    ctx: CurrentContext = Depends(require_root_admin()),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    """List all organizations with subscription, member counts, business counts, and primary admins (Root Admin only)."""
    orgs = (await db.execute(select(Organization).order_by(Organization.created_at.desc()))).scalars().all()
    subs = {
        s.organization_id: s
        for s in (await db.execute(select(Subscription))).scalars().all()
    }
    member_rows = (
        await db.execute(
            select(OrganizationMember, User)
            .join(User, User.id == OrganizationMember.user_id)
        )
    ).all()
    biz_counts = {
        org_id: int(cnt or 0)
        for org_id, cnt in (
            await db.execute(
                select(Business.organization_id, func.count(Business.id)).group_by(
                    Business.organization_id
                )
            )
        ).all()
    }
    root_org_ids: set[str] = set()
    ah_rows = (
        await db.execute(
            select(AdminHierarchy.user_id).where(
                AdminHierarchy.admin_level == "ROOT_ADMIN",
                AdminHierarchy.status == "ACTIVE",
            )
        )
    ).scalars().all()
    root_user_ids = set(ah_rows)

    members_by_org: dict[str, list[tuple[OrganizationMember, User]]] = {}
    for mem, usr in member_rows:
        members_by_org.setdefault(mem.organization_id, []).append((mem, usr))
        if usr.id in root_user_ids:
            root_org_ids.add(mem.organization_id)

    items: list[dict[str, Any]] = []
    for org in orgs:
        sub = subs.get(org.id)
        org_mems = members_by_org.get(org.id, [])
        admins = [
            {
                "id": usr.id,
                "email": usr.email,
                "full_name": decode_value(usr.full_name),
                "is_root_admin": usr.id in root_user_ids,
            }
            for mem, usr in org_mems
            if mem.role in ("admin", "super_admin")
        ]
        items.append(
            {
                "id": org.id,
                "name": org.name,
                "slug": org.slug,
                "brand_name": org.brand_name,
                "brand_email": org.brand_email,
                "brand_phone": org.brand_phone,
                "plan_name": sub.plan_name if sub else "starter",
                "subscription_status": sub.status if sub else "active",
                "monthly_audit_limit": sub.monthly_audit_limit if sub else 500,
                "monthly_discovery_limit": sub.monthly_discovery_limit if sub else 1000,
                "member_count": len(org_mems),
                "business_count": biz_counts.get(org.id, 0),
                "admins": admins,
                "is_root_organization": org.id in root_org_ids,
                "created_at": org.created_at,
            }
        )
    return items


@router.post("/admin/organizations", status_code=status.HTTP_201_CREATED)
async def create_organization_by_root_admin(
    payload: RootOrganizationCreate,
    request: Request,
    ctx: CurrentContext = Depends(require_root_admin()),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Create a new tenant organization account and its initial Admin user (Root Admin only)."""
    sec_cfg = await get_or_create_security_settings(db)
    try:
        validate_password_strength(payload.admin_password, sec_cfg.password_min_length)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    admin_email_norm = payload.admin_email.strip().lower()
    existing_user = (
        await db.execute(select(User).where(User.email == admin_email_norm))
    ).scalar_one_or_none()
    if existing_user is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this admin email already exists.",
        )

    org_name_clean = payload.organization_name.strip()
    base_slug = _slugify(org_name_clean)
    slug = base_slug
    suffix = 1
    while (
        await db.execute(select(Organization).where(Organization.slug == slug))
    ).scalar_one_or_none() is not None:
        suffix += 1
        slug = f"{base_slug}-{suffix}"

    org = Organization(
        name=org_name_clean,
        slug=slug,
        brand_name=(payload.brand_name or org_name_clean).strip(),
        brand_email=(payload.brand_email or admin_email_norm).strip(),
        brand_phone=(payload.brand_phone or "").strip() or None,
    )
    db.add(org)
    await db.flush()

    clean_admin_name = payload.admin_full_name.strip()
    admin_user = User(
        email=admin_email_norm,
        full_name=encode_value(clean_admin_name),
        encoded_profile_data=encode_profile_dict(
            {"full_name": clean_admin_name, "job_title": "Organization Admin"}
        ),
        password_hash=hash_password(payload.admin_password),
        role="admin",
        account_status="ACTIVE",
        token_version=1,
        is_active=True,
        is_verified=True,
    )
    db.add(admin_user)
    await db.flush()

    db.add(
        OrganizationMember(
            organization_id=org.id,
            user_id=admin_user.id,
            role="admin",
        )
    )
    db.add(
        AdminHierarchy(
            user_id=admin_user.id,
            admin_level="ADMIN",
            created_by=ctx.user.id,
            status="ACTIVE",
        )
    )
    db.add(
        Subscription(
            organization_id=org.id,
            plan_name=payload.plan_name,
            status="active",
            monthly_audit_limit=payload.monthly_audit_limit,
            monthly_discovery_limit=payload.monthly_discovery_limit,
        )
    )
    db.add(ScoringConfig(organization_id=org.id, weights=dict(DEFAULT_SCORING_WEIGHTS)))

    await record_account_status_change(
        db,
        user_id=admin_user.id,
        previous_status="NONE",
        new_status="ACTIVE",
        changed_by=ctx.user.id,
        reason=payload.reason or f"Provisioned as Admin of organization {org.name}",
    )
    await record_admin_audit_event(
        db,
        organization_id=org.id,
        actor=ctx.user,
        actor_role_label="ROOT_ADMIN",
        target_user=admin_user,
        target_name_fallback=org.name,
        action_type="ORGANIZATION_CREATED",
        new_value={
            "organization_id": org.id,
            "organization_name": org.name,
            "slug": org.slug,
            "plan_name": payload.plan_name,
            "admin_email": admin_user.email,
        },
        reason=payload.reason or "Root Admin created new organization account",
        metadata=extract_request_metadata(request),
    )
    await log_activity(
        db,
        action="root.organization_created",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        resource_type="organization",
        resource_id=org.id,
        ip_address=request.client.host if request.client else None,
        details={"organization_name": org.name, "admin_email": admin_user.email},
    )
    await db.commit()
    await db.refresh(org)
    await db.refresh(admin_user)

    return {
        "organization": {
            "id": org.id,
            "name": org.name,
            "slug": org.slug,
            "brand_name": org.brand_name,
            "brand_email": org.brand_email,
            "brand_phone": org.brand_phone,
            "plan_name": payload.plan_name,
            "subscription_status": "active",
            "monthly_audit_limit": payload.monthly_audit_limit,
            "monthly_discovery_limit": payload.monthly_discovery_limit,
            "member_count": 1,
            "business_count": 0,
            "is_root_organization": False,
            "created_at": org.created_at,
        },
        "admin_user": {
            "id": admin_user.id,
            "email": admin_user.email,
            "full_name": clean_admin_name,
            "role": "admin",
            "admin_level": "ADMIN",
            "organization_id": org.id,
        },
    }


@router.patch("/admin/organizations/{org_id}")
async def update_organization_by_root_admin(
    org_id: str,
    payload: RootOrganizationUpdate,
    request: Request,
    ctx: CurrentContext = Depends(require_root_admin()),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Update organization metadata, branding, and subscription quotas (Root Admin only)."""
    org = (await db.execute(select(Organization).where(Organization.id == org_id))).scalar_one_or_none()
    if org is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")

    sub = (
        await db.execute(select(Subscription).where(Subscription.organization_id == org.id))
    ).scalar_one_or_none()
    if sub is None:
        sub = Subscription(organization_id=org.id)
        db.add(sub)
        await db.flush()

    prev = {
        "name": org.name,
        "plan_name": sub.plan_name,
        "status": sub.status,
        "monthly_audit_limit": sub.monthly_audit_limit,
        "monthly_discovery_limit": sub.monthly_discovery_limit,
    }

    if payload.name is not None:
        org.name = payload.name.strip()
    if payload.brand_name is not None:
        org.brand_name = payload.brand_name.strip() or None
    if payload.brand_email is not None:
        org.brand_email = payload.brand_email.strip() or None
    if payload.brand_phone is not None:
        org.brand_phone = payload.brand_phone.strip() or None
    if payload.plan_name is not None:
        sub.plan_name = payload.plan_name
    if payload.subscription_status is not None:
        sub.status = payload.subscription_status
    if payload.monthly_audit_limit is not None:
        sub.monthly_audit_limit = payload.monthly_audit_limit
    if payload.monthly_discovery_limit is not None:
        sub.monthly_discovery_limit = payload.monthly_discovery_limit

    await record_admin_audit_event(
        db,
        organization_id=org.id,
        actor=ctx.user,
        actor_role_label="ROOT_ADMIN",
        target_user=None,
        target_name_fallback=org.name,
        action_type="ORGANIZATION_UPDATED",
        previous_value=prev,
        new_value={
            "name": org.name,
            "plan_name": sub.plan_name,
            "status": sub.status,
            "monthly_audit_limit": sub.monthly_audit_limit,
            "monthly_discovery_limit": sub.monthly_discovery_limit,
        },
        reason=payload.reason or "Root Admin updated organization settings",
        metadata=extract_request_metadata(request),
    )
    await db.commit()
    return {
        "id": org.id,
        "name": org.name,
        "slug": org.slug,
        "brand_name": org.brand_name,
        "brand_email": org.brand_email,
        "brand_phone": org.brand_phone,
        "plan_name": sub.plan_name,
        "subscription_status": sub.status,
        "monthly_audit_limit": sub.monthly_audit_limit,
        "monthly_discovery_limit": sub.monthly_discovery_limit,
    }


@router.delete("/admin/organizations/{org_id}")
async def delete_organization_by_root_admin(
    org_id: str,
    request: Request,
    ctx: CurrentContext = Depends(require_root_admin()),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Delete a secondary tenant organization account (Root Admin only; primary Root org protected)."""
    org = (await db.execute(select(Organization).where(Organization.id == org_id))).scalar_one_or_none()
    if org is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")

    has_root_member = (
        await db.execute(
            select(OrganizationMember.id)
            .join(AdminHierarchy, AdminHierarchy.user_id == OrganizationMember.user_id)
            .where(
                OrganizationMember.organization_id == org.id,
                AdminHierarchy.admin_level == "ROOT_ADMIN",
            )
        )
    ).scalar_one_or_none()
    if has_root_member is not None or org.id == ctx.organization.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The primary Root Admin organization is protected and cannot be deleted.",
        )

    org_name = org.name
    member_user_ids = (
        await db.execute(
            select(OrganizationMember.user_id).where(OrganizationMember.organization_id == org.id)
        )
    ).scalars().all()
    await db.delete(org)
    await db.flush()
    if member_user_ids:
        remaining_ids = set(
            (
                await db.execute(
                    select(OrganizationMember.user_id).where(
                        OrganizationMember.user_id.in_(member_user_ids)
                    )
                )
            )
            .scalars()
            .all()
        )
        orphan_ids = [uid for uid in member_user_ids if uid not in remaining_ids]
        if orphan_ids:
            await db.execute(delete(AdminHierarchy).where(AdminHierarchy.user_id.in_(orphan_ids)))
            await db.execute(delete(User).where(User.id.in_(orphan_ids)))

    await record_admin_audit_event(
        db,
        organization_id=ctx.organization.id,
        actor=ctx.user,
        actor_role_label="ROOT_ADMIN",
        target_user=None,
        target_name_fallback=org_name,
        action_type="ORGANIZATION_DELETED",
        previous_value={"organization_id": org_id, "organization_name": org_name},
        reason="Deleted by Root Admin from Organization Management",
        metadata=extract_request_metadata(request),
    )
    await db.commit()
    return {"message": f"Organization '{org_name}' deleted."}


def _mask_api_key(val: Optional[str]) -> str:
    if not val:
        return ""
    s = val.strip()
    if len(s) <= 8:
        return "****"
    return f"{s[:4]}****{s[-4:]}"


class AdminApiKeysUpdate(BaseModel):
    GOOGLE_PLACES_API_KEY: Optional[str] = None
    YOUTUBE_API_KEY: Optional[str] = None
    GOOGLE_CSE_API_KEY: Optional[str] = None
    GOOGLE_CSE_CX: Optional[str] = None
    META_AD_LIBRARY_ACCESS_TOKEN: Optional[str] = None
    PAGESPEED_API_KEY: Optional[str] = None
    JOBICY_API_KEY: Optional[str] = None
    USAJOBS_API_KEY: Optional[str] = None
    USAJOBS_HOST_HEADER: Optional[str] = None
    REED_PUBLIC_KEY: Optional[str] = None


@router.get("/admin/api-keys")
async def get_admin_api_keys(
    ctx: CurrentContext = Depends(require_root_admin()),
) -> dict[str, Any]:
    from app.core.config import get_settings

    settings = get_settings()
    keys = [
        "GOOGLE_PLACES_API_KEY",
        "YOUTUBE_API_KEY",
        "GOOGLE_CSE_API_KEY",
        "GOOGLE_CSE_CX",
        "META_AD_LIBRARY_ACCESS_TOKEN",
        "PAGESPEED_API_KEY",
        "JOBICY_API_KEY",
        "USAJOBS_API_KEY",
        "USAJOBS_HOST_HEADER",
        "REED_PUBLIC_KEY",
    ]
    return {
        "keys": {
            k: {
                "configured": bool(getattr(settings, k, None)),
                "masked": _mask_api_key(getattr(settings, k, None)),
            }
            for k in keys
        }
    }


@router.put("/admin/api-keys")
async def update_admin_api_keys(
    payload: AdminApiKeysUpdate,
    request: Request,
    ctx: CurrentContext = Depends(require_root_admin()),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    from pathlib import Path

    from app.core.config import get_settings

    settings = get_settings()
    updates = {
        k: v.strip()
        for k, v in payload.model_dump().items()
        if isinstance(v, str) and v.strip()
    }
    if not updates:
        raise HTTPException(status_code=400, detail="No API keys provided to update.")

    for k, v in updates.items():
        setattr(settings, k, v)

    env_path = Path(__file__).resolve().parents[2] / ".env"
    existing_lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    new_lines: list[str] = []
    seen: set[str] = set()
    for line in existing_lines:
        stripped = line.strip()
        if "=" in stripped and not stripped.startswith("#"):
            key_name = stripped.split("=", 1)[0].strip()
            if key_name in updates:
                new_lines.append(f'{key_name}="{updates[key_name]}"')
                seen.add(key_name)
                continue
        new_lines.append(line)
    for k, v in updates.items():
        if k not in seen:
            new_lines.append(f'{k}="{v}"')
    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    await record_admin_audit_event(
        db,
        organization_id=ctx.organization.id,
        actor=ctx.user,
        actor_role_label=ctx.role.upper(),
        target_user=None,
        target_name_fallback="System API Keys",
        action_type="API_KEYS_UPDATED",
        new_value={"updated_keys": list(updates.keys())},
        reason="Updated from Admin API Keys panel",
        metadata=extract_request_metadata(request),
    )
    await db.commit()
    return {"message": "API keys updated and applied.", "updated": list(updates.keys())}
