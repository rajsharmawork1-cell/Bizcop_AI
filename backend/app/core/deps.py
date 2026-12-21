from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_token
from app.db.session import get_db
from app.models.auth import (
    AdminHierarchy,
    Organization,
    OrganizationMember,
    PlatformSecuritySetting,
    User,
)
from app.models.security_monitoring import ActiveSession

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class CurrentContext:
    user: User
    organization: Organization
    role: str
    is_root_admin: bool = False
    admin_level: Optional[str] = None


async def get_current_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> CurrentContext:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    try:
        payload = decode_token(credentials.credentials)
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )

    if payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type",
        )

    user_id = payload.get("sub")
    org_id = payload.get("org_id")
    if not user_id or not org_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed token payload",
        )

    user_res = await db.execute(select(User).where(User.id == user_id))
    user = user_res.scalar_one_or_none()
    if user is None or not user.is_active or getattr(user, "account_status", "ACTIVE") != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account is blocked, inactive, or not found",
        )

    token_ver = int(payload.get("ver", 1))
    if token_ver != int(getattr(user, "token_version", 1)):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has been revoked",
        )

    org_res = await db.execute(select(Organization).where(Organization.id == org_id))
    org = org_res.scalar_one_or_none()
    if org is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Organization not found",
        )

    mem_res = await db.execute(
        select(OrganizationMember).where(
            OrganizationMember.user_id == user.id,
            OrganizationMember.organization_id == org.id,
        )
    )
    membership = mem_res.scalar_one_or_none()
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User does not belong to this organization",
        )

    ah = (
        await db.execute(select(AdminHierarchy).where(AdminHierarchy.user_id == user.id))
    ).scalar_one_or_none()
    is_root = bool(ah is not None and ah.admin_level == "ROOT_ADMIN" and ah.status == "ACTIVE")

    sec_cfg = (await db.execute(select(PlatformSecuritySetting).limit(1))).scalar_one_or_none()
    if sec_cfg and getattr(sec_cfg, "emergency_lockdown", False) and not is_root:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Emergency Lockdown is active. Only Root Admin recovery access is permitted.",
        )

    session_id = payload.get("sid")
    if session_id:
        sess = (
            await db.execute(select(ActiveSession).where(ActiveSession.id == session_id))
        ).scalar_one_or_none()
        now_utc = datetime.now(timezone.utc)
        if sess is None or sess.is_revoked:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session has been revoked",
            )
        exp_dt = sess.expires_at.replace(tzinfo=timezone.utc) if sess.expires_at.tzinfo is None else sess.expires_at
        if exp_dt < now_utc:
            sess.is_revoked = True
            sess.revoked_at = now_utc
            sess.revoke_reason = "Session expired"
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session has expired",
            )
        sess.last_activity_at = now_utc
    admin_level = ah.admin_level if ah and ah.status == "ACTIVE" else None
    is_root_admin = admin_level == "ROOT_ADMIN"

    effective_role = user.role if user.role == "super_admin" else membership.role
    return CurrentContext(
        user=user,
        organization=org,
        role=effective_role,
        is_root_admin=is_root_admin,
        admin_level=admin_level,
    )


def require_root_admin():
    async def _guard(ctx: CurrentContext = Depends(get_current_context)) -> CurrentContext:
        if not ctx.is_root_admin:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This protected action requires Root Admin authority",
            )
        return ctx

    return _guard


def require_roles(*allowed_roles: str):
    async def _guard(ctx: CurrentContext = Depends(get_current_context)) -> CurrentContext:
        if ctx.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires role in {list(allowed_roles)}",
            )
        return ctx

    return _guard
