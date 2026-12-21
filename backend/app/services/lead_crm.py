import re
from datetime import datetime
from typing import Optional

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utc_now
from app.models.auth import User
from app.models.business import Business
from app.models.lead_crm import (
    BusinessInteraction,
    ClientFollowup,
    LeadOwnership,
    LeadOwnershipHistory,
    LeadStatusHistory,
)

VALID_CONTACT_METHODS = {"Phone Call", "WhatsApp", "Email", "In Person", "Other"}
VALID_CONTACT_OUTCOMES = {
    "Connected",
    "No Answer",
    "Call Back Requested",
    "Interested",
    "Not Interested",
    "Wrong Contact",
}
VALID_LEAD_STATUSES = {
    "New Lead",
    "Assigned",
    "Contact Attempted",
    "Client Reached",
    "Interested",
    "Follow-Up Required",
    "Converted",
    "Not Interested",
    "Invalid Contact",
}


def normalize_phone(phone: Optional[str]) -> str:
    if not phone:
        return ""
    digits = re.sub(r"\D+", "", phone)
    return digits[-10:] if len(digits) >= 10 else digits


def normalize_text(value: Optional[str]) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", value.lower())).strip()


async def get_visible_user_ids(
    db: AsyncSession,
    user: User,
    organization_id: str,
    role: str,
) -> Optional[set[str]]:
    """Return None for org-wide access (admin/root_admin), or set of visible user IDs."""
    r = (role or "").lower()
    if r in ("admin", "root_admin"):
        return None
    if r == "manager":
        res = await db.execute(
            select(User.id).where(User.reporting_manager_id == user.id)
        )
        team_ids = {row[0] for row in res.all()}
        team_ids.add(user.id)
        return team_ids
    return {user.id}


async def can_access_business(
    db: AsyncSession,
    user: User,
    organization_id: str,
    role: str,
    business: Business,
) -> bool:
    if business.organization_id != organization_id:
        return False
    visible_ids = await get_visible_user_ids(db, user, organization_id, role)
    if visible_ids is None:
        return True
    if business.assigned_to_user_id in visible_ids:
        return True
    lead_res = await db.execute(
        select(LeadOwnership).where(LeadOwnership.business_id == business.id)
    )
    lead = lead_res.scalar_one_or_none()
    if lead is None:
        return business.assigned_to_user_id is None
    if (
        lead.created_by_user_id in visible_ids
        or lead.assigned_to_user_id in visible_ids
        or (lead.manager_id and lead.manager_id in visible_ids)
    ):
        return True
    return False


async def detect_duplicate_business(
    db: AsyncSession,
    organization_id: str,
    *,
    name: Optional[str] = None,
    normalized_name: Optional[str] = None,
    normalized_domain: Optional[str] = None,
    phone: Optional[str] = None,
    address: Optional[str] = None,
    city: Optional[str] = None,
) -> tuple[Optional[Business], Optional[str]]:
    """Check the entire organization's database for existing matching business."""
    norm_name = normalized_name or normalize_text(name)
    norm_phone = normalize_phone(phone)
    norm_addr = normalize_text(address)

    conditions = []
    if normalized_domain:
        conditions.append(Business.normalized_domain == normalized_domain.lower())
    if norm_name:
        conditions.append(Business.normalized_name == norm_name)

    if conditions:
        res = await db.execute(
            select(Business).where(
                Business.organization_id == organization_id,
                or_(*conditions),
            )
        )
        for cand in res.scalars().all():
            if normalized_domain and cand.normalized_domain == normalized_domain.lower():
                return cand, "domain"
            if norm_phone and normalize_phone(cand.primary_phone) == norm_phone:
                return cand, "phone"
            if norm_name and cand.normalized_name == norm_name:
                if not norm_addr or normalize_text(cand.address) == norm_addr or (
                    city and cand.city and normalize_text(cand.city) == normalize_text(city)
                ):
                    return cand, "name_and_location"

    if norm_phone and len(norm_phone) >= 7:
        res = await db.execute(
            select(Business).where(
                Business.organization_id == organization_id,
                Business.primary_phone.isnot(None),
            )
        )
        for cand in res.scalars().all():
            if normalize_phone(cand.primary_phone) == norm_phone:
                return cand, "phone"

    return None, None


async def ensure_lead_ownership(
    db: AsyncSession,
    business: Business,
    created_by_user_id: str,
    assigned_to_user_id: Optional[str] = None,
    manager_id: Optional[str] = None,
) -> LeadOwnership:
    res = await db.execute(
        select(LeadOwnership).where(LeadOwnership.business_id == business.id)
    )
    existing = res.scalar_one_or_none()
    if existing is not None:
        return existing

    owner_id = assigned_to_user_id or business.assigned_to_user_id or created_by_user_id
    lead = LeadOwnership(
        business_id=business.id,
        organization_id=business.organization_id,
        created_by_user_id=created_by_user_id,
        assigned_to_user_id=owner_id,
        manager_id=manager_id,
        ownership_status="assigned" if owner_id else "unassigned",
        lead_status="New Lead",
    )
    db.add(lead)
    await db.flush()
    db.add(
        LeadStatusHistory(
            lead_id=lead.id,
            business_id=business.id,
            organization_id=business.organization_id,
            previous_status=None,
            new_status="New Lead",
            changed_by_user_id=created_by_user_id,
            reason="Lead created",
        )
    )
    return lead


def outcome_to_lead_status(outcome: str, has_followup: bool) -> str:
    if outcome == "Interested":
        return "Interested"
    if outcome == "Connected":
        return "Follow-Up Required" if has_followup else "Client Reached"
    if outcome in ("No Answer", "Call Back Requested"):
        return "Follow-Up Required" if has_followup else "Contact Attempted"
    if outcome == "Not Interested":
        return "Not Interested"
    if outcome == "Wrong Contact":
        return "Invalid Contact"
    return "Contact Attempted"
