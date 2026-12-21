from collections import Counter
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentContext, get_current_context
from app.services.lead_crm import get_visible_user_ids
from app.db.session import get_db
from app.models.audit import BusinessScore, WebsiteAudit, WebsiteFinding
from app.models.business import Business, BusinessWebsite

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/summary")
async def get_dashboard_summary(
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    org_id = ctx.organization.id

    biz_stmt = select(Business).where(Business.organization_id == org_id)
    visible_ids = await get_visible_user_ids(db, ctx.user, org_id, ctx.role)
    if visible_ids is not None:
        biz_stmt = biz_stmt.where(Business.assigned_to_user_id.in_(visible_ids))

    businesses = list((await db.execute(biz_stmt)).scalars().all())
    biz_ids = [b.id for b in businesses]

    websites_by_biz: dict[str, BusinessWebsite] = {}
    if biz_ids:
        bw_rows = (
            await db.execute(
                select(BusinessWebsite).where(BusinessWebsite.business_id.in_(biz_ids))
            )
        ).scalars().all()
        websites_by_biz = {bw.business_id: bw for bw in bw_rows}

    class_counts: Counter[str] = Counter()
    with_website = 0
    without_website = 0
    missing_contact = 0

    for b in businesses:
        if not b.primary_phone or not b.primary_email:
            missing_contact += 1
        bw = websites_by_biz.get(b.id)
        cls = bw.classification if bw else ("Pending Audit" if b.website_url else "No Website")
        class_counts[cls] += 1
        if cls == "No Website":
            without_website += 1
        else:
            with_website += 1

    # Latest audits & findings
    recent_audits_rows = list(
        (
            await db.execute(
                select(WebsiteAudit)
                .where(WebsiteAudit.organization_id == org_id)
                .order_by(WebsiteAudit.audited_at.desc())
                .limit(10)
            )
        )
        .scalars()
        .all()
    )

    biz_by_id = {b.id: b for b in businesses}

    # Gather latest scores & findings per business
    ssl_issues_count = 0
    seo_issues_count = 0
    high_opp_leads: list[dict[str, Any]] = []
    severity_counts: Counter[str] = Counter()

    for b in businesses:
        latest_score = (
            await db.execute(
                select(BusinessScore)
                .where(BusinessScore.business_id == b.id)
                .order_by(BusinessScore.calculated_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        latest_audit = (
            await db.execute(
                select(WebsiteAudit)
                .where(WebsiteAudit.business_id == b.id)
                .order_by(WebsiteAudit.audited_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

        if latest_audit is not None:
            findings = list(
                (
                    await db.execute(
                        select(WebsiteFinding).where(WebsiteFinding.audit_id == latest_audit.id)
                    )
                )
                .scalars()
                .all()
            )
            has_sec = any(f.category == "security" for f in findings)
            has_seo = any(f.category == "seo" for f in findings)
            if has_sec:
                ssl_issues_count += 1
            if has_seo:
                seo_issues_count += 1
            for f in findings:
                severity_counts[f.severity] += 1

        if latest_score is not None:
            tb = latest_score.technical_breakdown or {}
            tech_raw = (
                float(tb["raw_score"])
                if isinstance(tb, dict) and tb.get("raw_score") is not None and tb.get("maximum_score") == 65
                else (float(latest_score.technical_health_score) / 100.0) * 65.0
            )
            opp_raw = (
                float(tb["opportunity_raw"])
                if isinstance(tb, dict) and tb.get("opportunity_raw") is not None and tb.get("opportunity_max") == 65
                else (float(latest_score.opportunity_score) / 100.0) * 65.0
            )
            tech_disp = min(65, int(round(tech_raw)))
            opp_disp = min(65, int(round(opp_raw)))
            if opp_disp >= 30:
                bw = websites_by_biz.get(b.id)
                high_opp_leads.append(
                    {
                        "business_id": b.id,
                        "name": b.name,
                        "category": b.category,
                        "city": b.city,
                        "classification": bw.classification if bw else "Unknown",
                        "technical_health_score": tech_disp,
                        "opportunity_score": opp_disp,
                    }
                )

    high_opp_leads.sort(key=lambda x: x["opportunity_score"], reverse=True)

    return {
        "kpis": {
            "total_businesses": len(businesses),
            "with_website": with_website,
            "without_website": without_website,
            "https_websites": class_counts.get("HTTPS Website", 0),
            "http_only_websites": class_counts.get("HTTP Only", 0),
            "unreachable_websites": (
                class_counts.get("Website Unreachable", 0)
                + class_counts.get("DNS Error", 0)
                + class_counts.get("Server Error", 0)
            ),
            "ssl_issues": ssl_issues_count,
            "seo_issues": seo_issues_count,
            "missing_contact_info": missing_contact,
            "high_opportunity_businesses": len(high_opp_leads),
        },
        "website_classification_chart": [
            {"name": k, "value": v} for k, v in class_counts.items()
        ],
        "finding_severity_chart": [
            {"name": sev, "value": severity_counts.get(sev, 0)}
            for sev in ("Critical", "High", "Medium", "Low", "Informational")
        ],
        "top_opportunity_leads": high_opp_leads[:8],
        "recent_audits": [
            {
                "audit_id": a.id,
                "business_id": a.business_id,
                "business_name": biz_by_id[a.business_id].name if a.business_id in biz_by_id else "Unknown",
                "classification": a.classification,
                "http_status": a.http_status,
                "response_time_ms": a.response_time_ms,
                "audited_at": a.audited_at,
            }
            for a in recent_audits_rows
        ],
    }
