import asyncio
from typing import Any, Optional
from urllib.parse import quote_plus

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import CurrentContext, get_current_context, require_roles
from app.core.profile_crypto import decode_value
from app.core.rate_limit import discovery_rate_limiter
from app.core.roles import EDITOR_ROLES, MANAGER_AND_ABOVE
from app.db.session import AsyncSessionLocal, get_db
from app.discovery.deduplicator import upsert_discovered_business
from app.discovery.importer import CSV_TEMPLATE_CONTENT, parse_import_file
from app.discovery.normalizer import normalize_business_name
from app.discovery.overpass_client import OVERPASS_ATTRIBUTION
from app.discovery.provider import get_discovery_provider
from app.intelligence.identity_engine import compare_business_identity
from app.intelligence.master_summary import build_master_fields
from app.intelligence.social_averages import load_business_social_and_combined_summary
from app.models.audit import (
    AIReport,
    AuditHistory,
    BusinessScore,
    Recommendation,
    SEOAudit,
    SSLAudit,
    WebsiteAudit,
    WebsiteFinding,
    WebsitePerformanceReport,
)
from app.models.auth import OrganizationMember, User
from app.models.business import (
    Business,
    BusinessContact,
    BusinessSource,
    BusinessWebsite,
)
from app.schemas.business import (
    BusinessCreateRequest,
    BusinessSummaryOut,
    BusinessUpdateRequest,
    DiscoveryResultOut,
    DiscoverySearchRequest,
    PaginatedBusinessesOut,
    PlaceCandidateOut,
    PlaceLookupOut,
    SelectCandidateRequest,
)
from app.seo.lighthouse_runner import is_lighthouse_cli_available
from app.services.activity import log_activity, record_usage
from app.services.audit_runner import run_full_business_audit
from app.services.lead_crm import (
    detect_duplicate_business,
    ensure_lead_ownership,
    get_visible_user_ids,
)
from app.social.platform_search import build_platform_search_links
from app.social.profile_manager import upsert_social_profiles_for_business

router = APIRouter(tags=["Business Discovery & Records"])


async def _audit_discovered_businesses(
    organization_id: str,
    business_ids: list[str],
) -> None:
    async with AsyncSessionLocal() as audit_db:
        for business_id in business_ids:
            try:
                biz = (
                    await audit_db.execute(
                        select(Business).where(
                            Business.id == business_id,
                            Business.organization_id == organization_id,
                        )
                    )
                ).scalar_one_or_none()
                if biz is not None:
                    await run_full_business_audit(
                        audit_db,
                        business=biz,
                        organization_id=organization_id,
                    )
            except Exception:
                await audit_db.rollback()


def _resolve_google_maps_url(biz: Business, sources: list[BusinessSource]) -> str:
    for src in sources:
        url = (src.source_record_url or "").strip()
        if not url:
            continue
        lower = url.lower()
        if (
            "google.com/maps" in lower
            or "maps.google" in lower
            or "maps.app.goo.gl" in lower
            or "goo.gl/maps" in lower
            or src.source_name.startswith("Google Places")
        ):
            return url
    parts = [p.strip() for p in [biz.name, biz.address, biz.city, biz.state, biz.country] if p and p.strip()]
    return f"https://www.google.com/maps/search/?api=1&query={quote_plus(', '.join(parts))}"


