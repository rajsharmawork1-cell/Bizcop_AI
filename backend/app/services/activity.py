from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import UsageRecord, UserActivityLog


async def log_activity(
    db: AsyncSession,
    *,
    action: str,
    organization_id: Optional[str] = None,
    user_id: Optional[str] = None,
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
    ip_address: Optional[str] = None,
    details: Optional[dict[str, Any]] = None,
) -> None:
    entry = UserActivityLog(
        organization_id=organization_id,
        user_id=user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        ip_address=ip_address,
        details=details,
    )
    db.add(entry)


async def record_usage(
    db: AsyncSession,
    *,
    organization_id: str,
    metric_name: str,
    quantity: int = 1,
) -> None:
    period_month = datetime.now(timezone.utc).strftime("%Y-%m")
    rec = UsageRecord(
        organization_id=organization_id,
        metric_name=metric_name,
        quantity=quantity,
        period_month=period_month,
    )
    db.add(rec)
