"""Root Admin hierarchy, protected authorization guards, and immutable audit trail."""

from typing import Any, Optional

from fastapi import HTTPException, Request, status
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.core.profile_crypto import decode_value
from app.models.auth import (
    AccountStatusHistory,
    AdminHierarchy,
    AdministrativeAuditLog,
    OrganizationMember,
    PlatformSecuritySetting,
    User,
)


class RootAdminProtectionError(ValueError):
    """Raised at the ORM/DB layer if code attempts to violate Root Admin or audit immutability."""


# --- ORM-level immutability & Root Admin DB protections ---


@event.listens_for(Session, "before_flush")
def _enforce_governance_invariants(session: Session, _flush_context: Any, _instances: Any) -> None:
    for obj in session.dirty:
        if isinstance(obj, AdministrativeAuditLog):
            raise RootAdminProtectionError(
                "administrative_audit_logs is append-only and cannot be modified."
            )
    for obj in session.deleted:
        if isinstance(obj, AdministrativeAuditLog):
            raise RootAdminProtectionError(
                "administrative_audit_logs is append-only and cannot be deleted."
            )
        if isinstance(obj, User):
            is_root = session.execute(
                select(AdminHierarchy.id).where(
                    AdminHierarchy.user_id == obj.id,
                    AdminHierarchy.admin_level == "ROOT_ADMIN",
                )
            ).scalar_one_or_none()
            if is_root is not None:
                raise RootAdminProtectionError(
                    "Root Admin user account is protected and cannot be deleted."
                )
        if isinstance(obj, AdminHierarchy) and obj.admin_level == "ROOT_ADMIN":
            raise RootAdminProtectionError("The designated ROOT_ADMIN entry cannot be deleted.")


async def get_admin_hierarchy_record(
    db: AsyncSession, user_id: str
) -> Optional[AdminHierarchy]:
    return (
        await db.execute(select(AdminHierarchy).where(AdminHierarchy.user_id == user_id))
    ).scalar_one_or_none()


async def is_user_root_admin(db: AsyncSession, user_id: str) -> bool:
    ah = await get_admin_hierarchy_record(db, user_id)
    return bool(ah and ah.admin_level == "ROOT_ADMIN" and ah.status == "ACTIVE")


async def has_any_root_admin(db: AsyncSession) -> bool:
    cnt = (
        await db.execute(
            select(func.count(AdminHierarchy.id)).where(
                AdminHierarchy.admin_level == "ROOT_ADMIN"
            )
        )
    ).scalar_one()
    return int(cnt or 0) > 0


def extract_request_metadata(request: Optional[Request]) -> dict[str, Any]:
    if request is None:
        return {}
    return {
        "ip_address": request.client.host if request.client else "unknown",
        "user_agent": request.headers.get("user-agent", "")[:250],
    }


async def record_admin_audit_event(
    db: AsyncSession,
    *,
    organization_id: Optional[str],
    actor: User,
    actor_role_label: str,
    target_user: Optional[User],
    target_name_fallback: str = "Platform",
    action_type: str,
    previous_value: Optional[dict[str, Any]] = None,
    new_value: Optional[dict[str, Any]] = None,
    reason: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> AdministrativeAuditLog:
    actor_name = decode_value(actor.full_name)
    target_name = decode_value(target_user.full_name) if target_user else target_name_fallback
    entry = AdministrativeAuditLog(
        organization_id=organization_id,
        actor_user_id=actor.id,
        actor_name_snapshot=actor_name or actor.email,
        actor_role=actor_role_label,
        target_user_id=target_user.id if target_user else None,
        target_name_snapshot=target_name or (target_user.email if target_user else target_name_fallback),
        action_type=action_type,
        previous_value=previous_value,
        new_value=new_value,
        reason=reason,
        audit_metadata=metadata or {},
    )
    db.add(entry)
    return entry


async def record_account_status_change(
    db: AsyncSession,
    *,
    user_id: str,
    previous_status: str,
    new_status: str,
    changed_by: Optional[str],
    reason: Optional[str] = None,
) -> AccountStatusHistory:
    row = AccountStatusHistory(
        user_id=user_id,
        previous_status=previous_status,
        new_status=new_status,
        changed_by=changed_by,
        reason=reason,
    )
    db.add(row)
    return row


async def get_or_create_security_settings(db: AsyncSession) -> PlatformSecuritySetting:
    row = (await db.execute(select(PlatformSecuritySetting).limit(1))).scalar_one_or_none()
    if row is None:
        row = PlatformSecuritySetting()
        db.add(row)
        await db.flush()
    return row


async def assert_actor_can_manage_target(
    db: AsyncSession,
    *,
    actor_user_id: str,
    actor_is_root: bool,
    target_user: User,
    target_role: str,
    allow_self: bool = False,
) -> Optional[AdminHierarchy]:
    """Enforce Root Admin & Multi-Admin authority boundaries on every admin mutation."""
    target_ah = await get_admin_hierarchy_record(db, target_user.id)
    target_is_root = target_ah is not None and target_ah.admin_level == "ROOT_ADMIN"
    target_is_admin = (
        target_is_root
        or (target_ah is not None and target_ah.admin_level == "ADMIN")
        or target_role in ("admin", "super_admin")
    )

    if target_is_root:
        if not actor_is_root or (actor_user_id != target_user.id) or not allow_self:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Protected Root Admin account cannot be modified, blocked, or deleted.",
            )

    if target_is_admin and not actor_is_root:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the Root Admin can modify, block, or remove Admin accounts.",
        )

    return target_ah


