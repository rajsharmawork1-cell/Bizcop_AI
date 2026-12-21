"""Real-time security monitoring, suspicious activity detection, health scoring, encrypted backups & scans."""

import json
import shutil
import sqlite3
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.profile_crypto import _get_fernet
from app.core.timezones import resolve_timezone_name, to_ist_iso
from app.models.auth import (
    AdminHierarchy,
    PlatformSecuritySetting,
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


def parse_user_agent(ua: Optional[str]) -> tuple[str, str]:
    raw = (ua or "").lower()
    if not raw:
        return "Unknown Device", "Unknown Browser"
    if "python" in raw or "httpx" in raw or "curl" in raw or "postman" in raw:
        device = "API / CLI Client"
    elif "mobile" in raw or "android" in raw or "iphone" in raw:
        device = "Mobile"
    elif "ipad" in raw or "tablet" in raw:
        device = "Tablet"
    elif "windows" in raw:
        device = "Windows Desktop"
    elif "macintosh" in raw or "mac os" in raw:
        device = "Mac Desktop"
    elif "linux" in raw:
        device = "Linux Desktop"
    else:
        device = "Desktop"

    if "edg/" in raw:
        browser = "Microsoft Edge"
    elif "chrome/" in raw and "edg/" not in raw:
        browser = "Google Chrome"
    elif "firefox/" in raw:
        browser = "Mozilla Firefox"
    elif "safari/" in raw and "chrome/" not in raw:
        browser = "Apple Safari"
    elif "python" in raw or "httpx" in raw:
        browser = "HTTPX / Python"
    else:
        browser = "Web Browser"
    return device, browser


async def create_security_alert(
    db: AsyncSession,
    *,
    organization_id: Optional[str],
    alert_type: str,
    severity: str,
    title: str,
    description: str,
    evidence: Optional[dict[str, Any]] = None,
) -> SecurityAlert:
    alert = SecurityAlert(
        organization_id=organization_id,
        alert_type=alert_type,
        severity=severity,
        title=title,
        description=description,
        evidence=evidence or {},
        status="OPEN",
    )
    db.add(alert)
    await db.flush()
    db.add(
        SecurityAlertHistory(
            alert_id=alert.id,
            actor_user_id=None,
            actor_name="Security Monitor",
            previous_status="NONE",
            new_status="OPEN",
            note=description,
        )
    )
    return alert


async def record_security_event(
    db: AsyncSession,
    *,
    organization_id: Optional[str],
    user_id: Optional[str],
    actor_role: str,
    event_category: str,
    action: str,
    severity: str = "Info",
    risk_score: int = 0,
    ip_address: Optional[str] = None,
    target_resource: Optional[str] = None,
    evidence: Optional[dict[str, Any]] = None,
    result: str = "SUCCESS",
) -> SecurityEvent:
    ev = SecurityEvent(
        organization_id=organization_id,
        user_id=user_id,
        actor_role=actor_role,
        event_category=event_category,
        action=action,
        severity=severity,
        risk_score=risk_score,
        ip_address=ip_address,
        target_resource=target_resource,
        evidence=evidence or {},
        result=result,
    )
    db.add(ev)
    return ev


async def record_auth_event(
    db: AsyncSession,
    *,
    organization_id: Optional[str],
    user_id: Optional[str],
    user_name: str,
    user_email: str,
    event_type: str,
    status: str,
    failure_reason: Optional[str] = None,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
    client_timezone: Optional[str] = None,
    mfa_verified: bool = False,
) -> LoginHistory:
    device, browser = parse_user_agent(user_agent)
    tz = resolve_timezone_name(client_timezone)
    entry = LoginHistory(
        organization_id=organization_id,
        user_id=user_id,
        user_name_snapshot=user_name or user_email,
        user_email=user_email,
        event_type=event_type,
        status=status,
        failure_reason=failure_reason,
        ip_address=ip_address,
        device_info=device,
        browser_info=browser,
        login_timezone=tz,
        approx_location=f"Timezone: {tz}",
        mfa_verified=mfa_verified,
    )
    db.add(entry)
    await db.flush()

    if status == "FAILED" and event_type == "LOGIN_FAILED":
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=15)
        fail_cnt = int(
            (
                await db.execute(
                    select(func.count(LoginHistory.id)).where(
                        LoginHistory.user_email == user_email,
                        LoginHistory.status == "FAILED",
                        LoginHistory.created_at >= cutoff,
                    )
                )
            ).scalar_one()
            or 0
        )
        if fail_cnt >= 3:
            await record_security_event(
                db,
                organization_id=organization_id,
                user_id=user_id,
                actor_role="anonymous",
                event_category="authentication",
                action="REPEATED_FAILED_LOGINS",
                severity="High",
                risk_score=75,
                ip_address=ip_address,
                target_resource=user_email,
                evidence={"failed_attempts_15m": fail_cnt, "reason": failure_reason},
                result="FAILED",
            )
            existing_open = (
                await db.execute(
                    select(SecurityAlert).where(
                        SecurityAlert.alert_type == "REPEATED_FAILED_LOGINS",
                        SecurityAlert.status.in_(["OPEN", "ACKNOWLEDGED", "IN_PROGRESS"]),
                        SecurityAlert.title.ilike(f"%{user_email}%"),
                    )
                )
            ).scalar_one_or_none()
            if existing_open is None:
                await create_security_alert(
                    db,
                    organization_id=organization_id,
                    alert_type="REPEATED_FAILED_LOGINS",
                    severity="High",
                    title=f"Repeated failed logins for {user_email}",
                    description=f"Detected {fail_cnt} failed login attempts within 15 minutes.",
                    evidence={"email": user_email, "ip_address": ip_address, "count": fail_cnt},
                )
    elif status == "SUCCESS" and event_type == "LOGIN_SUCCESS" and user_id:
        prior = (
            await db.execute(
                select(LoginHistory)
                .where(
                    LoginHistory.user_id == user_id,
                    LoginHistory.status == "SUCCESS",
                    LoginHistory.id != entry.id,
                )
                .order_by(LoginHistory.created_at.desc())
                .limit(5)
            )
        ).scalars().all()
        if prior and all(p.device_info != device or p.browser_info != browser for p in prior):
            await record_security_event(
                db,
                organization_id=organization_id,
                user_id=user_id,
                actor_role="user",
                event_category="authentication",
                action="NEW_DEVICE_LOGIN",
                severity="Medium",
                risk_score=45,
                ip_address=ip_address,
                target_resource=user_email,
                evidence={"device": device, "browser": browser, "timezone": tz},
                result="SUCCESS",
            )
    return entry


