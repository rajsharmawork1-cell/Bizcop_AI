import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import CurrentContext, get_current_context, require_roles
from app.core.profile_crypto import decode_value
from app.core.roles import EDITOR_ROLES
from app.db.session import get_db
from app.intelligence.master_summary import build_master_fields
from app.intelligence.social_averages import load_business_social_and_combined_summary
from app.models.audit import (
    AIReport,
    AuditHistory,
    BusinessScore,
    ExportRecord,
    SEOAudit,
    SSLAudit,
    WebsiteAudit,
    WebsiteFinding,
)
from app.models.auth import User
from app.models.business import Business, BusinessWebsite
from app.models.social import AdvertisingAudit
from app.reports.excel_exporter import generate_excel_workbook
from app.reports.pdf_exporter import generate_pdf_report
from app.schemas.audit import ExportFilterRequest
from app.services.activity import log_activity

router = APIRouter(prefix="/reports", tags=["Reports & Exports"])


async def _load_filtered_businesses(
    db: AsyncSession, organization_id: str, filters: ExportFilterRequest
) -> list[Business]:
    stmt = select(Business).where(Business.organization_id == organization_id)
    if filters.business_id:
        stmt = stmt.where(Business.id == filters.business_id)
    if filters.category:
        stmt = stmt.where(Business.category.ilike(f"%{filters.category.strip()}%"))
    if filters.search:
        like = f"%{filters.search.strip()}%"
        stmt = stmt.where(Business.name.ilike(like))
    return list((await db.execute(stmt.order_by(Business.discovered_at.desc()))).scalars().all())


