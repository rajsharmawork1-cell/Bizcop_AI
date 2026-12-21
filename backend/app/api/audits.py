from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentContext, get_current_context, require_roles
from app.core.rate_limit import scan_rate_limiter
from app.core.roles import EDITOR_ROLES
from app.db.session import AsyncSessionLocal, get_db
from app.models.audit import (
    AuditHistory,
    BackgroundJob,
    Recommendation,
    SEOAudit,
    SSLAudit,
    WebsiteAudit,
    WebsiteFinding,
    WebsitePerformanceReport,
)
from app.models.business import Business
from app.schemas.audit import BatchAuditRequest, RecommendationStatusUpdate
from app.seo.lighthouse_runner import is_lighthouse_cli_available, run_lighthouse_audit
from app.seo.pagespeed_client import run_pagespeed_mobile_and_desktop
from app.services.activity import log_activity
from app.services.audit_runner import run_full_business_audit

router = APIRouter(prefix="/audits", tags=["Website Auditing & Monitoring"])


async def _run_batch_job(job_id: str, organization_id: str, business_ids: list[str]) -> None:
    async with AsyncSessionLocal() as db:
        job = (
            await db.execute(select(BackgroundJob).where(BackgroundJob.id == job_id))
        ).scalar_one_or_none()
        if job is None:
            return
        job.status = "running"
        await db.commit()

        completed = 0
        errors = 0
        for bid in business_ids:
            try:
                biz = (
                    await db.execute(
                        select(Business).where(
                            Business.id == bid, Business.organization_id == organization_id
                        )
                    )
                ).scalar_one_or_none()
                if biz is not None:
                    await run_full_business_audit(db, business=biz, organization_id=organization_id)
                    completed += 1
            except Exception:
                errors += 1
            job.processed_items = completed + errors
            await db.commit()

        job.status = "completed"
        job.result_summary = {"audited": completed, "errors": errors}
        await db.commit()


async def _run_single_audit_job(
    job_id: str,
    business_id: str,
    organization_id: str,
    user_id: str,
) -> None:
    async with AsyncSessionLocal() as db:
        job = (
            await db.execute(select(BackgroundJob).where(BackgroundJob.id == job_id))
        ).scalar_one_or_none()
        if job is None:
            return
        job.status = "running"
        job.result_summary = {"current_step": "Website Audit", "business_id": business_id}
        await db.commit()

        async def _on_progress(step_label: str, info: dict[str, Any]) -> None:
            job.result_summary = {
                **(job.result_summary or {}),
                "current_step": step_label,
                **info,
            }
            await db.commit()

        try:
            biz = (
                await db.execute(
                    select(Business).where(
                        Business.id == business_id,
                        Business.organization_id == organization_id,
                    )
                )
            ).scalar_one_or_none()
            if biz is None:
                job.status = "failed"
                job.error_message = "Business not found"
                await db.commit()
                return

            audit = await run_full_business_audit(
                db,
                business=biz,
                organization_id=organization_id,
                initiated_by=user_id,
                crawl_website=True,
                progress_callback=_on_progress,
            )
            crawl_info = getattr(audit, "_crawl_summary", {}) or {}
            await log_activity(
                db,
                action="audit.run",
                organization_id=organization_id,
                user_id=user_id,
                resource_type="website_audit",
                resource_id=audit.id,
                details={"business_id": biz.id, "classification": audit.classification, **crawl_info},
            )
            job.status = "completed"
            job.processed_items = 1
            job.result_summary = {
                "current_step": "Completed",
                "business_id": biz.id,
                "audit_id": audit.id,
                "classification": audit.classification,
                **crawl_info,
            }
            await db.commit()
        except Exception as exc:
            job.status = "failed"
            job.error_message = str(exc)
            job.result_summary = {
                **(job.result_summary or {}),
                "current_step": "Failed",
            }
            await db.commit()