async def _build_business_summary(db: AsyncSession, biz: Business) -> BusinessSummaryOut:
    sources = list(
        (await db.execute(select(BusinessSource).where(BusinessSource.business_id == biz.id)))
        .scalars()
        .all()
    )
    bw = (
        await db.execute(select(BusinessWebsite).where(BusinessWebsite.business_id == biz.id))
    ).scalar_one_or_none()
    latest_score = (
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
            (
                await db.execute(
                    select(WebsiteFinding).where(WebsiteFinding.audit_id == latest_audit.id)
                )
            )
            .scalars()
            .all()
        )

    master = build_master_fields(
        biz=biz,
        website=bw,
        latest_audit=latest_audit,
        ssl_audit=ssl_audit,
        seo_audit=seo_audit,
        findings=findings,
        score=latest_score,
    )

    assigned_to_name: Optional[str] = None
    if biz.assigned_to_user_id:
        u = (await db.execute(select(User).where(User.id == biz.assigned_to_user_id))).scalar_one_or_none()
        assigned_to_name = decode_value(u.full_name) if u else None

    combined_summary, _ = await load_business_social_and_combined_summary(db, biz.id, latest_score)

    return BusinessSummaryOut(
        id=biz.id,
        name=biz.name,
        category=biz.category,
        address=biz.address,
        city=biz.city,
        state=biz.state,
        country=biz.country,
        continent=biz.continent,
        primary_phone=biz.primary_phone,
        primary_email=biz.primary_email,
        website_url=biz.website_url,
        google_maps_url=_resolve_google_maps_url(biz, sources),
        social_search_links=build_platform_search_links(
            business_name=biz.name,
            city=biz.city,
            country=biz.country,
        ),
        verification_status=biz.verification_status,
        followup_status=biz.followup_status,
        is_monitored=bool(biz.is_monitored),
        monitoring_stage=biz.monitoring_stage,
        monitored_at=biz.monitored_at,
        assigned_to_user_id=biz.assigned_to_user_id,
        assigned_to_name=assigned_to_name,
        business_status=biz.business_status,
        established_year=biz.established_year,
        established_source=biz.established_source,
        google_rating=biz.google_rating,
        google_review_count=biz.google_review_count,
        authenticity_status=biz.authenticity_status,
        authenticity_signals=biz.authenticity_signals or [],
        is_demo_data=biz.is_demo_data,
        website_classification=master["classification"],
        has_website=master["has_website"],
        ssl_certified=master["ssl_certified"],
        website_accuracy=master["website_accuracy"],
        changes_needed=master["changes_needed"],
        website_activity=master["website_activity"],
        company_bio=master["company_bio"],
        extra_details_tips=master["extra_details_tips"],
        technical_health_score=combined_summary["technical_health_display"],
        technical_health_raw=combined_summary["technical_health_raw"],
        technical_maximum_score=combined_summary["technical_maximum_score"],
        social_score_raw=combined_summary["social_score_raw"],
        social_score_display=combined_summary["social_score_display"],
        combined_average_raw=combined_summary["combined_average_raw"],
        combined_average_display=combined_summary["combined_average_display"],
        social_averages=combined_summary["social_averages"],
        opportunity_score=combined_summary["opportunity_display"],
        opportunity_raw=combined_summary["opportunity_raw"],
        opportunity_maximum_score=combined_summary["opportunity_maximum_score"],
        findings_count=len(findings),
        discovered_at=biz.discovered_at,
        last_audited_at=latest_audit.audited_at if latest_audit else None,
    )


