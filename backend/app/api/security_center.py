"""Admin-only Security Analysis & Monitoring Centre API endpoints."""

from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import CurrentContext, require_roles, require_root_admin
from app.core.profile_crypto import decode_value
from app.core.roles import ADMIN_ROLES
from app.core.timezones import to_ist_iso
from app.db.session import get_db
from app.models.auth import (
    AdminHierarchy,
    AdministrativeAuditLog,
    User,
)
from app.models.security_monitoring import (
    ActiveSession,
    ApiHealthLog,
    BackupMonitoringLog,
    LoginHistory,
    SecurityAlert,
    SecurityAlertHistory,
    SecurityEvent,
    SecurityScanHistory,
    VulnerabilityScanResult,
)
from app.services.admin_governance import (
    extract_request_metadata,
    get_or_create_security_settings,
    record_admin_audit_event,
)
from app.services.api_connection_tester import (
    get_api_configuration_summary,
    test_all_api_connections,
)
from app.services.security_monitor import (
    compute_security_health_score,
    create_security_alert,
    record_security_event,
    run_encrypted_backup,
    run_real_security_scan,
)

router = APIRouter(prefix="/admin/security", tags=["Security Analysis"])


def _mask_secret(val: Optional[str]) -> str:
    clean = (val or "").strip()
    if not clean:
        return "Not Configured"
    if len(clean) <= 8:
        return "••••••••"
    return f"{clean[:4]}••••{clean[-4:]}"


class AlertUpdateRequest(BaseModel):
    status: Optional[str] = Field(
        default=None, pattern="^(OPEN|ACKNOWLEDGED|IN_PROGRESS|RESOLVED)$"
    )
    assigned_to_user_id: Optional[str] = None
    assigned_to_name: Optional[str] = None
    investigation_notes: Optional[str] = Field(default=None, max_length=2000)


class LockdownRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


