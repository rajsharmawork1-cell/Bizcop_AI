from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentContext, get_current_context
from app.db.base import utc_now
from app.db.session import get_db
from app.models.auth import User
from app.models.business import Business
from app.models.lead_crm import (
    BusinessInteraction,
    ClientFollowup,
    LeadOwnership,
    LeadOwnershipHistory,
    LeadStatusHistory,
)
from app.services.lead_crm import (
    VALID_CONTACT_METHODS,
    VALID_CONTACT_OUTCOMES,
    VALID_LEAD_STATUSES,
    can_access_business,
    ensure_lead_ownership,
    get_visible_user_ids,
    outcome_to_lead_status,
)

router = APIRouter(prefix="/leads", tags=["leads"])


class InteractionCreateRequest(BaseModel):
    contact_method: str = Field(..., min_length=1, max_length=40)
    contact_outcome: str = Field(..., min_length=1, max_length=50)
    contacted_at: Optional[datetime] = None
    contact_notes: Optional[str] = None
    follow_up_date: Optional[datetime] = None
    next_action: Optional[str] = Field(default=None, max_length=300)


class LeadStatusUpdateRequest(BaseModel):
    lead_status: str = Field(..., min_length=1, max_length=40)
    reason: Optional[str] = None


class LeadReassignRequest(BaseModel):
    new_owner_user_id: str = Field(..., min_length=1)
    reason: Optional[str] = None


class FollowupCreateRequest(BaseModel):
    business_id: str
    scheduled_at: datetime
    next_action: str = Field(..., min_length=1, max_length=300)
    notes: Optional[str] = None


class FollowupUpdateRequest(BaseModel):
    action: str = Field(..., pattern="^(edit|complete|reschedule|cancel)$")
    scheduled_at: Optional[datetime] = None
    next_action: Optional[str] = Field(default=None, max_length=300)
    notes: Optional[str] = None
    completion_result: Optional[str] = None


def _iso(dt: Optional[datetime]) -> Optional[str]:
    if not dt:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).isoformat()
    return dt.isoformat()


