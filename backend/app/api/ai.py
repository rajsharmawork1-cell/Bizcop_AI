import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.engine import generate_business_intelligence
from app.api.reports import create_business_audit_pdf_export
from app.core.config import get_settings
from app.core.deps import CurrentContext, get_current_context, require_roles
from app.core.profile_crypto import decode_profile_dict
from app.core.roles import EDITOR_ROLES
from app.db.session import get_db
from app.intelligence.social_averages import load_business_social_and_combined_summary
from app.models.audit import (
    AIReport,
    BusinessScore,
    SEOAudit,
    SSLAudit,
    WebsiteAudit,
    WebsiteFinding,
)
from app.models.business import Business, BusinessSource, BusinessWebsite
from app.services.activity import log_activity, record_usage
from app.services.client_outreach import (
    build_client_pitch_email,
    send_smtp_email_with_attachment,
)

router = APIRouter(prefix="/ai", tags=["AI Business Intelligence"])


def _report_to_dict(r: AIReport) -> dict[str, Any]:
    return {
        "id": r.id,
        "business_id": r.business_id,
        "provider": r.provider,
        "model_name": r.model_name,
        "business_overview": r.business_overview,
        "verified_company_info": r.verified_company_info,
        "digital_presence_summary": r.digital_presence_summary,
        "website_health_summary": r.website_health_summary,
        "main_problems": r.main_problems,
        "improvement_opportunities": r.improvement_opportunities,
        "suggested_services": r.suggested_services,
        "next_steps": r.next_steps,
        "followup_message_draft": r.followup_message_draft,
        "confidence_level": r.confidence_level,
        "evidence_references": r.evidence_references,
        "generated_at": r.generated_at,
    }