@router.post("/{business_id}/start")
async def start_queued_business_audit(
    business_id: str,
    background_tasks: BackgroundTasks,
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Queue full Website Audit -> Website Page Discovery -> Social Detection -> Verification -> Activity Audit."""
    scan_rate_limiter.check(f"audit:{ctx.organization.id}")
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

    job = BackgroundJob(
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        job_type="full_website_social_audit",
        status="queued",
        total_items=1,
        processed_items=0,
        result_summary={"current_step": "Queued", "business_id": biz.id},
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)

    background_tasks.add_task(
        _run_single_audit_job,
        job.id,
        biz.id,
        ctx.organization.id,
        ctx.user.id,
    )
    return {
        "job_id": job.id,
        "business_id": biz.id,
        "status": "Queued",
        "current_step": "Queued",
    }


@router.post("/{business_id}/run")
async def run_business_audit_endpoint(
    business_id: str,
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    scan_rate_limiter.check(f"audit:{ctx.organization.id}")

    res = await db.execute(
        select(Business).where(
            Business.id == business_id,
            Business.organization_id == ctx.organization.id,
        )
    )
    biz = res.scalar_one_or_none()
    if biz is None:
        raise HTTPException(status_code=404, detail="Business not found")

    audit = await run_full_business_audit(
        db,
        business=biz,
        organization_id=ctx.organization.id,
        initiated_by=ctx.user.id,
        crawl_website=True,
    )
    crawl_info = getattr(audit, "_crawl_summary", {}) or {}
    await log_activity(
        db,
        action="audit.run",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        resource_type="website_audit",
        resource_id=audit.id,
        details={"business_id": biz.id, "classification": audit.classification, **crawl_info},
    )
    await db.commit()

    return {
        "audit_id": audit.id,
        "business_id": biz.id,
        "status": audit.status,
        "classification": audit.classification,
        "http_status": audit.http_status,
        "response_time_ms": audit.response_time_ms,
        "audited_at": audit.audited_at,
        **crawl_info,
    }


@router.post("/batch")
async def enqueue_batch_audit(
    payload: BatchAuditRequest,
    background_tasks: BackgroundTasks,
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    scan_rate_limiter.check(f"batch_audit:{ctx.organization.id}")

    job = BackgroundJob(
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        job_type="batch_website_audit",
        status="queued",
        total_items=len(payload.business_ids),
        processed_items=0,
    )
    db.add(job)
    await log_activity(
        db,
        action="audit.batch_enqueued",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        resource_type="background_job",
        resource_id=job.id,
        details={"count": len(payload.business_ids)},
    )
    await db.commit()
    await db.refresh(job)

    background_tasks.add_task(_run_batch_job, job.id, ctx.organization.id, payload.business_ids)
    return {
        "job_id": job.id,
        "status": job.status,
        "total_items": job.total_items,
    }


@router.get("/jobs/{job_id}")
async def get_job_status(
    job_id: str,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    job = (
        await db.execute(
            select(BackgroundJob).where(
                BackgroundJob.id == job_id,
                BackgroundJob.organization_id == ctx.organization.id,
            )
        )
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return {
        "id": job.id,
        "job_type": job.job_type,
        "status": job.status,
        "total_items": job.total_items,
        "processed_items": job.processed_items,
        "result_summary": job.result_summary,
        "error_message": job.error_message,
        "updated_at": job.updated_at,
    }


@router.get("/{business_id}")
async def get_latest_business_audit(
    business_id: str,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    biz = (
        await db.execute(
            select(Business).where(
                Business.id == business_id, Business.organization_id == ctx.organization.id
            )
        )
    ).scalar_one_or_none()
    if biz is None:
        raise HTTPException(status_code=404, detail="Business not found")

    audit = (
        await db.execute(
            select(WebsiteAudit)
            .where(WebsiteAudit.business_id == biz.id)
            .order_by(WebsiteAudit.audited_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if audit is None:
        return {"business_id": biz.id, "audit": None}

    ssl_audit = (
        await db.execute(select(SSLAudit).where(SSLAudit.audit_id == audit.id))
    ).scalar_one_or_none()
    seo_audit = (
        await db.execute(select(SEOAudit).where(SEOAudit.audit_id == audit.id))
    ).scalar_one_or_none()
    findings = list(
        (await db.execute(select(WebsiteFinding).where(WebsiteFinding.audit_id == audit.id)))
        .scalars()
        .all()
    )

    return {
        "id": audit.id,
        "business_id": audit.business_id,
        "website_url": audit.website_url,
        "final_url": audit.final_url,
        "status": audit.status,
        "classification": audit.classification,
        "dns_resolved": audit.dns_resolved,
        "http_status": audit.http_status,
        "response_time_ms": audit.response_time_ms,
        "redirect_chain": audit.redirect_chain,
        "robots_respected": audit.robots_respected,
        "robots_allowed": audit.robots_allowed,
        "error_message": audit.error_message,
        "audited_at": audit.audited_at,
        "ssl_audit": ssl_audit.__dict__ if ssl_audit else None,
        "seo_audit": seo_audit.__dict__ if seo_audit else None,
        "findings": [
            {
                "id": f.id,
                "category": f.category,
                "code": f.code,
                "title": f.title,
                "severity": f.severity,
                "description": f.description,
                "evidence": f.evidence,
                "recommendation": f.recommendation,
                "source_url": f.source_url,
                "detected_at": f.detected_at,
            }
            for f in findings
        ],
    }


@router.get("/{business_id}/history")
async def get_audit_history(
    business_id: str,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    biz = (
        await db.execute(
            select(Business).where(
                Business.id == business_id, Business.organization_id == ctx.organization.id
            )
        )
    ).scalar_one_or_none()
    if biz is None:
        raise HTTPException(status_code=404, detail="Business not found")

    rows = list(
        (
            await db.execute(
                select(AuditHistory)
                .where(AuditHistory.business_id == biz.id)
                .order_by(AuditHistory.recorded_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": h.id,
            "previous_audit_id": h.previous_audit_id,
            "current_audit_id": h.current_audit_id,
            "previous_classification": h.previous_classification,
            "current_classification": h.current_classification,
            "previous_ssl_valid": h.previous_ssl_valid,
            "current_ssl_valid": h.current_ssl_valid,
            "resolved_issues_count": h.resolved_issues_count,
            "new_issues_count": h.new_issues_count,
            "diff_summary": h.diff_summary,
            "recorded_at": h.recorded_at,
        }
        for h in rows
    ]


@router.patch("/recommendations/{rec_id}")
async def update_recommendation_status(
    rec_id: str,
    payload: RecommendationStatusUpdate,
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    rec = (
        await db.execute(select(Recommendation).where(Recommendation.id == rec_id))
    ).scalar_one_or_none()
    if rec is None:
        raise HTTPException(status_code=404, detail="Recommendation not found")

    biz = (
        await db.execute(
            select(Business).where(
                Business.id == rec.business_id, Business.organization_id == ctx.organization.id
            )
        )
    ).scalar_one_or_none()
    if biz is None:
        raise HTTPException(status_code=404, detail="Recommendation not found")

    rec.status = payload.status
    await log_activity(
        db,
        action="recommendation.status_updated",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        resource_type="recommendation",
        resource_id=rec.id,
        details={"status": payload.status},
    )
    await db.commit()
    return {"id": rec.id, "status": rec.status, "updated_at": rec.updated_at}


@router.get("/{business_id}/performance")
async def get_performance_reports(
    business_id: str,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    biz = (
        await db.execute(
            select(Business).where(
                Business.id == business_id, Business.organization_id == ctx.organization.id
            )
        )
    ).scalar_one_or_none()
    if biz is None:
        raise HTTPException(status_code=404, detail="Business not found")

    reports = list(
        (
            await db.execute(
                select(WebsitePerformanceReport)
                .where(WebsitePerformanceReport.business_id == biz.id)
                .order_by(WebsitePerformanceReport.collected_at.desc())
                .limit(20)
            )
        )
        .scalars()
        .all()
    )
    return {
        "business_id": biz.id,
        "lighthouse_cli_available": is_lighthouse_cli_available(),
        "reports": [
            {
                "id": r.id,
                "audit_id": r.audit_id,
                "target_url": r.target_url,
                "source": r.source,
                "verification_status": r.verification_status,
                "performance_score": r.performance_score,
                "accessibility_score": r.accessibility_score,
                "seo_score": r.seo_score,
                "best_practices_score": r.best_practices_score,
                "first_contentful_paint_ms": r.first_contentful_paint_ms,
                "largest_contentful_paint_ms": r.largest_contentful_paint_ms,
                "cumulative_layout_shift": r.cumulative_layout_shift,
                "total_blocking_time_ms": r.total_blocking_time_ms,
                "error_detail": r.error_detail,
                "collected_at": r.collected_at,
            }
            for r in reports
        ],
    }


@router.post("/{business_id}/lighthouse")
async def run_business_lighthouse(
    business_id: str,
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    scan_rate_limiter.check(f"lighthouse:{ctx.organization.id}")
    biz = (
        await db.execute(
            select(Business).where(
                Business.id == business_id, Business.organization_id == ctx.organization.id
            )
        )
    ).scalar_one_or_none()
    if biz is None:
        raise HTTPException(status_code=404, detail="Business not found")
    if not biz.website_url:
        raise HTTPException(status_code=400, detail="Business has no website URL configured.")

    latest_audit = (
        await db.execute(
            select(WebsiteAudit)
            .where(WebsiteAudit.business_id == biz.id)
            .order_by(WebsiteAudit.audited_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    report_data = await run_lighthouse_audit(biz.website_url, force=True)
    perf_row = WebsitePerformanceReport(
        business_id=biz.id,
        organization_id=ctx.organization.id,
        audit_id=latest_audit.id if latest_audit else None,
        target_url=report_data["target_url"],
        source=report_data["source"],
        verification_status=report_data["verification_status"],
        performance_score=report_data.get("performance_score"),
        accessibility_score=report_data.get("accessibility_score"),
        seo_score=report_data.get("seo_score"),
        best_practices_score=report_data.get("best_practices_score"),
        first_contentful_paint_ms=report_data.get("first_contentful_paint_ms"),
        largest_contentful_paint_ms=report_data.get("largest_contentful_paint_ms"),
        cumulative_layout_shift=report_data.get("cumulative_layout_shift"),
        total_blocking_time_ms=report_data.get("total_blocking_time_ms"),
        raw_metrics=report_data.get("raw_metrics"),
        error_detail=report_data.get("error_detail"),
        collected_at=report_data["collected_at"],
    )
    db.add(perf_row)

    if latest_audit is not None and report_data.get("performance_score") is not None:
        seo_row = (
            await db.execute(select(SEOAudit).where(SEOAudit.audit_id == latest_audit.id))
        ).scalar_one_or_none()
        if seo_row is not None:
            seo_row.pagespeed_score = report_data["performance_score"]

    await log_activity(
        db,
        action="audit.lighthouse",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        resource_type="business",
        resource_id=biz.id,
        details={
            "verification_status": perf_row.verification_status,
            "performance_score": perf_row.performance_score,
        },
    )
    await db.commit()
    return {
        "id": perf_row.id,
        "target_url": perf_row.target_url,
        "source": perf_row.source,
        "verification_status": perf_row.verification_status,
        "performance_score": perf_row.performance_score,
        "accessibility_score": perf_row.accessibility_score,
        "seo_score": perf_row.seo_score,
        "best_practices_score": perf_row.best_practices_score,
        "first_contentful_paint_ms": perf_row.first_contentful_paint_ms,
        "largest_contentful_paint_ms": perf_row.largest_contentful_paint_ms,
        "cumulative_layout_shift": perf_row.cumulative_layout_shift,
        "total_blocking_time_ms": perf_row.total_blocking_time_ms,
        "error_detail": perf_row.error_detail,
        "collected_at": perf_row.collected_at,
    }


@router.post("/{business_id}/pagespeed")
async def run_business_pagespeed(
    business_id: str,
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Run official Google PageSpeed Insights API v5 for both mobile and desktop and store history."""
    scan_rate_limiter.check(f"pagespeed:{ctx.organization.id}")
    biz = (
        await db.execute(
            select(Business).where(
                Business.id == business_id, Business.organization_id == ctx.organization.id
            )
        )
    ).scalar_one_or_none()
    if biz is None:
        raise HTTPException(status_code=404, detail="Business not found")
    if not biz.website_url:
        raise HTTPException(status_code=400, detail="Business has no website URL configured.")

    latest_audit = (
        await db.execute(
            select(WebsiteAudit)
            .where(WebsiteAudit.business_id == biz.id)
            .order_by(WebsiteAudit.audited_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    results = await run_pagespeed_mobile_and_desktop(biz.website_url)
    saved_items: list[dict[str, Any]] = []
    mobile_perf: float | None = None

    for strat in ("mobile", "desktop"):
        rep = results[strat]
        row = WebsitePerformanceReport(
            business_id=biz.id,
            organization_id=ctx.organization.id,
            audit_id=latest_audit.id if latest_audit else None,
            target_url=rep["target_url"],
            source=rep["source"],
            verification_status=rep["verification_status"],
            performance_score=rep.get("performance_score"),
            accessibility_score=rep.get("accessibility_score"),
            seo_score=rep.get("seo_score"),
            best_practices_score=rep.get("best_practices_score"),
            first_contentful_paint_ms=rep.get("first_contentful_paint_ms"),
            largest_contentful_paint_ms=rep.get("largest_contentful_paint_ms"),
            cumulative_layout_shift=rep.get("cumulative_layout_shift"),
            total_blocking_time_ms=rep.get("total_blocking_time_ms"),
            raw_metrics=rep.get("raw_metrics"),
            error_detail=rep.get("error_detail"),
            collected_at=rep["collected_at"],
        )
        db.add(row)
        await db.flush()
        if strat == "mobile":
            mobile_perf = row.performance_score
        saved_items.append(
            {
                "id": row.id,
                "strategy": strat,
                "api_status": rep.get("api_status"),
                "source": row.source,
                "verification_status": row.verification_status,
                "performance_score": row.performance_score,
                "accessibility_score": row.accessibility_score,
                "seo_score": row.seo_score,
                "best_practices_score": row.best_practices_score,
                "first_contentful_paint_ms": row.first_contentful_paint_ms,
                "largest_contentful_paint_ms": row.largest_contentful_paint_ms,
                "cumulative_layout_shift": row.cumulative_layout_shift,
                "total_blocking_time_ms": row.total_blocking_time_ms,
                "error_detail": row.error_detail,
                "collected_at": row.collected_at,
            }
        )

    if latest_audit is not None and mobile_perf is not None:
        seo_row = (
            await db.execute(select(SEOAudit).where(SEOAudit.audit_id == latest_audit.id))
        ).scalar_one_or_none()
        if seo_row is not None:
            seo_row.pagespeed_score = mobile_perf

    await log_activity(
        db,
        action="audit.pagespeed",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        resource_type="business",
        resource_id=biz.id,
        details={"mobile_status": results["mobile"].get("api_status"), "desktop_status": results["desktop"].get("api_status")},
    )
    await db.commit()
    return {"business_id": biz.id, "reports": saved_items}