@router.get("/businesses/{business_id}")
async def get_business_lead_crm(
    business_id: str,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    biz_res = await db.execute(
        select(Business).where(
            Business.id == business_id,
            Business.organization_id == ctx.organization.id,
        )
    )
    business = biz_res.scalar_one_or_none()
    if not business:
        raise HTTPException(status_code=404, detail="Business not found")

    if not await can_access_business(db, ctx.user, ctx.organization.id, ctx.role, business):
        raise HTTPException(status_code=403, detail="Access denied for this business lead")

    lead_res = await db.execute(
        select(LeadOwnership).where(LeadOwnership.business_id == business.id)
    )
    lead = lead_res.scalar_one_or_none()

    inter_res = await db.execute(
        select(BusinessInteraction)
        .where(
            BusinessInteraction.business_id == business.id,
            BusinessInteraction.organization_id == ctx.organization.id,
        )
        .order_by(BusinessInteraction.contacted_at.desc())
    )
    interactions = inter_res.scalars().all()

    fu_res = await db.execute(
        select(ClientFollowup)
        .where(
            ClientFollowup.business_id == business.id,
            ClientFollowup.organization_id == ctx.organization.id,
        )
        .order_by(ClientFollowup.scheduled_at.asc())
    )
    followups = fu_res.scalars().all()

    own_hist: list[LeadOwnershipHistory] = []
    status_hist: list[LeadStatusHistory] = []
    if lead:
        oh_res = await db.execute(
            select(LeadOwnershipHistory)
            .where(LeadOwnershipHistory.lead_id == lead.id)
            .order_by(LeadOwnershipHistory.created_at.desc())
        )
        own_hist = list(oh_res.scalars().all())
        sh_res = await db.execute(
            select(LeadStatusHistory)
            .where(LeadStatusHistory.lead_id == lead.id)
            .order_by(LeadStatusHistory.created_at.desc())
        )
        status_hist = list(sh_res.scalars().all())

    return {
        "business_id": business.id,
        "lead": (
            {
                "id": lead.id,
                "created_by_user_id": lead.created_by_user_id,
                "assigned_to_user_id": lead.assigned_to_user_id,
                "manager_id": lead.manager_id,
                "ownership_status": lead.ownership_status,
                "lead_status": lead.lead_status,
                "created_at": _iso(lead.created_at),
                "updated_at": _iso(lead.updated_at),
            }
            if lead
            else None
        ),
        "interactions": [
            {
                "id": i.id,
                "employee_id": i.employee_id,
                "employee_name_snapshot": i.employee_name_snapshot,
                "contact_method": i.contact_method,
                "contact_outcome": i.contact_outcome,
                "contact_notes": i.contact_notes,
                "contacted_at": _iso(i.contacted_at),
                "follow_up_date": _iso(i.follow_up_date),
                "next_action": i.next_action,
                "created_at": _iso(i.created_at),
            }
            for i in interactions
        ],
        "followups": [
            {
                "id": f.id,
                "assigned_to_user_id": f.assigned_to_user_id,
                "scheduled_at": _iso(f.scheduled_at),
                "next_action": f.next_action,
                "notes": f.notes,
                "status": f.status,
                "completed_at": _iso(f.completed_at),
                "completion_result": f.completion_result,
                "history_log": f.history_log or [],
            }
            for f in followups
        ],
        "ownership_history": [
            {
                "id": h.id,
                "previous_owner_user_id": h.previous_owner_user_id,
                "new_owner_user_id": h.new_owner_user_id,
                "changed_by_user_id": h.changed_by_user_id,
                "reason": h.reason,
                "created_at": _iso(h.created_at),
            }
            for h in own_hist
        ],
        "status_history": [
            {
                "id": s.id,
                "previous_status": s.previous_status,
                "new_status": s.new_status,
                "changed_by_user_id": s.changed_by_user_id,
                "reason": s.reason,
                "created_at": _iso(s.created_at),
            }
            for s in status_hist
        ],
    }


@router.post("/businesses/{business_id}/interactions")
async def record_business_interaction(
    business_id: str,
    payload: InteractionCreateRequest,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if payload.contact_method not in VALID_CONTACT_METHODS:
        raise HTTPException(status_code=400, detail="Invalid contact_method")
    if payload.contact_outcome not in VALID_CONTACT_OUTCOMES:
        raise HTTPException(status_code=400, detail="Valid contact_outcome is required")

    biz_res = await db.execute(
        select(Business).where(
            Business.id == business_id,
            Business.organization_id == ctx.organization.id,
        )
    )
    business = biz_res.scalar_one_or_none()
    if not business:
        raise HTTPException(status_code=404, detail="Business not found")

    if not await can_access_business(db, ctx.user, ctx.organization.id, ctx.role, business):
        raise HTTPException(status_code=403, detail="Access denied for this business lead")

    lead = await ensure_lead_ownership(
        db,
        business,
        created_by_user_id=business.assigned_to_user_id or ctx.user.id,
        assigned_to_user_id=business.assigned_to_user_id or ctx.user.id,
        manager_id=ctx.user.reporting_manager_id,
    )

    contacted_at = payload.contacted_at or utc_now()
    interaction = BusinessInteraction(
        business_id=business.id,
        lead_id=lead.id,
        organization_id=ctx.organization.id,
        employee_id=ctx.user.id,
        employee_name_snapshot=ctx.user.full_name or ctx.user.email,
        contact_method=payload.contact_method,
        contact_outcome=payload.contact_outcome,
        contact_notes=payload.contact_notes,
        contacted_at=contacted_at,
        follow_up_date=payload.follow_up_date,
        next_action=payload.next_action,
    )
    db.add(interaction)

    new_status = outcome_to_lead_status(
        payload.contact_outcome, has_followup=payload.follow_up_date is not None
    )
    if lead.lead_status != new_status:
        prev = lead.lead_status
        lead.lead_status = new_status
        db.add(
            LeadStatusHistory(
                lead_id=lead.id,
                business_id=business.id,
                organization_id=ctx.organization.id,
                previous_status=prev,
                new_status=new_status,
                changed_by_user_id=ctx.user.id,
                reason=f"Interaction outcome: {payload.contact_outcome}",
            )
        )

    created_followup = None
    if payload.follow_up_date is not None:
        action_text = (payload.next_action or "Follow-up call").strip()
        dup_res = await db.execute(
            select(ClientFollowup).where(
                ClientFollowup.business_id == business.id,
                ClientFollowup.status == "Pending",
                ClientFollowup.scheduled_at == payload.follow_up_date,
                ClientFollowup.next_action == action_text,
            )
        )
        if dup_res.scalar_one_or_none() is None:
            created_followup = ClientFollowup(
                business_id=business.id,
                lead_id=lead.id,
                organization_id=ctx.organization.id,
                assigned_to_user_id=lead.assigned_to_user_id or ctx.user.id,
                created_by_user_id=ctx.user.id,
                scheduled_at=payload.follow_up_date,
                next_action=action_text,
                notes=payload.contact_notes,
                status="Pending",
                history_log=[
                    {
                        "action": "created",
                        "by": ctx.user.full_name or ctx.user.email,
                        "at": utc_now().isoformat(),
                    }
                ],
            )
            db.add(created_followup)

    await db.commit()
    await db.refresh(interaction)
    return {
        "interaction_id": interaction.id,
        "lead_status": lead.lead_status,
        "followup_created": created_followup is not None,
    }


@router.patch("/businesses/{business_id}/status")
async def update_lead_status(
    business_id: str,
    payload: LeadStatusUpdateRequest,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if payload.lead_status not in VALID_LEAD_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid lead_status")

    biz_res = await db.execute(
        select(Business).where(
            Business.id == business_id,
            Business.organization_id == ctx.organization.id,
        )
    )
    business = biz_res.scalar_one_or_none()
    if not business:
        raise HTTPException(status_code=404, detail="Business not found")

    if not await can_access_business(db, ctx.user, ctx.organization.id, ctx.role, business):
        raise HTTPException(status_code=403, detail="Access denied")

    lead = await ensure_lead_ownership(
        db,
        business,
        created_by_user_id=business.assigned_to_user_id or ctx.user.id,
        assigned_to_user_id=business.assigned_to_user_id or ctx.user.id,
    )
    if lead.lead_status != payload.lead_status:
        prev = lead.lead_status
        lead.lead_status = payload.lead_status
        db.add(
            LeadStatusHistory(
                lead_id=lead.id,
                business_id=business.id,
                organization_id=ctx.organization.id,
                previous_status=prev,
                new_status=payload.lead_status,
                changed_by_user_id=ctx.user.id,
                reason=payload.reason or "Manual status update",
            )
        )
        await db.commit()

    return {"business_id": business.id, "lead_status": lead.lead_status}


@router.post("/businesses/{business_id}/reassign")
async def reassign_business_lead(
    business_id: str,
    payload: LeadReassignRequest,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if ctx.role.lower() not in ("admin", "root_admin"):
        raise HTTPException(status_code=403, detail="Only Admin or Root Admin can reassign leads")

    biz_res = await db.execute(
        select(Business).where(
            Business.id == business_id,
            Business.organization_id == ctx.organization.id,
        )
    )
    business = biz_res.scalar_one_or_none()
    if not business:
        raise HTTPException(status_code=404, detail="Business not found")

    new_owner_res = await db.execute(select(User).where(User.id == payload.new_owner_user_id))
    new_owner = new_owner_res.scalar_one_or_none()
    if not new_owner:
        raise HTTPException(status_code=404, detail="Target user not found")

    lead = await ensure_lead_ownership(
        db,
        business,
        created_by_user_id=business.assigned_to_user_id or ctx.user.id,
        assigned_to_user_id=business.assigned_to_user_id,
    )
    prev_owner = lead.assigned_to_user_id
    lead.assigned_to_user_id = new_owner.id
    lead.manager_id = new_owner.reporting_manager_id
    lead.ownership_status = "reassigned"
    business.assigned_to_user_id = new_owner.id

    db.add(
        LeadOwnershipHistory(
            lead_id=lead.id,
            business_id=business.id,
            organization_id=ctx.organization.id,
            previous_owner_user_id=prev_owner,
            new_owner_user_id=new_owner.id,
            changed_by_user_id=ctx.user.id,
            reason=payload.reason or "Admin reassignment",
        )
    )
    await db.commit()
    return {
        "business_id": business.id,
        "created_by_user_id": lead.created_by_user_id,
        "assigned_to_user_id": lead.assigned_to_user_id,
        "ownership_status": lead.ownership_status,
    }


@router.get("/followups")
async def list_followups(
    bucket: str = Query(default="all"),
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    visible_ids = await get_visible_user_ids(db, ctx.user, ctx.organization.id, ctx.role)
    stmt = (
        select(ClientFollowup, Business.name, User.full_name)
        .join(Business, Business.id == ClientFollowup.business_id)
        .join(User, User.id == ClientFollowup.assigned_to_user_id)
        .where(ClientFollowup.organization_id == ctx.organization.id)
    )
    if visible_ids is not None:
        stmt = stmt.where(ClientFollowup.assigned_to_user_id.in_(visible_ids))

    stmt = stmt.order_by(ClientFollowup.scheduled_at.asc())
    rows = (await db.execute(stmt)).all()

    now = utc_now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    today_end = today_start + timedelta(days=1)

    items = []
    counts = {"today": 0, "upcoming": 0, "overdue": 0, "completed": 0}
    for f, biz_name, emp_name in rows:
        sched = f.scheduled_at
        if sched.tzinfo is None:
            sched = sched.replace(tzinfo=timezone.utc)
        if f.status == "Completed":
            cat = "completed"
        elif f.status in ("Cancelled", "Rescheduled"):
            cat = "completed"
        elif sched < today_start:
            cat = "overdue"
        elif today_start <= sched < today_end:
            cat = "today"
        else:
            cat = "upcoming"

        counts[cat] += 1
        if bucket != "all" and bucket != cat:
            continue

        items.append(
            {
                "id": f.id,
                "business_id": f.business_id,
                "business_name": biz_name,
                "assigned_to_user_id": f.assigned_to_user_id,
                "assigned_to_name": emp_name,
                "scheduled_at": _iso(sched),
                "next_action": f.next_action,
                "notes": f.notes,
                "status": f.status,
                "bucket": cat,
                "completed_at": _iso(f.completed_at),
                "completion_result": f.completion_result,
                "history_log": f.history_log or [],
            }
        )

    return {"counts": counts, "items": items}


@router.post("/followups")
async def create_followup(
    payload: FollowupCreateRequest,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    biz_res = await db.execute(
        select(Business).where(
            Business.id == payload.business_id,
            Business.organization_id == ctx.organization.id,
        )
    )
    business = biz_res.scalar_one_or_none()
    if not business:
        raise HTTPException(status_code=404, detail="Business not found")

    if not await can_access_business(db, ctx.user, ctx.organization.id, ctx.role, business):
        raise HTTPException(status_code=403, detail="Access denied")

    action_text = payload.next_action.strip()
    dup_res = await db.execute(
        select(ClientFollowup).where(
            ClientFollowup.business_id == business.id,
            ClientFollowup.status == "Pending",
            ClientFollowup.scheduled_at == payload.scheduled_at,
            ClientFollowup.next_action == action_text,
        )
    )
    if dup_res.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=409,
            detail="A pending follow-up for this business, time, and action already exists",
        )

    lead = await ensure_lead_ownership(
        db,
        business,
        created_by_user_id=business.assigned_to_user_id or ctx.user.id,
        assigned_to_user_id=business.assigned_to_user_id or ctx.user.id,
    )
    fu = ClientFollowup(
        business_id=business.id,
        lead_id=lead.id,
        organization_id=ctx.organization.id,
        assigned_to_user_id=lead.assigned_to_user_id or ctx.user.id,
        created_by_user_id=ctx.user.id,
        scheduled_at=payload.scheduled_at,
        next_action=action_text,
        notes=payload.notes,
        status="Pending",
        history_log=[
            {
                "action": "scheduled",
                "by": ctx.user.full_name or ctx.user.email,
                "at": utc_now().isoformat(),
            }
        ],
    )
    db.add(fu)
    await db.commit()
    await db.refresh(fu)
    return {"id": fu.id, "status": fu.status}


@router.patch("/followups/{followup_id}")
async def update_followup(
    followup_id: str,
    payload: FollowupUpdateRequest,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(
        select(ClientFollowup).where(
            ClientFollowup.id == followup_id,
            ClientFollowup.organization_id == ctx.organization.id,
        )
    )
    fu = res.scalar_one_or_none()
    if not fu:
        raise HTTPException(status_code=404, detail="Follow-up not found")

    visible_ids = await get_visible_user_ids(db, ctx.user, ctx.organization.id, ctx.role)
    if visible_ids is not None and fu.assigned_to_user_id not in visible_ids:
        raise HTTPException(status_code=403, detail="Access denied")

    hist = list(fu.history_log or [])
    actor = ctx.user.full_name or ctx.user.email
    now = utc_now()

    if payload.action == "complete":
        fu.status = "Completed"
        fu.completed_at = now
        fu.completion_result = payload.completion_result or "Completed"
        hist.append({"action": "completed", "by": actor, "at": now.isoformat(), "result": fu.completion_result})
    elif payload.action == "cancel":
        fu.status = "Cancelled"
        hist.append({"action": "cancelled", "by": actor, "at": now.isoformat()})
    elif payload.action == "reschedule":
        if not payload.scheduled_at:
            raise HTTPException(status_code=400, detail="scheduled_at is required to reschedule")
        fu.scheduled_at = payload.scheduled_at
        if payload.next_action:
            fu.next_action = payload.next_action.strip()
        if payload.notes is not None:
            fu.notes = payload.notes
        fu.status = "Pending"
        hist.append({"action": "rescheduled", "by": actor, "at": now.isoformat(), "to": payload.scheduled_at.isoformat()})
    elif payload.action == "edit":
        if payload.scheduled_at:
            fu.scheduled_at = payload.scheduled_at
        if payload.next_action:
            fu.next_action = payload.next_action.strip()
        if payload.notes is not None:
            fu.notes = payload.notes
        hist.append({"action": "edited", "by": actor, "at": now.isoformat()})

    fu.history_log = hist
    await db.commit()
    return {"id": fu.id, "status": fu.status}


@router.get("/analytics")
async def get_lead_analytics(
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    visible_ids = await get_visible_user_ids(db, ctx.user, ctx.organization.id, ctx.role)

    lead_stmt = select(LeadOwnership).where(LeadOwnership.organization_id == ctx.organization.id)
    if visible_ids is not None:
        lead_stmt = lead_stmt.where(
            or_(
                LeadOwnership.created_by_user_id.in_(visible_ids),
                LeadOwnership.assigned_to_user_id.in_(visible_ids),
            )
        )
    leads = (await db.execute(lead_stmt)).scalars().all()

    inter_stmt = select(BusinessInteraction).where(
        BusinessInteraction.organization_id == ctx.organization.id
    )
    if visible_ids is not None:
        inter_stmt = inter_stmt.where(BusinessInteraction.employee_id.in_(visible_ids))
    interactions = (await db.execute(inter_stmt)).scalars().all()

    fu_stmt = select(ClientFollowup).where(ClientFollowup.organization_id == ctx.organization.id)
    if visible_ids is not None:
        fu_stmt = fu_stmt.where(ClientFollowup.assigned_to_user_id.in_(visible_ids))
    followups = (await db.execute(fu_stmt)).scalars().all()

    now = utc_now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    total_owned = len(leads)
    total_assigned = sum(1 for l in leads if l.assigned_to_user_id is not None)
    clients_contacted = len({i.business_id for i in interactions})
    successful_connections = sum(
        1 for i in interactions if i.contact_outcome in ("Connected", "Interested")
    )
    interested_clients = sum(1 for l in leads if l.lead_status == "Interested")
    converted_leads = sum(1 for l in leads if l.lead_status == "Converted")
    not_interested_leads = sum(1 for l in leads if l.lead_status == "Not Interested")
    pending_followups = sum(1 for f in followups if f.status == "Pending")
    overdue_followups = sum(
        1
        for f in followups
        if f.status == "Pending"
        and (
            f.scheduled_at.replace(tzinfo=timezone.utc)
            if f.scheduled_at.tzinfo is None
            else f.scheduled_at
        )
        < today_start
    )

    employee_breakdown: list[dict[str, Any]] = []
    if ctx.role.lower() in ("admin", "root_admin", "manager"):
        emp_ids = sorted(
            {l.assigned_to_user_id for l in leads if l.assigned_to_user_id}
            | {i.employee_id for i in interactions if i.employee_id}
            | {f.assigned_to_user_id for f in followups if f.assigned_to_user_id}
        )
        if emp_ids:
            u_rows = (await db.execute(select(User).where(User.id.in_(emp_ids)))).scalars().all()
            from app.core.profile_crypto import decode_value
            u_map = {u.id: decode_value(u.full_name) or u.full_name or u.email for u in u_rows}
            for eid in emp_ids:
                e_leads = [l for l in leads if l.assigned_to_user_id == eid]
                e_inters = [i for i in interactions if i.employee_id == eid]
                e_fus = [f for f in followups if f.assigned_to_user_id == eid]
                employee_breakdown.append(
                    {
                        "user_id": eid,
                        "name": u_map.get(eid, eid),
                        "owned_leads": len(e_leads),
                        "clients_contacted": len({i.business_id for i in e_inters}),
                        "successful_connections": sum(
                            1 for i in e_inters if i.contact_outcome in ("Connected", "Interested")
                        ),
                        "pending_followups": sum(1 for f in e_fus if f.status == "Pending"),
                        "converted_leads": sum(1 for l in e_leads if l.lead_status == "Converted"),
                    }
                )

    return {
        "total_owned_leads": total_owned,
        "total_assigned_leads": total_assigned,
        "clients_contacted": clients_contacted,
        "successful_connections": successful_connections,
        "interested_clients": interested_clients,
        "pending_followups": pending_followups,
        "overdue_followups": overdue_followups,
        "converted_leads": converted_leads,
        "not_interested_leads": not_interested_leads,
        "employee_breakdown": employee_breakdown,
    }


@router.get("/monitoring/employees")
async def list_monitoring_employees(
    search: Optional[str] = None,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    if ctx.role.lower() not in ("admin", "root_admin", "manager"):
        raise HTTPException(status_code=403, detail="Only Managers, Admins, and Root Admin can monitor employees")

    from app.core.profile_crypto import decode_value
    from app.models.auth import OrganizationMember
    from app.models.staff import StaffProfile

    visible_ids = await get_visible_user_ids(db, ctx.user, ctx.organization.id, ctx.role)
    stmt = (
        select(User, OrganizationMember.role)
        .join(OrganizationMember, OrganizationMember.user_id == User.id)
        .where(OrganizationMember.organization_id == ctx.organization.id)
    )
    if visible_ids is not None:
        stmt = stmt.where(User.id.in_(visible_ids))

    rows = (await db.execute(stmt)).all()
    staff_rows = (
        await db.execute(
            select(StaffProfile.email, StaffProfile.record_code).where(
                StaffProfile.organization_id == ctx.organization.id
            )
        )
    ).all()
    code_by_email = {e.lower(): c for e, c in staff_rows if e and c}

    term = (search or "").strip().lower()
    result = []
    for u, role in rows:
        name = decode_value(u.full_name) or u.full_name or u.email
        emp_code = code_by_email.get((u.email or "").lower(), "")
        if term and term not in name.lower() and term not in emp_code.lower() and term not in (u.email or "").lower():
            continue
        result.append(
            {
                "user_id": u.id,
                "name": name,
                "email": u.email,
                "employee_id": emp_code,
                "role": role,
            }
        )
    return result


@router.get("/monitoring/employee/{employee_user_id}")
async def get_employee_lead_monitoring(
    employee_user_id: str,
    saved_filter: str = Query(default="all"),
    status_filter: Optional[str] = None,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if ctx.role.lower() not in ("admin", "root_admin", "manager"):
        raise HTTPException(status_code=403, detail="Access denied")

    visible_ids = await get_visible_user_ids(db, ctx.user, ctx.organization.id, ctx.role)
    if visible_ids is not None and employee_user_id not in visible_ids:
        raise HTTPException(status_code=403, detail="You are not authorized to monitor this employee")

    biz_rows = (
        await db.execute(
            select(Business).where(
                Business.organization_id == ctx.organization.id,
                Business.assigned_to_user_id == employee_user_id,
            ).order_by(Business.discovered_at.desc())
        )
    ).scalars().all()

    biz_ids = [b.id for b in biz_rows]
    lead_map: dict[str, LeadOwnership] = {}
    if biz_ids:
        for l in (
            await db.execute(select(LeadOwnership).where(LeadOwnership.business_id.in_(biz_ids)))
        ).scalars().all():
            lead_map[l.business_id] = l

    items = []
    summary = {"discovered": len(biz_rows), "saved": 0, "assigned": len(biz_rows), "converted": 0, "pending": 0}
    for b in biz_rows:
        l = lead_map.get(b.id)
        l_status = l.lead_status if l else "New Lead"
        is_saved = bool(b.is_monitored)
        if is_saved:
            summary["saved"] += 1
        if l_status == "Converted":
            summary["converted"] += 1
        if l_status in ("New Lead", "Assigned", "Contact Attempted", "Follow-Up Required"):
            summary["pending"] += 1

        if saved_filter == "saved" and not is_saved:
            continue
        if saved_filter == "unsaved" and is_saved:
            continue
        if status_filter and l_status != status_filter:
            continue

        items.append(
            {
                "business_id": b.id,
                "business_name": b.name,
                "city": b.city,
                "category": b.category,
                "is_saved": is_saved,
                "lead_status": l_status,
                "discovered_at": _iso(b.discovered_at),
            }
        )

    return {"summary": summary, "items": items}


@router.post("/businesses/{business_id}/save")
async def save_business_lead(
    business_id: str,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    biz_res = await db.execute(
        select(Business).where(
            Business.id == business_id,
            Business.organization_id == ctx.organization.id,
        )
    )
    business = biz_res.scalar_one_or_none()
    if not business:
        raise HTTPException(status_code=404, detail="Business not found")

    if not await can_access_business(db, ctx.user, ctx.organization.id, ctx.role, business):
        raise HTTPException(status_code=403, detail="Only the lead owner or authorized officer can save this lead")

    if not business.is_monitored:
        business.is_monitored = True
        business.monitoring_stage = business.monitoring_stage or "working"
        business.monitored_at = business.monitored_at or utc_now()

    await ensure_lead_ownership(
        db,
        business,
        created_by_user_id=business.assigned_to_user_id or ctx.user.id,
        assigned_to_user_id=business.assigned_to_user_id or ctx.user.id,
    )
    await db.commit()
    return {"business_id": business.id, "is_saved": True}


@router.post("/clear-unsaved")
async def clear_unsaved_search_results(
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Remove only the logged-in user's unsaved businesses that have no CRM interactions or follow-ups."""
    candidates = (
        await db.execute(
            select(Business).where(
                Business.organization_id == ctx.organization.id,
                Business.assigned_to_user_id == ctx.user.id,
                Business.is_monitored.is_(False),
            )
        )
    ).scalars().all()

    if not candidates:
        return {"cleared": 0}

    cand_ids = [b.id for b in candidates]
    protected_ids = set(
        (
            await db.execute(
                select(BusinessInteraction.business_id).where(
                    BusinessInteraction.business_id.in_(cand_ids)
                )
            )
        ).scalars().all()
    ) | set(
        (
            await db.execute(
                select(ClientFollowup.business_id).where(
                    ClientFollowup.business_id.in_(cand_ids)
                )
            )
        ).scalars().all()
    )

    cleared = 0
    for b in candidates:
        if b.id in protected_ids:
            continue
        await db.delete(b)
        cleared += 1

    await db.commit()
    return {"cleared": cleared}


@router.post("/businesses/{business_id}/save")
async def save_business_lead(
    business_id: str,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    biz_res = await db.execute(
        select(Business).where(
            Business.id == business_id,
            Business.organization_id == ctx.organization.id,
        )
    )
    business = biz_res.scalar_one_or_none()
    if not business:
        raise HTTPException(status_code=404, detail="Business not found")

    if not await can_access_business(db, ctx.user, ctx.organization.id, ctx.role, business):
        raise HTTPException(status_code=403, detail="Only the lead owner or authorized officer can save this lead")

    if not business.is_monitored:
        business.is_monitored = True
        business.monitoring_stage = business.monitoring_stage or "working"
        business.monitored_at = business.monitored_at or utc_now()

    await ensure_lead_ownership(
        db,
        business,
        created_by_user_id=business.assigned_to_user_id or ctx.user.id,
        assigned_to_user_id=business.assigned_to_user_id or ctx.user.id,
    )
    await db.commit()
    return {"business_id": business.id, "is_saved": True}


@router.post("/clear-unsaved")
async def clear_unsaved_search_results(
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Remove only the logged-in user's unsaved businesses that have no CRM interactions or follow-ups."""
    candidates = (
        await db.execute(
            select(Business).where(
                Business.organization_id == ctx.organization.id,
                Business.assigned_to_user_id == ctx.user.id,
                Business.is_monitored.is_(False),
            )
        )
    ).scalars().all()

    if not candidates:
        return {"cleared": 0}

    cand_ids = [b.id for b in candidates]
    protected_ids = set(
        (
            await db.execute(
                select(BusinessInteraction.business_id).where(
                    BusinessInteraction.business_id.in_(cand_ids)
                )
            )
        ).scalars().all()
    ) | set(
        (
            await db.execute(
                select(ClientFollowup.business_id).where(
                    ClientFollowup.business_id.in_(cand_ids)
                )
            )
        ).scalars().all()
    )

    cleared = 0
    for b in candidates:
        if b.id in protected_ids:
            continue
        await db.delete(b)
        cleared += 1

    await db.commit()
    return {"cleared": cleared}