@router.get("/discovery/lookup", response_model=PlaceLookupOut)
async def lookup_places_by_name(
    q: str,
    limit: int = 8,
    exclude_closed: bool = True,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> PlaceLookupOut:
    """Google Maps-style quick business search by name across saved records and Google Places."""
    query_str = q.strip()
    if len(query_str) < 2:
        raise HTTPException(status_code=400, detail="Enter at least 2 characters to search.")

    discovery_rate_limiter.check(f"lookup:{ctx.organization.id}")
    capped_limit = max(1, min(limit, 15))
    like = f"%{query_str}%"

    saved_rows = list(
        (
            await db.execute(
                select(Business)
                .where(
                    Business.organization_id == ctx.organization.id,
                    or_(Business.name.ilike(like), Business.city.ilike(like)),
                )
                .order_by(Business.discovered_at.desc())
                .limit(capped_limit)
            )
        )
        .scalars()
        .all()
    )

    items: list[PlaceCandidateOut] = []
    seen_keys: set[str] = set()
    for b in saved_rows:
        norm = normalize_business_name(b.name)
        seen_keys.add(norm)
        items.append(
            PlaceCandidateOut(
                candidate_id=f"saved:{b.id}",
                already_saved=True,
                business_id=b.id,
                name=b.name,
                category=b.category,
                description=b.description,
                address=b.address,
                city=b.city,
                state=b.state,
                country=b.country,
                primary_phone=b.primary_phone,
                website_url=b.website_url,
                business_status=b.business_status,
                google_rating=b.google_rating,
                google_review_count=b.google_review_count,
                source_name="Saved in Workspace",
            )
        )

    provider = get_discovery_provider()
    ext_res = await provider.lookup(
        query=query_str,
        limit=capped_limit,
        exclude_closed=exclude_closed,
    )

    for idx, rec in enumerate(ext_res["records"]):
        if len(items) >= capped_limit:
            break
        ext_id = rec.get("external_id")
        existing_by_ext: Optional[Business] = None
        if ext_id:
            src_row = (
                await db.execute(
                    select(BusinessSource)
                    .join(Business, Business.id == BusinessSource.business_id)
                    .where(
                        Business.organization_id == ctx.organization.id,
                        BusinessSource.external_id == ext_id,
                    )
                    .limit(1)
                )
            ).scalar_one_or_none()
            if src_row is not None:
                existing_by_ext = (
                    await db.execute(select(Business).where(Business.id == src_row.business_id))
                ).scalar_one_or_none()

        norm = normalize_business_name(rec.get("name") or "")
        src_name = rec.get("source_name") or ext_res.get("source") or "OpenStreetMap (Free)"
        if existing_by_ext is not None:
            if f"saved:{existing_by_ext.id}" not in {i.candidate_id for i in items}:
                items.append(
                    PlaceCandidateOut(
                        candidate_id=f"saved:{existing_by_ext.id}",
                        already_saved=True,
                        business_id=existing_by_ext.id,
                        name=existing_by_ext.name,
                        category=existing_by_ext.category,
                        description=existing_by_ext.description,
                        address=existing_by_ext.address or rec.get("address"),
                        city=existing_by_ext.city,
                        state=existing_by_ext.state,
                        country=existing_by_ext.country,
                        primary_phone=existing_by_ext.primary_phone or rec.get("primary_phone"),
                        website_url=existing_by_ext.website_url or rec.get("website_url"),
                        business_status=existing_by_ext.business_status,
                        google_rating=existing_by_ext.google_rating or rec.get("google_rating"),
                        google_review_count=existing_by_ext.google_review_count
                        or rec.get("google_review_count"),
                        source_name=f"{src_name} (Saved)",
                        source_record_url=rec.get("source_record_url"),
                        external_id=ext_id,
                    )
                )
            continue

        if norm in seen_keys and any(
            (i.address or "").lower() == (rec.get("address") or "").lower() for i in items
        ):
            continue
        seen_keys.add(norm)

        cand_prefix = "gmaps" if "google" in src_name.lower() else "osm"
        items.append(
            PlaceCandidateOut(
                candidate_id=f"{cand_prefix}:{ext_id or idx}",
                already_saved=False,
                business_id=None,
                name=rec["name"],
                category=rec.get("category") or "Business",
                description=rec.get("description"),
                address=rec.get("address"),
                city=rec.get("city"),
                state=rec.get("state"),
                country=rec.get("country"),
                primary_phone=rec.get("primary_phone"),
                website_url=rec.get("website_url"),
                business_status=rec.get("business_status") or "OPERATIONAL",
                google_rating=rec.get("google_rating"),
                google_review_count=rec.get("google_review_count"),
                source_name=src_name,
                source_record_url=rec.get("source_record_url"),
                external_id=ext_id,
            )
        )

    return PlaceLookupOut(
        query=query_str,
        google_places_enabled=bool(ext_res.get("google_places_enabled")),
        items=items[:capped_limit],
        warning=ext_res.get("warning"),
    )


@router.post("/discovery/select", response_model=BusinessSummaryOut)
async def select_and_optionally_audit_business(
    payload: SelectCandidateRequest,
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> BusinessSummaryOut:
    """Save or load a specific selected business from search and optionally run its audit right away."""
    if payload.business_id:
        biz = (
            await db.execute(
                select(Business).where(
                    Business.id == payload.business_id,
                    Business.organization_id == ctx.organization.id,
                )
            )
        ).scalar_one_or_none()
        if biz is None:
            raise HTTPException(status_code=404, detail="Selected business not found")
    else:
        biz, _ = await upsert_discovered_business(
            db,
            organization_id=ctx.organization.id,
            record=payload.model_dump(exclude={"business_id", "run_audit"}),
        )
        await db.commit()

    if payload.run_audit:
        await run_full_business_audit(db, business=biz, organization_id=ctx.organization.id)

    await log_activity(
        db,
        action="discovery.select_business",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        resource_type="business",
        resource_id=biz.id,
        details={"run_audit": payload.run_audit},
    )
    await db.commit()
    return await _build_business_summary(db, biz)


@router.post("/discovery/search", response_model=DiscoveryResultOut)
async def discovery_search(
    payload: DiscoverySearchRequest,
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> DiscoveryResultOut:
    discovery_rate_limiter.check(f"discover:{ctx.organization.id}")

    target_locality = (payload.village or payload.locality or "").strip() or None
    provider = get_discovery_provider()
    provider_res = await provider.search(
        continent=payload.continent,
        country=payload.country,
        state=payload.state,
        city=payload.city,
        locality=target_locality,
        category=payload.category,
        keyword=payload.keyword,
        limit=payload.limit,
        exclude_closed=payload.exclude_closed,
    )

    from app.intelligence.authenticity import evaluate_listing_authenticity

    combined_records = list(provider_res["records"])
    created_count = 0
    merged_count = 0
    skipped_suspicious = 0
    stored: list[Business] = []

    for rec in combined_records[: payload.limit]:
        if payload.exclude_suspicious:
            a_stat, _ = evaluate_listing_authenticity(
                name=rec.get("name") or "",
                address=rec.get("address"),
                phone=rec.get("primary_phone"),
                website_url=rec.get("website_url"),
                google_rating=rec.get("google_rating"),
                google_review_count=rec.get("google_review_count"),
                business_status=rec.get("business_status") or "OPERATIONAL",
            )
            if a_stat == "suspicious_review":
                skipped_suspicious += 1
                continue

        biz, created_new = await upsert_discovered_business(
            db,
            organization_id=ctx.organization.id,
            record=rec,
        )
        if not biz.assigned_to_user_id:
            biz.assigned_to_user_id = ctx.user.id
        await ensure_lead_ownership(
            db,
            biz,
            created_by_user_id=ctx.user.id,
            assigned_to_user_id=biz.assigned_to_user_id or ctx.user.id,
            manager_id=ctx.user.reporting_manager_id,
        )
        stored.append(biz)
        if created_new:
            created_count += 1
        else:
            merged_count += 1

    await record_usage(
        db,
        organization_id=ctx.organization.id,
        metric_name="discovery_search",
        quantity=max(1, len(stored)),
    )
    await log_activity(
        db,
        action="discovery.search",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        details={
            "city": payload.city,
            "category": payload.category,
            "discovered": len(stored),
            "created": created_count,
            "discovery_provider": provider.provider_id,
            "cached": bool(provider_res.get("cached")),
        },
    )
    await db.commit()

    if payload.auto_audit and stored:
        asyncio.create_task(
            _audit_discovered_businesses(
                ctx.organization.id,
                [business.id for business in stored[:8]],
            )
        )

    warnings = []
    if provider_res.get("warning") and len(stored) == 0:
        warnings.append(provider_res["warning"])
    if len(stored) == 0 and not warnings:
        warnings.append(
            "No matching records returned for this query. "
            "Try a broader category (e.g. 'construction', 'restaurant', 'clinic') or import a CSV/Excel directory."
        )

    summaries = [await _build_business_summary(db, b) for b in stored]
    return DiscoveryResultOut(
        query=payload.model_dump(),
        source=provider_res.get("source") or "OpenStreetMap Overpass API",
        attribution=provider_res.get("attribution") or provider.attribution,
        discovered_count=len(stored),
        created_count=created_count,
        duplicate_merged_count=merged_count,
        businesses=summaries,
        warning=" ".join(warnings) if warnings else None,
    )


@router.get("/discovery/template")
async def download_import_template(
    ctx: CurrentContext = Depends(get_current_context),
) -> Response:
    return Response(
        content=CSV_TEMPLATE_CONTENT,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="bizscope_import_template.csv"'},
    )


@router.post("/discovery/import")
async def import_businesses_file(
    file: UploadFile = File(...),
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing upload filename")
    raw = await file.read()
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Import file exceeds 5 MB limit")

    try:
        records = parse_import_file(file.filename, raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    created_count = 0
    merged_count = 0
    for rec in records:
        _, created_new = await upsert_discovered_business(
            db,
            organization_id=ctx.organization.id,
            record=rec,
        )
        if created_new:
            created_count += 1
        else:
            merged_count += 1

    await record_usage(
        db,
        organization_id=ctx.organization.id,
        metric_name="csv_import",
        quantity=len(records),
    )
    await log_activity(
        db,
        action="discovery.import",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        details={"filename": file.filename, "rows": len(records), "created": created_count},
    )
    await db.commit()

    return {
        "filename": file.filename,
        "total_rows": len(records),
        "created_count": created_count,
        "duplicate_merged_count": merged_count,
        "attribution": f"Imported from {file.filename} | OSM attribution when applicable: {OVERPASS_ATTRIBUTION}",
    }


@router.get("/businesses", response_model=PaginatedBusinessesOut)
async def list_businesses(
    search: Optional[str] = None,
    category: Optional[str] = None,
    city: Optional[str] = None,
    classification: Optional[str] = None,
    followup_status: Optional[str] = None,
    authenticity_status: Optional[str] = None,
    assigned_to_user_id: Optional[str] = None,
    audited_only: bool = False,
    monitored_only: bool = False,
    monitoring_stage: Optional[str] = None,
    exclude_closed: bool = True,
    sort_by: str = "discovered_at",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 20,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> PaginatedBusinessesOut:
    page = max(1, page)
    page_size = max(1, min(page_size, 100))

    stmt = select(Business).where(Business.organization_id == ctx.organization.id)
    visible_ids = await get_visible_user_ids(db, ctx.user, ctx.organization.id, ctx.role)
    if visible_ids is not None:
        stmt = stmt.where(
            or_(
                Business.assigned_to_user_id.in_(visible_ids),
                Business.assigned_to_user_id.is_(None),
            )
        )
    if exclude_closed:
        stmt = stmt.where(
            Business.business_status.notin_(["CLOSED_TEMPORARILY", "CLOSED_PERMANENTLY"])
        )
    if monitored_only:
        stmt = stmt.where(Business.is_monitored.is_(True))
    if monitoring_stage in ("working", "selected_future"):
        stmt = stmt.where(Business.monitoring_stage == monitoring_stage)
    if authenticity_status:
        stmt = stmt.where(Business.authenticity_status == authenticity_status)
    if assigned_to_user_id == "me":
        stmt = stmt.where(Business.assigned_to_user_id == ctx.user.id)
    elif assigned_to_user_id == "unassigned":
        stmt = stmt.where(Business.assigned_to_user_id.is_(None))
    elif assigned_to_user_id:
        stmt = stmt.where(Business.assigned_to_user_id == assigned_to_user_id)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Business.name.ilike(like),
                Business.city.ilike(like),
                Business.category.ilike(like),
                Business.website_url.ilike(like),
            )
        )
    if category:
        stmt = stmt.where(Business.category.ilike(f"%{category.strip()}%"))
    if city:
        stmt = stmt.where(Business.city.ilike(f"%{city.strip()}%"))
    if followup_status:
        stmt = stmt.where(Business.followup_status == followup_status)

    all_matching = list((await db.execute(stmt)).scalars().all())
    summaries = [await _build_business_summary(db, b) for b in all_matching]

    if audited_only:
        summaries = [s for s in summaries if s.last_audited_at is not None]
    if classification:
        summaries = [s for s in summaries if s.website_classification == classification]

    reverse = sort_dir.lower() != "asc"
    if sort_by == "opportunity_score":
        summaries.sort(key=lambda s: s.opportunity_score if s.opportunity_score is not None else -1, reverse=reverse)
    elif sort_by == "technical_health_score":
        summaries.sort(key=lambda s: s.technical_health_score if s.technical_health_score is not None else -1, reverse=reverse)
    elif sort_by == "last_audited_at":
        summaries.sort(key=lambda s: s.last_audited_at.timestamp() if s.last_audited_at else 0.0, reverse=reverse)
    elif sort_by == "monitored_at":
        summaries.sort(key=lambda s: s.monitored_at.timestamp() if s.monitored_at else 0.0, reverse=reverse)
    elif sort_by == "name":
        summaries.sort(key=lambda s: s.name.lower(), reverse=reverse)
    else:
        summaries.sort(key=lambda s: s.discovered_at, reverse=reverse)

    total = len(summaries)
    start = (page - 1) * page_size
    paged = summaries[start : start + page_size]

    return PaginatedBusinessesOut(items=paged, total=total, page=page, page_size=page_size)


@router.post("/businesses", response_model=BusinessSummaryOut, status_code=status.HTTP_201_CREATED)
async def create_business(
    payload: BusinessCreateRequest,
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> BusinessSummaryOut:
    dup_biz, _ = await detect_duplicate_business(
        db,
        ctx.organization.id,
        name=payload.name,
        phone=payload.primary_phone,
        address=payload.address,
        city=payload.city,
    )
    if dup_biz is not None:
        msg = (
            "This lead is already assigned to another employee."
            if dup_biz.assigned_to_user_id and dup_biz.assigned_to_user_id != ctx.user.id
            else "A matching business record already exists in your organization."
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=msg,
        )

    biz, _ = await upsert_discovered_business(
        db,
        organization_id=ctx.organization.id,
        record=payload.model_dump(exclude={"social_links"}),
    )
    if not biz.assigned_to_user_id:
        biz.assigned_to_user_id = ctx.user.id
    await ensure_lead_ownership(
        db,
        biz,
        created_by_user_id=ctx.user.id,
        assigned_to_user_id=biz.assigned_to_user_id or ctx.user.id,
        manager_id=ctx.user.reporting_manager_id,
    )

    if payload.social_links:
        raw_social_inputs = [
            (plat.strip().lower(), url.strip())
            for plat, url in payload.social_links.items()
            if isinstance(url, str) and url.strip()
        ]
        if raw_social_inputs:
            _, invalid_social = await upsert_social_profiles_for_business(
                db,
                business_id=biz.id,
                organization_id=ctx.organization.id,
                raw_inputs=raw_social_inputs,
                source=payload.source_name or "Manual Entry",
            )
            if invalid_social:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid social URL ({invalid_social[0]['url']}): {invalid_social[0]['reason']}",
                )
    await log_activity(
        db,
        action="business.created",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        resource_type="business",
        resource_id=biz.id,
    )
    await db.commit()
    return await _build_business_summary(db, biz)


@router.get("/businesses/{business_id}")
async def get_business_detail(
    business_id: str,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(
        select(Business).where(
            Business.id == business_id,
            Business.organization_id == ctx.organization.id,
        )
    )
    biz = res.scalar_one_or_none()
    if biz is None:
        raise HTTPException(status_code=404, detail="Business not found")

    sources = list(
        (await db.execute(select(BusinessSource).where(BusinessSource.business_id == biz.id)))
        .scalars()
        .all()
    )
    contacts = list(
        (await db.execute(select(BusinessContact).where(BusinessContact.business_id == biz.id)))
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

    latest_score = (
        await db.execute(
            select(BusinessScore)
            .where(BusinessScore.business_id == biz.id)
            .order_by(BusinessScore.calculated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    latest_ai = (
        await db.execute(
            select(AIReport)
            .where(AIReport.business_id == biz.id)
            .order_by(AIReport.generated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    recs = list(
        (
            await db.execute(
                select(Recommendation)
                .where(Recommendation.business_id == biz.id)
                .order_by(Recommendation.updated_at.desc())
            )
        )
        .scalars()
        .all()
    )
    history = list(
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
    perf_reports = list(
        (
            await db.execute(
                select(WebsitePerformanceReport)
                .where(WebsitePerformanceReport.business_id == biz.id)
                .order_by(WebsitePerformanceReport.collected_at.desc())
                .limit(10)
            )
        )
        .scalars()
        .all()
    )

    identity = compare_business_identity(
        biz,
        sources,
        website_extracted_emails=seo_audit.extracted_emails if seo_audit else None,
        website_extracted_phones=seo_audit.extracted_phones if seo_audit else None,
    )

    assigned_to_name: Optional[str] = None
    if biz.assigned_to_user_id:
        au = (await db.execute(select(User).where(User.id == biz.assigned_to_user_id))).scalar_one_or_none()
        assigned_to_name = decode_value(au.full_name) if au else None

    combined_summary, _ = await load_business_social_and_combined_summary(db, biz.id, latest_score)

    return {
        "business": {
            "id": biz.id,
            "name": biz.name,
            "category": biz.category,
            "description": biz.description,
            "address": biz.address,
            "locality": biz.locality,
            "city": biz.city,
            "state": biz.state,
            "country": biz.country,
            "continent": biz.continent,
            "postal_code": biz.postal_code,
            "primary_phone": biz.primary_phone,
            "primary_email": biz.primary_email,
            "website_url": biz.website_url,
            "google_maps_url": _resolve_google_maps_url(biz, sources),
            "verification_status": biz.verification_status,
            "followup_status": biz.followup_status,
            "is_monitored": bool(biz.is_monitored),
            "monitoring_stage": biz.monitoring_stage,
            "monitored_at": biz.monitored_at,
            "assigned_to_user_id": biz.assigned_to_user_id,
            "assigned_to_name": assigned_to_name,
            "business_status": biz.business_status,
            "established_year": biz.established_year,
            "established_source": biz.established_source,
            "google_rating": biz.google_rating,
            "google_review_count": biz.google_review_count,
            "authenticity_status": biz.authenticity_status,
            "authenticity_signals": biz.authenticity_signals or [],
            "is_demo_data": biz.is_demo_data,
            "discovered_at": biz.discovered_at,
            "last_verified_at": biz.last_verified_at,
        },
        "website": {
            "id": bw.id,
            "url": bw.url,
            "normalized_domain": bw.normalized_domain,
            "classification": bw.classification,
            "dns_resolved": bw.dns_resolved,
            "is_reachable": bw.is_reachable,
            "consecutive_failures": bw.consecutive_failures,
            "last_status_code": bw.last_status_code,
            "response_time_ms": bw.response_time_ms,
            "redirect_chain": bw.redirect_chain,
            "last_checked_at": bw.last_checked_at,
            "last_successful_at": bw.last_successful_at,
        }
        if bw
        else None,
        "sources": [
            {
                "id": s.id,
                "source_name": s.source_name,
                "source_record_url": s.source_record_url,
                "external_id": s.external_id,
                "observed_name": s.observed_name,
                "observed_address": s.observed_address,
                "observed_phone": s.observed_phone,
                "observed_email": s.observed_email,
                "observed_website": s.observed_website,
                "is_verified_source": s.is_verified_source,
                "fetched_at": s.fetched_at,
            }
            for s in sources
        ],
        "contacts": [
            {
                "id": c.id,
                "contact_type": c.contact_type,
                "value": c.value,
                "source_name": c.source_name,
                "source_url": c.source_url,
                "is_verified": c.is_verified,
                "observed_at": c.observed_at,
            }
            for c in contacts
        ],
        "identity_comparison": identity,
        "latest_audit": {
            "id": latest_audit.id,
            "status": latest_audit.status,
            "classification": latest_audit.classification,
            "final_url": latest_audit.final_url,
            "http_status": latest_audit.http_status,
            "response_time_ms": latest_audit.response_time_ms,
            "redirect_chain": latest_audit.redirect_chain,
            "robots_allowed": latest_audit.robots_allowed,
            "error_message": latest_audit.error_message,
            "audited_at": latest_audit.audited_at,
            "ssl_audit": {
                "has_https": ssl_audit.has_https,
                "certificate_valid": ssl_audit.certificate_valid,
                "issuer": ssl_audit.issuer,
                "subject": ssl_audit.subject,
                "expires_at": ssl_audit.expires_at,
                "days_until_expiry": ssl_audit.days_until_expiry,
                "hostname_match": ssl_audit.hostname_match,
                "http_to_https_redirect": ssl_audit.http_to_https_redirect,
                "tls_version": ssl_audit.tls_version,
                "security_headers": ssl_audit.security_headers,
                "verification_error": ssl_audit.verification_error,
            }
            if ssl_audit
            else None,
            "seo_audit": {
                "page_title": seo_audit.page_title,
                "meta_description": seo_audit.meta_description,
                "h1_heading": seo_audit.h1_heading,
                "h1_count": seo_audit.h1_count,
                "h2_headings": seo_audit.h2_headings,
                "canonical_url": seo_audit.canonical_url,
                "has_robots_txt": seo_audit.has_robots_txt,
                "has_sitemap_xml": seo_audit.has_sitemap_xml,
                "has_mobile_viewport": seo_audit.has_mobile_viewport,
                "images_total": seo_audit.images_total,
                "images_missing_alt": seo_audit.images_missing_alt,
                "internal_links_count": seo_audit.internal_links_count,
                "broken_links_count": seo_audit.broken_links_count,
                "broken_links_sample": seo_audit.broken_links_sample,
                "has_contact_page": seo_audit.has_contact_page,
                "has_about_page": seo_audit.has_about_page,
                "has_services_page": seo_audit.has_services_page,
                "extracted_emails": seo_audit.extracted_emails,
                "extracted_phones": seo_audit.extracted_phones,
                "social_links": seo_audit.social_links,
                "word_count": seo_audit.word_count,
                "html_size_bytes": seo_audit.html_size_bytes,
                "pagespeed_score": seo_audit.pagespeed_score,
            }
            if seo_audit
            else None,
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
        if latest_audit
        else None,
        "scores": {
            "technical_health_score": combined_summary["technical_health_display"],
            "technical_health_raw": combined_summary["technical_health_raw"],
            "technical_maximum_score": combined_summary["technical_maximum_score"],
            "opportunity_score": combined_summary["opportunity_display"],
            "opportunity_raw": combined_summary["opportunity_raw"],
            "opportunity_maximum_score": combined_summary["opportunity_maximum_score"],
            "confidence_score": latest_score.confidence_score,
            "technical_breakdown": latest_score.technical_breakdown,
            "opportunity_signals": latest_score.opportunity_signals,
            "calculated_at": latest_score.calculated_at,
        }
        if latest_score
        else None,
        "combined_summary": combined_summary,
        "ai_report": {
            "id": latest_ai.id,
            "provider": latest_ai.provider,
            "model_name": latest_ai.model_name,
            "business_overview": latest_ai.business_overview,
            "verified_company_info": latest_ai.verified_company_info,
            "digital_presence_summary": latest_ai.digital_presence_summary,
            "website_health_summary": latest_ai.website_health_summary,
            "main_problems": latest_ai.main_problems,
            "improvement_opportunities": latest_ai.improvement_opportunities,
            "suggested_services": latest_ai.suggested_services,
            "next_steps": latest_ai.next_steps,
            "followup_message_draft": latest_ai.followup_message_draft,
            "confidence_level": latest_ai.confidence_level,
            "evidence_references": latest_ai.evidence_references,
            "generated_at": latest_ai.generated_at,
        }
        if latest_ai
        else None,
        "recommendations": [
            {
                "id": r.id,
                "code": r.code,
                "title": r.title,
                "problem_description": r.problem_description,
                "why_it_matters": r.why_it_matters,
                "recommended_fix": r.recommended_fix,
                "implementation_steps": r.implementation_steps,
                "developer_example": r.developer_example,
                "complexity": r.complexity,
                "status": r.status,
                "updated_at": r.updated_at,
            }
            for r in recs
        ],
        "audit_history": [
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
            for h in history
        ],
        "lighthouse_cli_available": is_lighthouse_cli_available(),
        "pagespeed_configured": bool(get_settings().PAGESPEED_API_KEY),
        "performance_reports": [
            {
                "id": p.id,
                "target_url": p.target_url,
                "source": p.source,
                "verification_status": p.verification_status,
                "performance_score": p.performance_score,
                "accessibility_score": p.accessibility_score,
                "seo_score": p.seo_score,
                "best_practices_score": p.best_practices_score,
                "first_contentful_paint_ms": p.first_contentful_paint_ms,
                "largest_contentful_paint_ms": p.largest_contentful_paint_ms,
                "cumulative_layout_shift": p.cumulative_layout_shift,
                "total_blocking_time_ms": p.total_blocking_time_ms,
                "error_detail": p.error_detail,
                "collected_at": p.collected_at,
            }
            for p in perf_reports
        ],
    }


@router.patch("/businesses/{business_id}", response_model=BusinessSummaryOut)
async def update_business(
    business_id: str,
    payload: BusinessUpdateRequest,
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> BusinessSummaryOut:
    from datetime import datetime, timezone

    from app.discovery.normalizer import normalize_url_and_domain

    res = await db.execute(
        select(Business).where(
            Business.id == business_id,
            Business.organization_id == ctx.organization.id,
        )
    )
    biz = res.scalar_one_or_none()
    if biz is None:
        raise HTTPException(status_code=404, detail="Business not found")

    if payload.verification_status is not None:
        biz.verification_status = payload.verification_status
        if payload.verification_status == "verified":
            biz.last_verified_at = datetime.now(timezone.utc)
    if payload.followup_status is not None:
        biz.followup_status = payload.followup_status
    if payload.monitoring_stage is not None:
        if payload.monitoring_stage == "none":
            biz.is_monitored = False
            biz.monitoring_stage = None
            biz.monitored_at = None
        else:
            biz.is_monitored = True
            biz.monitoring_stage = payload.monitoring_stage
            if payload.monitored_at is not None:
                biz.monitored_at = payload.monitored_at
            elif biz.monitored_at is None:
                biz.monitored_at = datetime.now(timezone.utc)
    elif payload.is_monitored is not None:
        if payload.is_monitored:
            biz.is_monitored = True
            biz.monitoring_stage = biz.monitoring_stage or "working"
            if payload.monitored_at is not None:
                biz.monitored_at = payload.monitored_at
            elif biz.monitored_at is None:
                biz.monitored_at = datetime.now(timezone.utc)
        else:
            biz.is_monitored = False
            biz.monitoring_stage = None
            biz.monitored_at = None
    elif payload.monitored_at is not None and biz.is_monitored:
        biz.monitored_at = payload.monitored_at
    if payload.primary_phone is not None:
        biz.primary_phone = payload.primary_phone.strip() or None
    if payload.primary_email is not None:
        biz.primary_email = payload.primary_email.strip() or None
    if payload.address is not None:
        biz.address = payload.address.strip() or None
    if payload.established_year is not None:
        biz.established_year = payload.established_year
        biz.established_source = "Manual Verification"
    if payload.assigned_to_user_id is not None:
        if ctx.role not in MANAGER_AND_ABOVE:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only Manager or Admin profiles can assign leads",
            )
        target_id = payload.assigned_to_user_id.strip()
        if target_id == "":
            biz.assigned_to_user_id = None
        else:
            mem = (
                await db.execute(
                    select(OrganizationMember).where(
                        OrganizationMember.organization_id == ctx.organization.id,
                        OrganizationMember.user_id == target_id,
                    )
                )
            ).scalar_one_or_none()
            if mem is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Assigned user does not belong to this organization",
                )
            biz.assigned_to_user_id = target_id
    if payload.website_url is not None:
        clean_url, norm_domain = normalize_url_and_domain(payload.website_url)
        biz.website_url = clean_url
        biz.normalized_domain = norm_domain

    await log_activity(
        db,
        action="business.updated",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        resource_type="business",
        resource_id=biz.id,
    )
    await db.commit()
    await db.refresh(biz)
    return await _build_business_summary(db, biz)


@router.get("/businesses/{business_id}/identity")
async def get_business_identity_comparison(
    business_id: str,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(
        select(Business).where(
            Business.id == business_id,
            Business.organization_id == ctx.organization.id,
        )
    )
    biz = res.scalar_one_or_none()
    if biz is None:
        raise HTTPException(status_code=404, detail="Business not found")
    sources = list(
        (await db.execute(select(BusinessSource).where(BusinessSource.business_id == biz.id)))
        .scalars()
        .all()
    )
    return compare_business_identity(biz, sources)


class BulkDeleteBusinessesRequest(BaseModel):
    business_ids: list[str] = Field(min_length=1, max_length=200)


@router.post("/businesses/bulk-delete")
async def bulk_delete_businesses(
    payload: BulkDeleteBusinessesRequest,
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(
        delete(Business).where(
            Business.organization_id == ctx.organization.id,
            Business.id.in_(payload.business_ids),
        )
    )
    deleted_count = int(res.rowcount or 0)
    await log_activity(
        db,
        action="business.bulk_deleted",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        details={"deleted_count": deleted_count},
    )
    await db.commit()
    return {"deleted_count": deleted_count}


@router.delete("/businesses/{business_id}")
async def delete_business(
    business_id: str,
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(
        delete(Business).where(
            Business.id == business_id,
            Business.organization_id == ctx.organization.id,
        )
    )
    if int(res.rowcount or 0) == 0:
        raise HTTPException(status_code=404, detail="Business not found")
    await log_activity(
        db,
        action="business.deleted",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        resource_type="business",
        resource_id=business_id,
    )
    await db.commit()
    return {"deleted": True, "business_id": business_id}
