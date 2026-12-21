"""Indian Standard Time (IST / Asia/Kolkata) & per-login client timezone utilities."""

from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

IST_TZ_NAME = "Asia/Kolkata"
try:
    IST_ZONE: Any = ZoneInfo(IST_TZ_NAME)
except ZoneInfoNotFoundError:
    IST_ZONE = timezone(timedelta(hours=5, minutes=30), name="IST")


def resolve_timezone_name(tz_name: Optional[str]) -> str:
    """Validate an IANA timezone name, defaulting to Asia/Kolkata when omitted or invalid."""
    candidate = (tz_name or "").strip()
    if not candidate:
        return IST_TZ_NAME
    try:
        ZoneInfo(candidate)
        return candidate
    except (ZoneInfoNotFoundError, ValueError):
        return IST_TZ_NAME


def _get_zone(tz_name: Optional[str]) -> Any:
    resolved = resolve_timezone_name(tz_name)
    if resolved == IST_TZ_NAME:
        return IST_ZONE
    try:
        return ZoneInfo(resolved)
    except ZoneInfoNotFoundError:
        return IST_ZONE


def to_ist_datetime(dt: Optional[datetime]) -> Optional[datetime]:
    """Convert any naive (UTC-assumed) or aware datetime into Asia/Kolkata (+05:30)."""
    if dt is None:
        return None
    aware = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
    return aware.astimezone(IST_ZONE)


def to_ist_iso(dt: Optional[datetime]) -> Optional[str]:
    """Return ISO-8601 string explicitly anchored in +05:30 (Asia/Kolkata)."""
    ist_dt = to_ist_datetime(dt)
    return ist_dt.isoformat() if ist_dt is not None else None


def format_dt_in_timezone(
    dt: Optional[datetime],
    tz_name: Optional[str] = IST_TZ_NAME,
) -> Optional[str]:
    """Format an instant into a readable human timestamp in the requested timezone."""
    if dt is None:
        return None
    aware = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
    zone = _get_zone(tz_name)
    local_dt = aware.astimezone(zone)
    tz_abbr = local_dt.tzname() or resolve_timezone_name(tz_name)
    return local_dt.strftime(f"%d %b %Y, %I:%M:%S %p {tz_abbr}")


def build_login_timezone_details(
    client_timezone: Optional[str] = None,
    instant: Optional[datetime] = None,
) -> dict[str, Any]:
    """Build saved IST metadata plus localized timestamp for the user's login timezone."""
    now_utc = instant or datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)

    ist_dt = now_utc.astimezone(IST_ZONE)
    login_tz = resolve_timezone_name(client_timezone)
    local_dt = now_utc.astimezone(_get_zone(login_tz))
    return {
        "saved_timezone": IST_TZ_NAME,
        "ist_iso": ist_dt.isoformat(),
        "ist_time": format_dt_in_timezone(now_utc, IST_TZ_NAME),
        "login_timezone": login_tz,
        "login_local_iso": local_dt.isoformat(),
        "login_local_time": format_dt_in_timezone(now_utc, login_tz),
    }


def extract_login_time_fields(
    created_at: datetime,
    details: Optional[dict[str, Any]],
) -> dict[str, Any]:
    """Return consistent IST + user login timezone fields for new and legacy DB rows."""
    d = details if isinstance(details, dict) else {}
    ist_iso = d.get("ist_iso") or to_ist_iso(created_at)
    ist_time = d.get("ist_time") or format_dt_in_timezone(created_at, IST_TZ_NAME)
    login_tz = resolve_timezone_name(d.get("login_timezone"))
    login_local_time = d.get("login_local_time") or format_dt_in_timezone(created_at, login_tz)
    login_local_iso = d.get("login_local_iso") or (
        to_ist_iso(created_at)
        if login_tz == IST_TZ_NAME
        else (created_at.replace(tzinfo=timezone.utc) if created_at.tzinfo is None else created_at)
        .astimezone(_get_zone(login_tz))
        .isoformat()
    )
    return {
        "created_at": ist_iso,
        "saved_timezone": d.get("saved_timezone") or IST_TZ_NAME,
        "ist_time": ist_time,
        "login_timezone": login_tz,
        "login_local_iso": login_local_iso,
        "login_local_time": login_local_time,
    }