@router.post("/{business_id}/generate")
async def generate_ai_report(
    business_id: str,
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    biz = (
        await db.execute(
            select(Business).where(
                Business.id == business_id,
                Business.organization_id == ctx.organization.id,
            )
        )
    ).scalar_one_or_none()
    if biz is None:
        raise HTTPException(status_code=404, detail="Business not found")

    sources = list(
        (await db.execute(select(BusinessSource).where(BusinessSource.business_id == biz.id)))
        .scalars()
        .all()
    )
    bw = (
        await db.execute(select(BusinessWebsite).where(BusinessWebsite.business_id == biz.id))
    ).scalar_one_or_none()
    latest_audit = (
        await db.execute(
            select(WebsiteAudit)
            .where(WebsiteAudit.business_id == biz.id)
            .order_by(WebsiteAudit.audited_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    latest_score = (
        await db.execute(
            select(BusinessScore)
            .where(BusinessScore.business_id == biz.id)
            .order_by(BusinessScore.calculated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    ssl_audit = None
    seo_audit = None
    findings: list[WebsiteFinding] = []
    if latest_audit is not None:
        ssl_audit = (
            await db.execute(select(SSLAudit).where(SSLAudit.audit_id == latest_audit.id))
        ).scalar_one_or_none()
        seo_audit = (
            await db.execute(select(SEOAudit).where(SEOAudit.audit_id == latest_audit.id))
        ).scalar_one_or_none()
        findings = list(
            (
                await db.execute(
                    select(WebsiteFinding).where(WebsiteFinding.audit_id == latest_audit.id)
                )
            )
            .scalars()
            .all()
        )

    context = {
        "business": {
            "id": biz.id,
            "name": biz.name,
            "category": biz.category,
            "address": biz.address,
            "locality": biz.locality,
            "city": biz.city,
            "state": biz.state,
            "country": biz.country,
            "primary_phone": biz.primary_phone,
            "primary_email": biz.primary_email,
            "website_url": biz.website_url,
            "verification_status": biz.verification_status,
        },
        "sources": [
            {"source_name": s.source_name, "source_record_url": s.source_record_url}
            for s in sources
        ],
        "website": {
            "classification": bw.classification if bw else ("Pending Audit" if biz.website_url else "No Website"),
            "http_status": latest_audit.http_status if latest_audit else None,
        },
        "ssl": {
            "has_https": ssl_audit.has_https,
            "certificate_valid": ssl_audit.certificate_valid,
            "expires_at": ssl_audit.expires_at.isoformat() if ssl_audit and ssl_audit.expires_at else None,
        }
        if ssl_audit
        else None,
        "seo": {
            "page_title": seo_audit.page_title,
            "meta_description": seo_audit.meta_description,
            "has_mobile_viewport": seo_audit.has_mobile_viewport,
        }
        if seo_audit
        else None,
        "findings": [
            {
                "code": f.code,
                "title": f.title,
                "severity": f.severity,
                "evidence": f.evidence,
                "source_url": f.source_url,
            }
            for f in findings
        ],
        "scores": {
            "technical_health_score": latest_score.technical_health_score,
            "opportunity_score": latest_score.opportunity_score,
        }
        if latest_score
        else None,
    }

    generated = await generate_business_intelligence(context)
    report = AIReport(
        business_id=biz.id,
        organization_id=ctx.organization.id,
        **generated,
    )
    db.add(report)
    await record_usage(db, organization_id=ctx.organization.id, metric_name="ai_report", quantity=1)
    await log_activity(
        db,
        action="ai.report_generated",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        resource_type="ai_report",
        resource_id=biz.id,
        details={"provider": generated["provider"]},
    )
    await db.commit()
    await db.refresh(report)
    return _report_to_dict(report)


@router.get("/{business_id}/report")
async def get_latest_ai_report(
    business_id: str,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    biz = (
        await db.execute(
            select(Business).where(
                Business.id == business_id,
                Business.organization_id == ctx.organization.id,
            )
        )
    ).scalar_one_or_none()
    if biz is None:
        raise HTTPException(status_code=404, detail="Business not found")

    report = (
        await db.execute(
            select(AIReport)
            .where(AIReport.business_id == biz.id)
            .order_by(AIReport.generated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if report is None:
        return {"business_id": biz.id, "report": None}
    return _report_to_dict(report)


class SendClientEmailRequest(BaseModel):
    to_email: EmailStr
    subject: str = Field(min_length=3, max_length=300)
    body: str = Field(min_length=10, max_length=10000)
    attach_report: bool = True
    mark_contacted: bool = True


@router.get("/{business_id}/email-draft")
async def draft_client_outreach_email(
    business_id: str,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    biz = (
        await db.execute(
            select(Business).where(
                Business.id == business_id,
                Business.organization_id == ctx.organization.id,
            )
        )
    ).scalar_one_or_none()
    if biz is None:
        raise HTTPException(status_code=404, detail="Business not found")

    bw = (
        await db.execute(select(BusinessWebsite).where(BusinessWebsite.business_id == biz.id))
    ).scalar_one_or_none()
    classification = bw.classification if bw else ("Pending Audit" if biz.website_url else "No Website")

    latest_audit = (
        await db.execute(
            select(WebsiteAudit)
            .where(WebsiteAudit.business_id == biz.id)
            .order_by(WebsiteAudit.audited_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    latest_score = (
        await db.execute(
            select(BusinessScore)
            .where(BusinessScore.business_id == biz.id)
            .order_by(BusinessScore.calculated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    findings: list[dict[str, Any]] = []
    if latest_audit is not None:
        findings = [
            {
                "title": f.title,
                "severity": f.severity,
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

    combined_summary, _ = await load_business_social_and_combined_summary(db, biz.id, latest_score)
    decoded_user = decode_profile_dict(ctx.user.encoded_profile_data, ctx.user.full_name)

    draft = build_client_pitch_email(
        business={
            "name": biz.name,
            "category": biz.category,
            "locality": biz.locality,
            "city": biz.city,
            "state": biz.state,
            "country": biz.country,
            "primary_email": biz.primary_email,
        },
        classification=classification,
        tech_score_display=combined_summary["technical_health_display"],
        findings=findings,
        social_averages=combined_summary["social_averages"],
        agency_name=ctx.organization.brand_name or ctx.organization.name,
        sender_name=decoded_user["full_name"],
        brand_email=ctx.organization.brand_email or "",
        brand_phone=ctx.organization.brand_phone or "",
    )

    settings = get_settings()
    smtp_configured = bool(settings.SMTP_HOST.strip() and (settings.SMTP_FROM_EMAIL or settings.SMTP_USER))
    return {
        "business_id": biz.id,
        "business_name": biz.name,
        "smtp_configured": smtp_configured,
        **draft,
    }


@router.post("/{business_id}/send-email")
async def send_client_outreach_email(
    business_id: str,
    payload: SendClientEmailRequest,
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    biz = (
        await db.execute(
            select(Business).where(
                Business.id == business_id,
                Business.organization_id == ctx.organization.id,
            )
        )
    ).scalar_one_or_none()
    if biz is None:
        raise HTTPException(status_code=404, detail="Business not found")

    attachment_export_id: str | None = None
    attachment_filename: str | None = None
    attachment_path = None

    if payload.attach_report:
        exp, out_path = await create_business_audit_pdf_export(
            db,
            biz=biz,
            organization=ctx.organization,
            user_id=ctx.user.id,
        )
        attachment_export_id = exp.id
        attachment_filename = exp.file_name
        attachment_path = out_path

    settings = get_settings()
    from_email = (settings.SMTP_FROM_EMAIL or settings.SMTP_USER).strip()
    smtp_configured = bool(settings.SMTP_HOST.strip() and from_email)

    if smtp_configured:
        try:
            await asyncio.to_thread(
                send_smtp_email_with_attachment,
                smtp_host=settings.SMTP_HOST.strip(),
                smtp_port=settings.SMTP_PORT,
                smtp_user=settings.SMTP_USER.strip(),
                smtp_password=settings.SMTP_PASSWORD,
                from_email=from_email,
                use_tls=settings.SMTP_USE_TLS,
                to_email=str(payload.to_email),
                subject=payload.subject,
                body=payload.body,
                attachment_path=attachment_path,
                attachment_filename=attachment_filename,
            )
        except Exception as exc:
            await db.rollback()
            raise HTTPException(
                status_code=502,
                detail=f"Failed to send email via SMTP: {exc}",
            ) from exc

        if payload.mark_contacted and biz.followup_status in ("new", "reviewing"):
            biz.followup_status = "contacted"

        await log_activity(
            db,
            action="outreach.email_sent",
            organization_id=ctx.organization.id,
            user_id=ctx.user.id,
            resource_type="business",
            resource_id=biz.id,
            details={"to_email": str(payload.to_email), "attachment": attachment_filename},
        )
        await db.commit()
        return {
            "sent": True,
            "mode": "smtp",
            "message": f"Email sent to {payload.to_email} with audit report attached.",
            "attachment_export_id": attachment_export_id,
            "attachment_filename": attachment_filename,
        }

    # Graceful fallback when SMTP is not configured: save PDF report export for attachment + mailto handoff
    await log_activity(
        db,
        action="outreach.email_prepared",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        resource_type="business",
        resource_id=biz.id,
        details={"to_email": str(payload.to_email), "attachment": attachment_filename},
    )
    await db.commit()
    return {
        "sent": False,
        "mode": "download_and_mailto",
        "message": (
            "SMTP server is not configured in .env yet. Your client Audit Report PDF is ready below — "
            "download it and open your email app to send."
        ),
        "attachment_export_id": attachment_export_id,
        "attachment_filename": attachment_filename,
    }