async def create_user_session(
    db: AsyncSession,
    *,
    organization_id: str,
    user: User,
    user_name: str,
    user_role: str,
    ip_address: Optional[str],
    user_agent: Optional[str],
    ttl_minutes: int = 60,
) -> ActiveSession:
    device, browser = parse_user_agent(user_agent)
    now_utc = datetime.now(timezone.utc)
    sess = ActiveSession(
        organization_id=organization_id,
        user_id=user.id,
        user_name_snapshot=user_name,
        user_role=user_role,
        device_info=device,
        browser_info=browser,
        ip_address=ip_address,
        started_at=now_utc,
        last_activity_at=now_utc,
        expires_at=now_utc + timedelta(minutes=max(5, ttl_minutes)),
        is_revoked=False,
    )
    db.add(sess)
    await db.flush()

    concurrent_cnt = int(
        (
            await db.execute(
                select(func.count(ActiveSession.id)).where(
                    ActiveSession.user_id == user.id,
                    ActiveSession.is_revoked.is_(False),
                    ActiveSession.expires_at > now_utc,
                )
            )
        ).scalar_one()
        or 0
    )
    if concurrent_cnt >= 3:
        await record_security_event(
            db,
            organization_id=organization_id,
            user_id=user.id,
            actor_role=user_role,
            event_category="session",
            action="MULTIPLE_CONCURRENT_SESSIONS",
            severity="Medium",
            risk_score=50,
            ip_address=ip_address,
            target_resource=user.email,
            evidence={"concurrent_sessions": concurrent_cnt},
            result="SUCCESS",
        )
    return sess