ROLE_RANK: dict[str, int] = {
    "viewer": 1,
    "standard_user": 2,
    "employee": 2,
    "manager": 3,
    "admin": 4,
    "super_admin": 5,
}


def is_in_reporting_chain(
    actor_user_id: str,
    target_user: User,
    users_by_id: dict[str, User],
) -> bool:
    """Return True if actor sits directly or transitively above target in reporting_manager_id chain."""
    if actor_user_id == target_user.id:
        return False
    visited: set[str] = {target_user.id}
    cur_mgr_id = target_user.reporting_manager_id
    for _ in range(25):
        if not cur_mgr_id or cur_mgr_id in visited:
            return False
        if cur_mgr_id == actor_user_id:
            return True
        visited.add(cur_mgr_id)
        mgr = users_by_id.get(cur_mgr_id)
        cur_mgr_id = mgr.reporting_manager_id if mgr is not None else None
    return False


def can_actor_change_profile_image(
    *,
    actor_user_id: str,
    actor_role: str,
    actor_is_root: bool,
    target_user: User,
    target_role: str,
    target_is_root: bool,
    target_admin_level: Optional[str],
    users_by_id: dict[str, User],
) -> bool:
    """Determine if actor (Admin or higher-level reporting manager) can change target's profile image."""
    target_is_admin = (
        target_is_root
        or target_admin_level == "ADMIN"
        or target_role in ("admin", "super_admin")
    )
    if target_is_root:
        return bool(actor_is_root and actor_user_id == target_user.id)
    if target_is_admin:
        return bool(actor_is_root or actor_user_id == target_user.id)

    # Admins and Root Admin can change any non-admin team member's photo
    if actor_is_root or actor_role in ("admin", "super_admin"):
        return True

    # Non-admin users cannot change their own profile photo directly
    if actor_user_id == target_user.id:
        return False

    # Any direct or indirect reporting supervisor (Manager or Lead Employee) can change subordinate photo
    if is_in_reporting_chain(actor_user_id, target_user, users_by_id):
        return True

    # Managers can also update unassigned subordinate profiles (employee/viewer) in the same org
    if (
        actor_role == "manager"
        and ROLE_RANK.get(target_role, 2) < ROLE_RANK["manager"]
        and not target_user.reporting_manager_id
    ):
        return True

    return False


async def assert_actor_can_change_profile_image(
    db: AsyncSession,
    *,
    actor_user_id: str,
    actor_role: str,
    actor_is_root: bool,
    actor_org_id: str,
    target_user_id: str,
) -> tuple[OrganizationMember, User, Optional[AdminHierarchy]]:
    """Load target user & enforce profile-image change permissions (Admin or higher-level manager)."""
    mem_q = select(OrganizationMember).where(OrganizationMember.user_id == target_user_id)
    if not actor_is_root and actor_role != "super_admin":
        mem_q = mem_q.where(OrganizationMember.organization_id == actor_org_id)
    target_member = (await db.execute(mem_q)).scalars().first()
    if target_member is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    target_user = (
        await db.execute(select(User).where(User.id == target_user_id))
    ).scalar_one_or_none()
    if target_user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    org_users = (
        await db.execute(
            select(User)
            .join(OrganizationMember, OrganizationMember.user_id == User.id)
            .where(OrganizationMember.organization_id == target_member.organization_id)
        )
    ).scalars().all()
    users_by_id = {u.id: u for u in org_users}

    target_ah = await get_admin_hierarchy_record(db, target_user.id)
    target_is_root = bool(
        target_ah is not None and target_ah.admin_level == "ROOT_ADMIN" and target_ah.status == "ACTIVE"
    )
    target_admin_level = target_ah.admin_level if target_ah else None
    target_effective_role = (
        target_user.role if target_user.role == "super_admin" else target_member.role
    )

    if not can_actor_change_profile_image(
        actor_user_id=actor_user_id,
        actor_role=actor_role,
        actor_is_root=actor_is_root,
        target_user=target_user,
        target_role=target_effective_role,
        target_is_root=target_is_root,
        target_admin_level=target_admin_level,
        users_by_id=users_by_id,
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an Administrator or a higher-level reporting manager of this user can update their profile image.",
        )

    return target_member, target_user, target_ah