@router.post("/export/excel")
async def export_excel_report(
    filters: ExportFilterRequest,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    businesses = await _load_filtered_businesses(db, ctx.organization.id, filters)
    business_rows: list[dict[str, Any]] = []
    security_issue_rows: list[dict[str, Any]] = []
    seo_issue_rows: list[dict[str, Any]] = []
    intelligence_rows: list[dict[str, Any]] = []
    history_rows: list[dict[str, Any]] = []

    for biz in businesses:
        bw = (
            await db.execute(select(BusinessWebsite).where(BusinessWebsite.business_id == biz.id))
        ).scalar_one_or_none()
        classification = bw.classification if bw else ("Pending Audit" if biz.website_url else "No Website")
        if filters.classification and classification != filters.classification:
            continue

        score = (
            await db.execute(
                select(BusinessScore)
                .where(BusinessScore.business_id == biz.id)
                .order_by(BusinessScore.calculated_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if (
            filters.min_opportunity_score is not None
            and (score is None or score.opportunity_score < filters.min_opportunity_score)
        ):
            continue

        latest_audit = (
            await db.execute(
                select(WebsiteAudit)
                .where(WebsiteAudit.business_id == biz.id)
                .order_by(WebsiteAudit.audited_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

        findings: list[WebsiteFinding] = []
        ssl_audit = None
        seo_audit = None
        if latest_audit is not None:
            ssl_audit = (
                await db.execute(select(SSLAudit).where(SSLAudit.audit_id == latest_audit.id))
            ).scalar_one_or_none()
            seo_audit = (
                await db.execute(select(SEOAudit).where(SEOAudit.audit_id == latest_audit.id))
            ).scalar_one_or_none()
            findings = list(
                (await db.execute(select(WebsiteFinding).where(WebsiteFinding.audit_id == latest_audit.id)))
                .scalars()
                .all()
            )
            for f in findings:
                row = {
                    "Business Name": biz.name,
                    "Website": biz.website_url or "",
                    "Severity": f.severity,
                    "Code": f.code,
                    "Title": f.title,
                    "Evidence": f.evidence,
                    "Recommendation": f.recommendation,
                    "Detected At": f.detected_at.strftime("%Y-%m-%d %H:%M"),
                }
                if f.category == "security":
                    security_issue_rows.append(row)
                elif f.category == "seo":
                    seo_issue_rows.append(row)

        master = build_master_fields(
            biz=biz,
            website=bw,
            latest_audit=latest_audit,
            ssl_audit=ssl_audit,
            seo_audit=seo_audit,
            findings=findings,
            score=score,
        )
        location_str = ", ".join(
            p for p in [biz.address, biz.locality, biz.city, biz.state, biz.country] if p
        )

        assigned_name = ""
        if biz.assigned_to_user_id:
            au = (await db.execute(select(User).where(User.id == biz.assigned_to_user_id))).scalar_one_or_none()
            assigned_name = decode_value(au.full_name) if au else ""

        combined_summary, dp_score = await load_business_social_and_combined_summary(
            db, biz.id, score
        )
        meta_ad_row = (
            await db.execute(
                select(AdvertisingAudit)
                .where(
                    AdvertisingAudit.business_id == biz.id,
                    AdvertisingAudit.platform == "meta_ads",
                )
                .order_by(AdvertisingAudit.observed_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        google_ad_row = (
            await db.execute(
                select(AdvertisingAudit)
                .where(
                    AdvertisingAudit.business_id == biz.id,
                    AdvertisingAudit.platform == "google_ads",
                )
                .order_by(AdvertisingAudit.observed_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

        business_rows.append(
            {
                "Business ID": biz.id,
                "Company Name": biz.name,
                "Category": biz.category,
                "Has Website": master["has_website"],
                "Website Classification": classification,
                "Website": biz.website_url or "",
                "Website Accuracy (%)": master["website_accuracy"],
                "Changes To Be Done": master["changes_needed"],
                "SSL Certified": master["ssl_certified"],
                "Email ID": biz.primary_email or "",
                "Contact Number": biz.primary_phone or "",
                "Location": location_str,
                "Business Status": biz.business_status,
                "Established Year": biz.established_year if biz.established_year else "Not Listed (GBP API omits historical founding date)",
                "Google Rating / Reviews": (
                    f"{biz.google_rating} ({biz.google_review_count or 0} reviews)"
                    if biz.google_rating is not None
                    else "N/A"
                ),
                "Map Authenticity Status": biz.authenticity_status,
                "Suspicious / Authenticity Signals": "; ".join(biz.authenticity_signals or []) or "No risk signals flagged",
                "Website Activity": master["website_activity"],
                "Extra Details (Tips & Whom to Contact)": master["extra_details_tips"],
                "Company Bio Description": master["company_bio"],
                "Tech Health Actual (/65)": (
                    f"{combined_summary['technical_health_raw']}/65"
                    if combined_summary["technical_health_raw"] is not None
                    else ""
                ),
                "Tech Health (/100)": combined_summary["technical_health_display"],
                "Opportunity Score": combined_summary["opportunity_display"],
                "Social Score (/100)": combined_summary["social_score_display"],
                "Social Actual (/65)": f"{dp_score.raw_score}/65" if dp_score else "",
                "Combined Avg (/65)": (
                    f"{combined_summary['combined_average_raw']}/65"
                    if combined_summary["combined_average_raw"] is not None
                    else ""
                ),
                "Combined Avg (/100)": combined_summary["combined_average_display"],
                "Instagram Status": combined_summary["social_averages"]["instagram_status"],
                "Social Avg Completeness (%)": combined_summary["social_averages"]["avg_completeness_pct"],
                "Meta Ads Status": meta_ad_row.ad_status if meta_ad_row else "Not Checked",
                "Google Ads Status": google_ad_row.ad_status if google_ad_row else "Not Checked",
                "Assigned To": assigned_name or "Unassigned",
                "Verification Status": biz.verification_status,
                "Follow-up Status": biz.followup_status,
                "Last Audited": latest_audit.audited_at.strftime("%Y-%m-%d %H:%M") if latest_audit else "",
            }
        )

        ai_rep = (
            await db.execute(
                select(AIReport)
                .where(AIReport.business_id == biz.id)
                .order_by(AIReport.generated_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if ai_rep is not None:
            intelligence_rows.append(
                {
                    "Business Name": biz.name,
                    "Provider": ai_rep.provider,
                    "Confidence": ai_rep.confidence_level,
                    "Overview": ai_rep.business_overview,
                    "Suggested Services": "; ".join(s.get("service", "") for s in (ai_rep.suggested_services or [])),
                    "Next Steps": "; ".join(ai_rep.next_steps or []),
                    "Generated At": ai_rep.generated_at.strftime("%Y-%m-%d %H:%M"),
                }
            )

        hist_list = list(
            (
                await db.execute(
                    select(AuditHistory)
                    .where(AuditHistory.business_id == biz.id)
                    .order_by(AuditHistory.recorded_at.desc())
                    .limit(5)
                )
            )
            .scalars()
            .all()
        )
        for h in hist_list:
            history_rows.append(
                {
                    "Business Name": biz.name,
                    "Previous Status": h.previous_classification or "None",
                    "Current Status": h.current_classification,
                    "Resolved Issues": h.resolved_issues_count,
                    "New Issues": h.new_issues_count,
                    "Recorded At": h.recorded_at.strftime("%Y-%m-%d %H:%M"),
                }
            )

    settings = get_settings()
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    file_name = f"bizscope_intelligence_{ts}_{uuid.uuid4().hex[:6]}.xlsx"
    out_path = Path(settings.EXPORT_STORAGE_DIR) / ctx.organization.id / file_name

    generate_excel_workbook(
        out_path,
        organization_name=ctx.organization.brand_name or ctx.organization.name,
        brand_email=ctx.organization.brand_email or "",
        brand_phone=ctx.organization.brand_phone or "",
        business_rows=business_rows,
        security_issue_rows=security_issue_rows,
        seo_issue_rows=seo_issue_rows,
        intelligence_rows=intelligence_rows,
        history_rows=history_rows,
    )

    exp = ExportRecord(
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        export_type="excel",
        file_name=file_name,
        file_path=str(out_path),
        filters_applied=filters.model_dump(),
        row_count=len(business_rows),
    )
    db.add(exp)
    await log_activity(
        db,
        action="report.export_excel",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        details={"rows": len(business_rows), "file_name": file_name},
    )
    await db.commit()

    return FileResponse(
        path=out_path,
        filename=file_name,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


async def build_business_pdf_payload_item(db: AsyncSession, biz: Business) -> tuple[dict[str, Any], str]:
    bw = (
        await db.execute(select(BusinessWebsite).where(BusinessWebsite.business_id == biz.id))
    ).scalar_one_or_none()
    classification = bw.classification if bw else ("Pending Audit" if biz.website_url else "No Website")

    score = (
        await db.execute(
            select(BusinessScore)
            .where(BusinessScore.business_id == biz.id)
            .order_by(BusinessScore.calculated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    latest_audit = (
        await db.execute(
            select(WebsiteAudit)
            .where(WebsiteAudit.business_id == biz.id)
            .order_by(WebsiteAudit.audited_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    findings = []
    if latest_audit is not None:
        findings = [
            {
                "severity": f.severity,
                "category": f.category,
                "title": f.title,
                "evidence": f.evidence,
            }
            for f in (
                await db.execute(
                    select(WebsiteFinding).where(WebsiteFinding.audit_id == latest_audit.id)
                )
            )
            .scalars()
            .all()
        ]
    ai_rep = (
        await db.execute(
            select(AIReport)
            .where(AIReport.business_id == biz.id)
            .order_by(AIReport.generated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    pdf_summary, _ = await load_business_social_and_combined_summary(db, biz.id, score)
    item = {
        "business": {
            "name": biz.name,
            "category": biz.category,
            "address": biz.address,
            "city": biz.city,
            "country": biz.country,
            "primary_phone": biz.primary_phone,
            "primary_email": biz.primary_email,
            "website_url": biz.website_url,
            "website_classification": classification,
        },
        "scores": {
            "technical_health_score": pdf_summary["technical_health_display"],
            "opportunity_score": pdf_summary["opportunity_display"],
        }
        if score
        else None,
        "findings": findings,
        "ai_report": {
            "provider": ai_rep.provider,
            "business_overview": ai_rep.business_overview,
            "suggested_services": ai_rep.suggested_services,
        }
        if ai_rep
        else None,
    }
    return item, classification


async def create_business_audit_pdf_export(
    db: AsyncSession,
    *,
    biz: Business,
    organization: Any,
    user_id: str,
) -> tuple[ExportRecord, Path]:
    item, _ = await build_business_pdf_payload_item(db, biz)
    settings = get_settings()
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    safe_name = "".join(c if c.isalnum() else "_" for c in biz.name.lower()).strip("_")[:32] or "client"
    file_name = f"bizscope_audit_{safe_name}_{ts}_{uuid.uuid4().hex[:6]}.pdf"
    out_path = Path(settings.EXPORT_STORAGE_DIR) / organization.id / file_name

    generate_pdf_report(
        out_path,
        organization_name=organization.brand_name or organization.name,
        brand_email=organization.brand_email or "",
        brand_phone=organization.brand_phone or "",
        brand_footer=organization.brand_footer or "",
        businesses_payload=[item],
    )
    exp = ExportRecord(
        organization_id=organization.id,
        user_id=user_id,
        export_type="pdf",
        file_name=file_name,
        file_path=str(out_path),
        filters_applied={"business_id": biz.id},
        row_count=1,
    )
    db.add(exp)
    await db.flush()
    return exp, out_path


@router.post("/export/pdf")
async def export_pdf_report(
    filters: ExportFilterRequest,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    businesses = await _load_filtered_businesses(db, ctx.organization.id, filters)
    payload_items: list[dict[str, Any]] = []

    for biz in businesses[:25]:
        item, classification = await build_business_pdf_payload_item(db, biz)
        if filters.classification and classification != filters.classification:
            continue
        payload_items.append(item)

    settings = get_settings()
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    file_name = f"bizscope_report_{ts}_{uuid.uuid4().hex[:6]}.pdf"
    out_path = Path(settings.EXPORT_STORAGE_DIR) / ctx.organization.id / file_name

    generate_pdf_report(
        out_path,
        organization_name=ctx.organization.brand_name or ctx.organization.name,
        brand_email=ctx.organization.brand_email or "",
        brand_phone=ctx.organization.brand_phone or "",
        brand_footer=ctx.organization.brand_footer or "",
        businesses_payload=payload_items,
    )

    exp = ExportRecord(
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        export_type="pdf",
        file_name=file_name,
        file_path=str(out_path),
        filters_applied=filters.model_dump(),
        row_count=len(payload_items),
    )
    db.add(exp)
    await log_activity(
        db,
        action="report.export_pdf",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        details={"businesses": len(payload_items), "file_name": file_name},
    )
    await db.commit()

    return FileResponse(path=out_path, filename=file_name, media_type="application/pdf")


@router.get("/history")
async def list_export_history(
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = list(
        (
            await db.execute(
                select(ExportRecord)
                .where(ExportRecord.organization_id == ctx.organization.id)
                .order_by(ExportRecord.created_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": r.id,
            "export_type": r.export_type,
            "file_name": r.file_name,
            "row_count": r.row_count,
            "filters_applied": r.filters_applied,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.get("/download/{export_id}")
async def download_export(
    export_id: str,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    rec = (
        await db.execute(
            select(ExportRecord).where(
                ExportRecord.id == export_id,
                ExportRecord.organization_id == ctx.organization.id,
            )
        )
    ).scalar_one_or_none()
    if rec is None:
        raise HTTPException(status_code=404, detail="Export record not found")
    path = Path(rec.file_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Export file is no longer on storage")
    media = (
        "application/pdf"
        if rec.export_type == "pdf"
        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    return FileResponse(path=path, filename=rec.file_name, media_type=media)


class BulkDeleteExportsRequest(BaseModel):
    export_ids: list[str] = Field(min_length=1, max_length=200)


@router.post("/bulk-delete")
async def bulk_delete_exports(
    payload: BulkDeleteExportsRequest,
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    rows = list(
        (
            await db.execute(
                select(ExportRecord).where(
                    ExportRecord.organization_id == ctx.organization.id,
                    ExportRecord.id.in_(payload.export_ids),
                )
            )
        )
        .scalars()
        .all()
    )
    for row in rows:
        try:
            p = Path(row.file_path)
            if p.exists():
                p.unlink()
        except OSError:
            pass

    res = await db.execute(
        delete(ExportRecord).where(
            ExportRecord.organization_id == ctx.organization.id,
            ExportRecord.id.in_(payload.export_ids),
        )
    )
    deleted_count = int(res.rowcount or 0)
    await log_activity(
        db,
        action="report.bulk_deleted",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        details={"deleted_count": deleted_count},
    )
    await db.commit()
    return {"deleted_count": deleted_count}