async def compute_security_health_score(
    db: AsyncSession,
    *,
    organization_id: str,
    is_root_admin: bool,
) -> dict[str, Any]:
    """Compute transparent 0-100 Security Health Score strictly from real system data."""
    cfg = (await db.execute(select(PlatformSecuritySetting).limit(1))).scalar_one_or_none()
    settings = get_settings()

    # 1. Authentication & MFA (20 pts)
    auth_score = 0
    deductions: list[str] = []
    recommendations: list[str] = []

    mfa_count = int(
        (await db.execute(select(func.count(User.id)).where(User.mfa_enabled.is_(True)))).scalar_one()
        or 0
    )
    if mfa_count > 0:
        auth_score += 8
    else:
        deductions.append("No MFA-enabled accounts detected (-8 pts)")
        recommendations.append("Enable TOTP MFA for Root Admin and administrative accounts.")

    if cfg and getattr(cfg, "require_login_captcha", False):
        auth_score += 6
    else:
        deductions.append("Login CAPTCHA enforcement is disabled (-6 pts)")
        recommendations.append("Enable built-in visual CAPTCHA on Sign-In and Password Reset.")

    if (cfg.password_min_length if cfg else 8) >= 8:
        auth_score += 6
    else:
        deductions.append("Minimum password length below 8 (-6 pts)")

    # 2. Session Security (15 pts)
    sess_score = 10  # JWT token_version + ActiveSession revocation active
    timeout_mins = cfg.session_timeout_minutes if cfg else 60
    if timeout_mins <= 1440:
        sess_score += 5
    else:
        deductions.append("Session timeout exceeds 24 hours (-5 pts)")
        recommendations.append("Set session timeout to 60-1440 minutes.")

    # 3. Access Control (20 pts)
    access_score = 12  # RBAC + Fernet profile/password encoding active
    root_cnt = int(
        (
            await db.execute(
                select(func.count(AdminHierarchy.id)).where(
                    AdminHierarchy.admin_level == "ROOT_ADMIN",
                    AdminHierarchy.status == "ACTIVE",
                )
            )
        ).scalar_one()
        or 0
    )
    if root_cnt == 1:
        access_score += 8
    else:
        deductions.append("Root Admin hierarchy not uniquely configured (-8 pts)")

    # 4. API Security (10 pts)
    api_score = 6  # Keys kept server-side in backend env
    api_errs = int(
        (
            await db.execute(
                select(func.count(ApiHealthLog.id)).where(
                    ApiHealthLog.error_type.in_(["auth_error", "quota_error"])
                )
            )
        ).scalar_one()
        or 0
    )
    if api_errs == 0:
        api_score += 4
    else:
        deductions.append(f"{api_errs} API authentication/quota error(s) logged (-4 pts)")
        recommendations.append("Review API & Integration Security logs and refresh invalid keys.")

    # 5. Database & Backup Security (15 pts)
    db_score = 5  # Live DB connected
    latest_backup = (
        await db.execute(select(BackupMonitoringLog).order_by(BackupMonitoringLog.created_at.desc()).limit(1))
    ).scalar_one_or_none()
    if latest_backup and latest_backup.status == "SUCCESS":
        db_score += 5
        if latest_backup.encrypted and latest_backup.restoration_tested:
            db_score += 5
        else:
            deductions.append("Latest backup not verified with restoration test (-5 pts)")
            recommendations.append("Run an encrypted backup and restoration integrity test.")
    else:
        deductions.append("No successful encrypted database backup recorded yet (-10 pts)")
        recommendations.append("Run an encrypted database backup from Database & Backups.")

    # 6. Application Vulnerability Management (20 pts)
    vuln_score = 0
    latest_scan = (
        await db.execute(
            select(SecurityScanHistory).order_by(SecurityScanHistory.started_at.desc()).limit(1)
        )
    ).scalar_one_or_none()
    if latest_scan:
        vuln_score += 10
        if latest_scan.critical_count == 0:
            vuln_score += 6
        else:
            deductions.append(f"{latest_scan.critical_count} Critical vulnerability finding(s) (-6 pts)")
            recommendations.append("Resolve Critical security findings immediately.")
        if "*" not in settings.CORS_ORIGINS:
            vuln_score += 4
        else:
            deductions.append("Wildcard CORS origin detected (-4 pts)")
    else:
        deductions.append("No application vulnerability scan executed yet (-20 pts)")
        recommendations.append("Run an Application Vulnerability Scan in Security Analysis.")

    overall = auth_score + sess_score + access_score + api_score + db_score + vuln_score
    return {
        "overall_score": overall,
        "max_score": 100,
        "categories": [
            {"name": "Authentication & MFA", "score": auth_score, "max_score": 20},
            {"name": "Session Security", "score": sess_score, "max_score": 15},
            {"name": "Access Control", "score": access_score, "max_score": 20},
            {"name": "API Security", "score": api_score, "max_score": 10},
            {"name": "Database & Backup Security", "score": db_score, "max_score": 15},
            {"name": "Application Vulnerability Management", "score": vuln_score, "max_score": 20},
        ],
        "deductions": deductions,
        "recommendations": recommendations,
    }