@router.get("/overview")
async def get_security_overview(
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    now_utc = datetime.now(timezone.utc)
    org_filter = None if ctx.is_root_admin else ctx.organization.id

    def _scope(model: Any, col: str = "organization_id"):
        return [getattr(model, col) == org_filter] if org_filter else []

    active_sessions = int(
        (
            await db.execute(
                select(func.count(ActiveSession.id)).where(
                    ActiveSession.is_revoked.is_(False),
                    ActiveSession.expires_at > now_utc,
                    *_scope(ActiveSession),
                )
            )
        ).scalar_one()
        or 0
    )
    failed_logins = int(
        (
            await db.execute(
                select(func.count(LoginHistory.id)).where(
                    LoginHistory.status == "FAILED", *_scope(LoginHistory)
                )
            )
        ).scalar_one()
        or 0
    )
    suspicious_events = int(
        (
            await db.execute(
                select(func.count(SecurityEvent.id)).where(
                    SecurityEvent.severity.in_(["Critical", "High", "Medium"]),
                    *_scope(SecurityEvent),
                )
            )
        ).scalar_one()
        or 0
    )
    mfa_accounts = int(
        (
            await db.execute(select(func.count(User.id)).where(User.mfa_enabled.is_(True)))
        ).scalar_one()
        or 0
    )
    unresolved_alerts = int(
        (
            await db.execute(
                select(func.count(SecurityAlert.id)).where(
                    SecurityAlert.status != "RESOLVED", *_scope(SecurityAlert)
                )
            )
        ).scalar_one()
        or 0
    )
    latest_backup = (
        await db.execute(
            select(BackupMonitoringLog).order_by(BackupMonitoringLog.created_at.desc()).limit(1)
        )
    ).scalar_one_or_none()
    latest_scan = (
        await db.execute(
            select(SecurityScanHistory).order_by(SecurityScanHistory.started_at.desc()).limit(1)
        )
    ).scalar_one_or_none()
    open_vulns = int(
        (
            await db.execute(
                select(func.count(VulnerabilityScanResult.id)).where(
                    VulnerabilityScanResult.status == "OPEN"
                )
            )
        ).scalar_one()
        or 0
    )
    api_summary = get_api_configuration_summary()
    configured_apis = sum(1 for a in api_summary if a.get("configured"))
    health_score = await compute_security_health_score(
        db, organization_id=ctx.organization.id, is_root_admin=ctx.is_root_admin
    )
    cfg = await get_or_create_security_settings(db)

    return {
        "security_health": health_score,
        "kpis": {
            "overall_score": health_score["overall_score"],
            "active_sessions": active_sessions,
            "failed_logins": failed_logins,
            "suspicious_activities": suspicious_events,
            "mfa_enabled_accounts": mfa_accounts,
            "unresolved_alerts": unresolved_alerts,
            "api_configured_count": configured_apis,
            "api_total_count": len(api_summary),
            "backup_status": latest_backup.status if latest_backup else "Not Run Yet",
            "last_backup_at": to_ist_iso(latest_backup.created_at) if latest_backup else None,
            "vulnerable_dependencies": open_vulns,
            "last_security_scan_at": to_ist_iso(latest_scan.started_at) if latest_scan else None,
        },
        "emergency_lockdown": bool(getattr(cfg, "emergency_lockdown", False)),
        "lockdown_reason": getattr(cfg, "lockdown_reason", None),
    }


@router.get("/login-history")
async def get_security_login_history(
    employee: Optional[str] = None,
    status_filter: Optional[str] = None,
    event_type: Optional[str] = None,
    limit: int = 100,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    q = select(LoginHistory).order_by(LoginHistory.created_at.desc()).limit(min(limit, 300))
    if not ctx.is_root_admin:
        q = q.where(LoginHistory.organization_id == ctx.organization.id)
    if status_filter in ("SUCCESS", "FAILED"):
        q = q.where(LoginHistory.status == status_filter)
    if event_type:
        q = q.where(LoginHistory.event_type == event_type)
    if employee and employee.strip():
        term = f"%{employee.strip()}%"
        q = q.where(
            LoginHistory.user_name_snapshot.ilike(term) | LoginHistory.user_email.ilike(term)
        )
    rows = (await db.execute(q)).scalars().all()
    return [
        {
            "id": r.id,
            "user_id": r.user_id,
            "user_name": r.user_name_snapshot,
            "user_email": r.user_email,
            "event_type": r.event_type,
            "status": r.status,
            "failure_reason": r.failure_reason,
            "ip_address": r.ip_address,
            "device_info": r.device_info,
            "browser_info": r.browser_info,
            "login_timezone": r.login_timezone,
            "approx_location": r.approx_location,
            "mfa_verified": r.mfa_verified,
            "created_at": to_ist_iso(r.created_at),
        }
        for r in rows
    ]


@router.get("/sessions")
async def list_active_sessions(
    include_revoked: bool = False,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    q = select(ActiveSession).order_by(ActiveSession.last_activity_at.desc()).limit(200)
    if not ctx.is_root_admin:
        q = q.where(ActiveSession.organization_id == ctx.organization.id)
    if not include_revoked:
        q = q.where(ActiveSession.is_revoked.is_(False))
    rows = (await db.execute(q)).scalars().all()
    return [
        {
            "id": s.id,
            "user_id": s.user_id,
            "user_name": s.user_name_snapshot,
            "user_role": s.user_role,
            "device_info": s.device_info,
            "browser_info": s.browser_info,
            "ip_address": s.ip_address,
            "started_at": to_ist_iso(s.started_at),
            "last_activity_at": to_ist_iso(s.last_activity_at),
            "expires_at": to_ist_iso(s.expires_at),
            "is_revoked": s.is_revoked,
            "revoke_reason": s.revoke_reason,
        }
        for s in rows
    ]


@router.post("/sessions/{session_id}/revoke")
async def revoke_individual_session(
    session_id: str,
    request: Request,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    sess = (
        await db.execute(select(ActiveSession).where(ActiveSession.id == session_id))
    ).scalar_one_or_none()
    if sess is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if not ctx.is_root_admin and sess.organization_id != ctx.organization.id:
        raise HTTPException(status_code=403, detail="Cross-organization access denied")

    target_ah = (
        await db.execute(select(AdminHierarchy).where(AdminHierarchy.user_id == sess.user_id))
    ).scalar_one_or_none()
    if target_ah and target_ah.admin_level == "ROOT_ADMIN" and not ctx.is_root_admin:
        raise HTTPException(status_code=403, detail="Cannot revoke Root Admin session")

    sess.is_revoked = True
    sess.revoked_by = ctx.user.id
    sess.revoked_at = datetime.now(timezone.utc)
    sess.revoke_reason = "Revoked by administrator"
    await record_security_event(
        db,
        organization_id=sess.organization_id,
        user_id=ctx.user.id,
        actor_role="ROOT_ADMIN" if ctx.is_root_admin else ctx.role,
        event_category="session",
        action="SESSION_REVOKED",
        severity="Medium",
        risk_score=30,
        ip_address=request.client.host if request.client else None,
        target_resource=sess.user_name_snapshot,
        evidence={"session_id": sess.id},
    )
    await db.commit()
    return {"message": "Session revoked"}


@router.post("/users/{user_id}/revoke-sessions")
async def revoke_all_user_sessions(
    user_id: str,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    target_ah = (
        await db.execute(select(AdminHierarchy).where(AdminHierarchy.user_id == user_id))
    ).scalar_one_or_none()
    if target_ah and target_ah.admin_level == "ROOT_ADMIN" and not ctx.is_root_admin:
        raise HTTPException(status_code=403, detail="Cannot revoke Root Admin sessions")

    target_user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if target_user is None:
        raise HTTPException(status_code=404, detail="User not found")
    target_user.token_version += 1

    sessions = (
        await db.execute(
            select(ActiveSession).where(
                ActiveSession.user_id == user_id, ActiveSession.is_revoked.is_(False)
            )
        )
    ).scalars().all()
    now_utc = datetime.now(timezone.utc)
    for s in sessions:
        s.is_revoked = True
        s.revoked_by = ctx.user.id
        s.revoked_at = now_utc
        s.revoke_reason = "All user sessions revoked by administrator"
    await db.commit()
    return {"message": f"Revoked {len(sessions)} active session(s)."}


@router.get("/suspicious-activity")
async def list_suspicious_activity(
    severity: Optional[str] = None,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    q = select(SecurityEvent).order_by(SecurityEvent.created_at.desc()).limit(150)
    if not ctx.is_root_admin:
        q = q.where(SecurityEvent.organization_id == ctx.organization.id)
    if severity in ("Critical", "High", "Medium", "Low"):
        q = q.where(SecurityEvent.severity == severity)
    rows = (await db.execute(q)).scalars().all()
    return [
        {
            "id": r.id,
            "actor_role": r.actor_role,
            "event_category": r.event_category,
            "action": r.action,
            "severity": r.severity,
            "risk_score": r.risk_score,
            "ip_address": r.ip_address,
            "target_resource": r.target_resource,
            "evidence": r.evidence,
            "result": r.result,
            "created_at": to_ist_iso(r.created_at),
        }
        for r in rows
    ]


@router.get("/alerts")
async def list_security_alerts(
    status_filter: Optional[str] = None,
    severity: Optional[str] = None,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    q = select(SecurityAlert).order_by(SecurityAlert.created_at.desc()).limit(150)
    if not ctx.is_root_admin:
        q = q.where(SecurityAlert.organization_id == ctx.organization.id)
    if status_filter in ("OPEN", "ACKNOWLEDGED", "IN_PROGRESS", "RESOLVED"):
        q = q.where(SecurityAlert.status == status_filter)
    if severity in ("Critical", "High", "Medium", "Low"):
        q = q.where(SecurityAlert.severity == severity)
    rows = (await db.execute(q)).scalars().all()
    return [
        {
            "id": a.id,
            "alert_type": a.alert_type,
            "severity": a.severity,
            "title": a.title,
            "description": a.description,
            "evidence": a.evidence,
            "status": a.status,
            "assigned_to_name": a.assigned_to_name,
            "investigation_notes": a.investigation_notes,
            "created_at": to_ist_iso(a.created_at),
            "resolved_at": to_ist_iso(a.resolved_at),
        }
        for a in rows
    ]


@router.patch("/alerts/{alert_id}")
async def update_security_alert(
    alert_id: str,
    payload: AlertUpdateRequest,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    alert = (
        await db.execute(select(SecurityAlert).where(SecurityAlert.id == alert_id))
    ).scalar_one_or_none()
    if alert is None:
        raise HTTPException(status_code=404, detail="Security alert not found")
    if not ctx.is_root_admin and alert.organization_id != ctx.organization.id:
        raise HTTPException(status_code=403, detail="Access denied")

    prev_status = alert.status
    if payload.status is not None:
        alert.status = payload.status
        if payload.status == "ACKNOWLEDGED":
            alert.acknowledged_by_user_id = ctx.user.id
        elif payload.status == "RESOLVED":
            alert.resolved_by_user_id = ctx.user.id
            alert.resolved_at = datetime.now(timezone.utc)
    if payload.assigned_to_user_id is not None:
        alert.assigned_to_user_id = payload.assigned_to_user_id
    if payload.assigned_to_name is not None:
        alert.assigned_to_name = payload.assigned_to_name
    if payload.investigation_notes is not None:
        alert.investigation_notes = payload.investigation_notes

    db.add(
        SecurityAlertHistory(
            alert_id=alert.id,
            actor_user_id=ctx.user.id,
            actor_name=decode_value(ctx.user.full_name) or ctx.user.email,
            previous_status=prev_status,
            new_status=alert.status,
            note=payload.investigation_notes,
        )
    )
    await db.commit()
    return {"id": alert.id, "status": alert.status, "investigation_notes": alert.investigation_notes}


@router.get("/api-health")
async def get_api_security_health(
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    settings = get_settings()
    masked_keys = {
        "google_places": _mask_secret(settings.GOOGLE_PLACES_API_KEY),
        "youtube_data": _mask_secret(settings.YOUTUBE_API_KEY),
        "google_cse": _mask_secret(settings.GOOGLE_CSE_API_KEY),
        "meta_ads": _mask_secret(settings.META_AD_LIBRARY_ACCESS_TOKEN),
        "pagespeed": _mask_secret(settings.PAGESPEED_API_KEY),
    }
    summary = get_api_configuration_summary()
    for item in summary:
        item["masked_key"] = masked_keys.get(item["id"], "Not Configured")
    logs = (
        await db.execute(select(ApiHealthLog).order_by(ApiHealthLog.created_at.desc()).limit(30))
    ).scalars().all()
    return {
        "integrations": summary,
        "recent_logs": [
            {
                "id": log_row.id,
                "provider_id": log_row.provider_id,
                "provider_name": log_row.provider_name,
                "status": log_row.status,
                "latency_ms": log_row.latency_ms,
                "error_type": log_row.error_type,
                "error_message": log_row.error_message,
                "created_at": to_ist_iso(log_row.created_at),
            }
            for log_row in logs
        ],
    }


@router.post("/api-health/test")
async def run_api_health_checks(
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    results = await test_all_api_connections()
    for r in results:
        st = r.get("status", "Not Configured")
        err_type = (
            "auth_error"
            if "Permission" in st
            else "quota_error"
            if "Limit" in st
            else "none"
            if st == "Connected"
            else "other"
        )
        db.add(
            ApiHealthLog(
                organization_id=ctx.organization.id,
                provider_id=r["id"],
                provider_name=r["name"],
                status=st,
                latency_ms=r.get("latency_ms"),
                error_type=err_type,
                error_message=r.get("message"),
                checked_by_user_id=ctx.user.id,
            )
        )
    await db.commit()
    return results


@router.get("/database-backups")
async def get_database_and_backups(
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    rows = (
        await db.execute(
            select(BackupMonitoringLog).order_by(BackupMonitoringLog.created_at.desc()).limit(25)
        )
    ).scalars().all()
    return {
        "database_connected": True,
        "encryption": "Fernet AES-128-CBC + HMAC-SHA256",
        "backups": [
            {
                "id": b.id,
                "backup_type": b.backup_type,
                "status": b.status,
                "storage_location": b.storage_location,
                "encrypted": b.encrypted,
                "file_size_bytes": b.file_size_bytes,
                "retention_days": b.retention_days,
                "restoration_tested": b.restoration_tested,
                "last_restoration_test_at": to_ist_iso(b.last_restoration_test_at),
                "error_message": b.error_message,
                "created_at": to_ist_iso(b.created_at),
            }
            for b in rows
        ],
    }


@router.post("/database-backups/run")
async def trigger_encrypted_backup(
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    rec = await run_encrypted_backup(
        db, organization_id=ctx.organization.id, triggered_by_user_id=ctx.user.id
    )
    return {
        "id": rec.id,
        "status": rec.status,
        "encrypted": rec.encrypted,
        "restoration_tested": rec.restoration_tested,
        "file_size_bytes": rec.file_size_bytes,
        "created_at": to_ist_iso(rec.created_at),
    }


@router.get("/vulnerabilities")
async def get_vulnerabilities(
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    scans = (
        await db.execute(
            select(SecurityScanHistory).order_by(SecurityScanHistory.started_at.desc()).limit(10)
        )
    ).scalars().all()
    results = (
        await db.execute(
            select(VulnerabilityScanResult).order_by(VulnerabilityScanResult.created_at.desc()).limit(100)
        )
    ).scalars().all()
    return {
        "scans": [
            {
                "id": s.id,
                "scanner_tool": s.scanner_tool,
                "target": s.target,
                "status": s.status,
                "critical_count": s.critical_count,
                "high_count": s.high_count,
                "medium_count": s.medium_count,
                "low_count": s.low_count,
                "summary": s.summary,
                "started_at": to_ist_iso(s.started_at),
                "completed_at": to_ist_iso(s.completed_at),
            }
            for s in scans
        ],
        "findings": [
            {
                "id": v.id,
                "scanner_tool": v.scanner_tool,
                "severity": v.severity,
                "category": v.category,
                "title": v.title,
                "package_or_target": v.package_or_target,
                "installed_version": v.installed_version,
                "fixed_version": v.fixed_version,
                "description": v.description,
                "remediation": v.remediation,
                "status": v.status,
                "created_at": to_ist_iso(v.created_at),
            }
            for v in results
        ],
    }


@router.post("/vulnerabilities/scan")
async def trigger_security_scan(
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    scan = await run_real_security_scan(
        db, organization_id=ctx.organization.id, triggered_by_user_id=ctx.user.id
    )
    return {
        "id": scan.id,
        "status": scan.status,
        "critical_count": scan.critical_count,
        "high_count": scan.high_count,
        "medium_count": scan.medium_count,
        "low_count": scan.low_count,
        "summary": scan.summary,
        "started_at": to_ist_iso(scan.started_at),
    }


@router.get("/audit-logs")
async def get_append_only_security_audit_logs(
    limit: int = 100,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    q = (
        select(AdministrativeAuditLog)
        .order_by(AdministrativeAuditLog.created_at.desc())
        .limit(min(limit, 300))
    )
    if not ctx.is_root_admin:
        q = q.where(
            AdministrativeAuditLog.organization_id == ctx.organization.id,
            AdministrativeAuditLog.actor_role != "ROOT_ADMIN",
        )
    rows = (await db.execute(q)).scalars().all()
    return [
        {
            "id": r.id,
            "actor_user_id": r.actor_user_id,
            "actor_name": r.actor_name_snapshot,
            "actor_role": r.actor_role,
            "action": r.action_type,
            "target_name": r.target_name_snapshot,
            "previous_value": r.previous_value,
            "new_value": r.new_value,
            "reason": r.reason,
            "created_at": to_ist_iso(r.created_at),
        }
        for r in rows
    ]


@router.post("/lockdown/activate")
async def activate_emergency_lockdown(
    payload: LockdownRequest,
    request: Request,
    ctx: CurrentContext = Depends(require_root_admin()),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    cfg = await get_or_create_security_settings(db)
    cfg.emergency_lockdown = True
    cfg.lockdown_reason = payload.reason.strip()
    cfg.lockdown_activated_by = ctx.user.id
    cfg.lockdown_activated_at = datetime.now(timezone.utc)

    # Revoke all non-Root-Admin active sessions
    root_ids = set(
        (
            await db.execute(
                select(AdminHierarchy.user_id).where(AdminHierarchy.admin_level == "ROOT_ADMIN")
            )
        )
        .scalars()
        .all()
    )
    sessions = (
        await db.execute(select(ActiveSession).where(ActiveSession.is_revoked.is_(False)))
    ).scalars().all()
    revoked_count = 0
    now_utc = datetime.now(timezone.utc)
    for s in sessions:
        if s.user_id not in root_ids:
            s.is_revoked = True
            s.revoked_by = ctx.user.id
            s.revoked_at = now_utc
            s.revoke_reason = f"Emergency Lockdown: {cfg.lockdown_reason}"
            revoked_count += 1

    await create_security_alert(
        db,
        organization_id=ctx.organization.id,
        alert_type="EMERGENCY_LOCKDOWN",
        severity="Critical",
        title="Emergency Lockdown Activated by Root Admin",
        description=cfg.lockdown_reason,
        evidence={"revoked_sessions": revoked_count},
    )
    await record_admin_audit_event(
        db,
        organization_id=ctx.organization.id,
        actor=ctx.user,
        actor_role_label="ROOT_ADMIN",
        target_user=None,
        target_name_fallback="Platform Emergency Lockdown",
        action_type="EMERGENCY_LOCKDOWN_ACTIVATED",
        new_value={"emergency_lockdown": True, "revoked_sessions": revoked_count},
        reason=cfg.lockdown_reason,
        metadata=extract_request_metadata(request),
    )
    await db.commit()
    return {
        "emergency_lockdown": True,
        "revoked_sessions": revoked_count,
        "reason": cfg.lockdown_reason,
    }


@router.post("/lockdown/deactivate")
async def deactivate_emergency_lockdown(
    request: Request,
    ctx: CurrentContext = Depends(require_root_admin()),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    cfg = await get_or_create_security_settings(db)
    cfg.emergency_lockdown = False
    await record_admin_audit_event(
        db,
        organization_id=ctx.organization.id,
        actor=ctx.user,
        actor_role_label="ROOT_ADMIN",
        target_user=None,
        target_name_fallback="Platform Emergency Lockdown",
        action_type="EMERGENCY_LOCKDOWN_DEACTIVATED",
        new_value={"emergency_lockdown": False},
        reason="Deactivated by Root Admin",
        metadata=extract_request_metadata(request),
    )
    await db.commit()
    return {"emergency_lockdown": False}