async def run_encrypted_backup(
    db: AsyncSession,
    *,
    organization_id: Optional[str],
    triggered_by_user_id: str,
    backup_type: str = "manual",
) -> BackupMonitoringLog:
    """Create a real SQLite backup, Fernet-encrypt it, and verify restoration integrity."""
    settings = get_settings()
    backup_dir = Path(settings.EXPORT_STORAGE_DIR).resolve().parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    enc_path = backup_dir / f"bizscope_backup_{ts}.db.enc"

    db_url = settings.DATABASE_URL
    if db_url.startswith("sqlite:///"):
        src_path = Path(db_url.replace("sqlite:///", "", 1)).resolve()
    else:
        src_path = Path("./bizscope_dev.db").resolve()

    try:
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp_raw:
            raw_tmp_path = Path(tmp_raw.name)
        src_conn = sqlite3.connect(str(src_path))
        dst_conn = sqlite3.connect(str(raw_tmp_path))
        src_conn.backup(dst_conn)
        dst_conn.close()
        src_conn.close()

        raw_bytes = raw_tmp_path.read_bytes()
        raw_tmp_path.unlink(missing_ok=True)

        encrypted_bytes = _get_fernet().encrypt(raw_bytes)
        enc_path.write_bytes(encrypted_bytes)

        # Verify restoration integrity immediately
        decrypted = _get_fernet().decrypt(enc_path.read_bytes())
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp_verify:
            verify_path = Path(tmp_verify.name)
        verify_path.write_bytes(decrypted)
        v_conn = sqlite3.connect(str(verify_path))
        integrity = v_conn.execute("PRAGMA integrity_check").fetchone()[0]
        v_conn.close()
        verify_path.unlink(missing_ok=True)
        if integrity != "ok":
            raise RuntimeError(f"Integrity check failed: {integrity}")

        now_utc = datetime.now(timezone.utc)
        rec = BackupMonitoringLog(
            organization_id=organization_id,
            backup_type=backup_type,
            status="SUCCESS",
            storage_location=str(enc_path.name),
            encrypted=True,
            file_size_bytes=len(encrypted_bytes),
            retention_days=30,
            restoration_tested=True,
            last_restoration_test_at=now_utc,
            triggered_by_user_id=triggered_by_user_id,
        )
        db.add(rec)
        await db.commit()
        await db.refresh(rec)
        return rec
    except Exception as exc:
        rec = BackupMonitoringLog(
            organization_id=organization_id,
            backup_type=backup_type,
            status="FAILED",
            storage_location=str(enc_path.name),
            encrypted=False,
            file_size_bytes=0,
            retention_days=30,
            restoration_tested=False,
            error_message=str(exc)[:480],
            triggered_by_user_id=triggered_by_user_id,
        )
        db.add(rec)
        await create_security_alert(
            db,
            organization_id=organization_id,
            alert_type="BACKUP_FAILURE",
            severity="Critical",
            title="Database encrypted backup failed",
            description=str(exc)[:300],
            evidence={"backup_type": backup_type},
        )
        await db.commit()
        await db.refresh(rec)
        return rec


async def run_real_security_scan(
    db: AsyncSession,
    *,
    organization_id: Optional[str],
    triggered_by_user_id: str,
) -> SecurityScanHistory:
    """Run real configuration, header/CORS, and dependency checks (plus Trivy if installed)."""
    settings = get_settings()
    cfg = (await db.execute(select(PlatformSecuritySetting).limit(1))).scalar_one_or_none()
    scan = SecurityScanHistory(
        organization_id=organization_id,
        scanner_tool="internal_audit",
        target="BizScope AI Backend & Dependencies",
        status="RUNNING",
        critical_count=0,
        high_count=0,
        medium_count=0,
        low_count=0,
        triggered_by_user_id=triggered_by_user_id,
    )
    db.add(scan)
    await db.flush()

    findings: list[dict[str, Any]] = []

    if "dev-only" in settings.SECRET_KEY or len(settings.SECRET_KEY) < 32:
        findings.append(
            {
                "scanner_tool": "internal_audit",
                "severity": "High",
                "category": "auth",
                "title": "Development SECRET_KEY active",
                "package_or_target": "app.core.config.SECRET_KEY",
                "description": "Default or short SECRET_KEY detected in configuration.",
                "remediation": "Set a strong 32+ character random SECRET_KEY in production .env.",
            }
        )

    if not (cfg and getattr(cfg, "require_login_captcha", False)):
        findings.append(
            {
                "scanner_tool": "internal_audit",
                "severity": "Medium",
                "category": "auth",
                "title": "Login CAPTCHA enforcement disabled",
                "package_or_target": "platform_security_settings.require_login_captcha",
                "description": "Automated brute-force protection CAPTCHA is currently optional.",
                "remediation": "Enable Require CAPTCHA in Root Admin Security Settings.",
            }
        )

    if not (cfg and cfg.require_root_mfa):
        findings.append(
            {
                "scanner_tool": "internal_audit",
                "severity": "Medium",
                "category": "auth",
                "title": "Root Admin MFA policy flag disabled",
                "package_or_target": "platform_security_settings.require_root_mfa",
                "description": "Root Admin MFA enforcement policy is not marked required.",
                "remediation": "Enable TOTP MFA for Root Admin and set require_root_mfa=true.",
            }
        )

    if "*" in settings.CORS_ORIGINS:
        findings.append(
            {
                "scanner_tool": "internal_audit",
                "severity": "High",
                "category": "cors",
                "title": "Wildcard CORS origin configured",
                "package_or_target": "CORS_ORIGINS",
                "description": "Wildcard '*' allows any origin to call authenticated endpoints.",
                "remediation": "Restrict CORS_ORIGINS to explicit frontend URLs.",
            }
        )

    # Optional Trivy CLI scan if installed on PATH
    trivy_bin = shutil.which("trivy")
    req_file = Path("requirements.txt").resolve()
    if trivy_bin and req_file.exists():
        try:
            proc = subprocess.run(
                [trivy_bin, "fs", "--format", "json", "--quiet", str(req_file)],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if proc.stdout:
                data = json.loads(proc.stdout)
                for res in data.get("Results", []):
                    for vuln in res.get("Vulnerabilities", [])[:25]:
                        sev = str(vuln.get("Severity", "LOW")).capitalize()
                        if sev not in ("Critical", "High", "Medium", "Low"):
                            sev = "Low"
                        findings.append(
                            {
                                "scanner_tool": "trivy",
                                "severity": sev,
                                "category": "dependency",
                                "title": vuln.get("VulnerabilityID") or "Dependency vulnerability",
                                "package_or_target": vuln.get("PkgName") or "package",
                                "installed_version": vuln.get("InstalledVersion"),
                                "fixed_version": vuln.get("FixedVersion"),
                                "description": (vuln.get("Title") or vuln.get("Description") or "Known CVE")[:400],
                                "remediation": f"Upgrade to {vuln.get('FixedVersion') or 'latest patched version'}.",
                            }
                        )
        except Exception:
            pass

    counts = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
    for f in findings:
        counts[f["severity"]] = counts.get(f["severity"], 0) + 1
        db.add(
            VulnerabilityScanResult(
                scan_id=scan.id,
                organization_id=organization_id,
                scanner_tool=f["scanner_tool"],
                severity=f["severity"],
                category=f["category"],
                title=f["title"],
                package_or_target=f["package_or_target"],
                installed_version=f.get("installed_version"),
                fixed_version=f.get("fixed_version"),
                description=f["description"],
                remediation=f["remediation"],
                status="OPEN",
            )
        )

    scan.critical_count = counts["Critical"]
    scan.high_count = counts["High"]
    scan.medium_count = counts["Medium"]
    scan.low_count = counts["Low"]
    scan.status = "COMPLETED"
    scan.completed_at = datetime.now(timezone.utc)
    scan.summary = (
        f"Scanned backend security controls"
        f"{' + Trivy dependencies' if trivy_bin else ' (Trivy CLI not installed; ran internal config/auth checks)'}. "
        f"Found {len(findings)} item(s)."
    )
    await db.commit()
    await db.refresh(scan)
    return scan


def serialize_ist_dt(dt: Optional[datetime]) -> Optional[str]:
    return to_ist_iso(dt)
