import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import CurrentContext, get_current_context, require_roles
from app.core.rate_limit import scan_rate_limiter
from app.core.roles import EDITOR_ROLES
from app.db.session import get_db
from app.intelligence.social_averages import load_business_social_and_combined_summary
from app.models.audit import BusinessScore, ExportRecord
from app.models.business import Business
from app.models.social import (
    AdvertisingAudit,
    AdvertisingEvidence,
    AuditSource,
    DigitalPresenceScore,
    SocialActivityMetric,
    SocialAuditHistory,
    SocialEngagementMetric,
    SocialProfile,
    SocialProfileAudit,
    SocialRecommendation,
    WebsiteCrawledPage,
    WebsiteCrawlJob,
)
from app.reports.pdf_exporter import generate_pdf_report
from app.scanner.ssrf_guard import SSRFBlockedError, validate_url_for_scan
from app.scanner.website_crawler import crawl_website_for_social_profiles
from app.scanner.website_detector import safe_fetch_website
from app.schemas.social import (
    ManualAdEvidenceRequest,
    RunSocialAuditRequest,
    SocialPlatformSearchRequest,
    SocialProfileBulkInput,
    SocialProfilePatch,
)
from app.services.activity import log_activity
from app.social.advertising.meta_ads import build_manual_meta_ad_evidence
from app.social.platform_detector import (
    detect_social_platform,
    extract_username_from_url,
    is_valid_social_profile_url,
    normalize_social_url,
)
from app.social.platform_search import (
    build_platform_search_links,
    search_social_platforms_for_business,
)
from app.social.profile_manager import upsert_social_profiles_for_business
from app.social.scoring_65 import (
    INDUSTRY_WEIGHT_PRESETS,
    calculate_platform_distributed_scores,
    calculate_potential_score_if_verified,
    infer_industry_preset,
)
from app.social.social_runner import run_social_and_ads_audit

router = APIRouter(prefix="/social", tags=["Social Media & Advertising Intelligence"])

DISPLAY_PLATFORMS = ("instagram", "facebook", "linkedin", "youtube", "tiktok", "x", "pinterest")


async def _get_org_business(db: AsyncSession, business_id: str, org_id: str) -> Business:
    biz = (
        await db.execute(
            select(Business).where(
                Business.id == business_id,
                Business.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if biz is None:
        raise HTTPException(status_code=404, detail="Business not found")
    return biz


def _build_score_diagnostics(
    *,
    business: Business,
    latest_score: Optional[DigitalPresenceScore],
    profile_audits: list[dict[str, Any]],
    platform_status_summary: dict[str, str],
    advertising_audits: list[dict[str, Any]],
    sources: list[AuditSource],
) -> dict[str, Any]:
    reasons: list[dict[str, Any]] = []
    if latest_score and isinstance(latest_score.component_breakdown, dict):
        cb = latest_score.component_breakdown

        def _entry(key: str, label: str, reason_text: str) -> None:
            comp = cb.get(key)
            if not comp:
                return
            earned = float(comp.get("score", 0))
            max_pts = float(comp.get("max", 0))
            if earned < max_pts:
                reasons.append(
                    {
                        "component": label,
                        "key": key,
                        "earned": round(earned, 2),
                        "max": round(max_pts, 2),
                        "points_lost": round(max_pts - earned, 2),
                        "status": str(comp.get("status", "unverified")),
                        "reason": reason_text,
                    }
                )

        p_cnt = len(profile_audits)
        acc_cnt = sum(1 for p in profile_audits if p["status_label"] not in ("Unable to Access", "Private"))
        if p_cnt == 0:
            _entry(
                "social_profile_presence",
                "Social Profile Presence",
                "No social media profile URLs were detected on the website or provided manually.",
            )
        else:
            _entry(
                "social_profile_presence",
                "Social Profile Presence",
                f"Only {acc_cnt} of {p_cnt} profile(s) were publicly accessible (full 10 pts requires 3+ accessible profiles).",
            )

        act_statuses = [
            p.get("activity", {}).get("activity_status") or p.get("status_label")
            for p in profile_audits
        ]
        if any(st == "Irregular" for st in act_statuses):
            act_reason = "Recent activity is irregular (fewer or infrequent recent posts within the active threshold)."
        elif any(st == "Inactive" for st in act_statuses):
            act_reason = "Verified public feed shows no posts within the configured activity window (Inactive)."
        else:
            act_reason = "Recent post dates/counts could not be verified publicly (platform login wall, private access, or no public timestamps exposed)."
        _entry("recent_activity", "Recent Activity", act_reason)

        cons_status = cb.get("posting_consistency", {}).get("status")
        _entry(
            "posting_consistency",
            "Posting Consistency",
            "Observed posting frequency is below 2 posts/week."
            if cons_status == "verified"
            else "Posting frequency per week could not be verified from public platform data.",
        )

        eng_status = cb.get("public_engagement", {}).get("status")
        _entry(
            "public_engagement",
            "Public Engagement",
            "Observed followers/views are below top engagement thresholds."
            if eng_status == "verified"
            else "Public follower, like, comment, or view counts were not exposed by the inspected platform(s).",
        )

        _entry(
            "profile_completeness",
            "Profile Completeness",
            "One or more social profiles lack verified bio text, profile picture, external website link, or public contact details.",
        )

        distinct_cnt = len({p["platform"] for p in profile_audits})
        _entry(
            "cross_platform_presence",
            "Cross-Platform Presence",
            f"Business is linked on {distinct_cnt} social platform(s) (maximum 5 pts requires 4+ distinct platforms).",
        )

        ad_statuses = {a["ad_status"] for a in advertising_audits}
        if "No ads found in checked sources" in ad_statuses:
            ad_reason = "No active advertisements were found in checked public Google/Meta transparency sources."
        elif "Historical ads found" in ad_statuses:
            ad_reason = "Only historical ads were found; no active running ads were verified."
        else:
            ad_reason = "Advertising transparency sources could not verify active campaigns (API key not configured or source unavailable)."
        _entry("advertising_transparency", "Advertising Transparency", ad_reason)

        _entry(
            "business_identity_consistency",
            "Business Identity Consistency",
            "Profile name, handle, or bio website link could not be confidently matched to the business on all profiles.",
        )

    # Last activity across all profiles
    latest_post_dt: Optional[datetime] = None
    latest_post_plat: Optional[str] = None
    for p in profile_audits:
        dt = p.get("last_post_date")
        if dt is not None:
            if latest_post_dt is None or dt > latest_post_dt:
                latest_post_dt = dt
                latest_post_plat = p["platform"]

    last_checked_at = latest_score.calculated_at if latest_score else None
    if last_checked_at is None and profile_audits:
        last_checked_at = max((p["observed_at"] for p in profile_audits if p.get("observed_at")), default=None)

    # Unanalyzed / Restricted / Missing social items with exact diagnostic reason
    source_by_plat_url: dict[tuple[str, str], AuditSource] = {}
    for s in sources:
        k = (s.platform, s.evidence_url or "")
        if k not in source_by_plat_url:
            source_by_plat_url[k] = s
        k_plat = (s.platform, "")
        if k_plat not in source_by_plat_url:
            source_by_plat_url[k_plat] = s

    unanalyzed_items: list[dict[str, Any]] = []
    for p in profile_audits:
        st_label = p["status_label"]
        ver_status = p["verification_status"]
        act_status = (p.get("activity") or {}).get("activity_status")
        if st_label in ("Unable to Access", "Private", "Not Verified") or ver_status != "verified" or act_status in (None, "Not Verified", "Unavailable"):
            err_msg = p.get("error_detail")
            if not err_msg:
                if st_label == "Private":
                    err_msg = "Profile is private or gated behind a platform login wall."
                elif st_label == "Unable to Access":
                    err_msg = "Target profile URL could not be loaded or rate-limited automated inspection."
                else:
                    err_msg = "Public page loaded basic metadata, but recent post dates/counts are not publicly exposed without platform API access."
            unanalyzed_items.append(
                {
                    "type": "profile",
                    "platform": p["platform"],
                    "profile_url": p["profile_url"],
                    "status_label": st_label,
                    "http_status": p.get("http_status"),
                    "source": p.get("source"),
                    "reason": err_msg,
                }
            )

    for plat, st in platform_status_summary.items():
        if st == "Not Provided":
            unanalyzed_items.append(
                {
                    "type": "missing_platform",
                    "platform": plat,
                    "profile_url": None,
                    "status_label": "Not Provided",
                    "http_status": None,
                    "source": "Website Discovery & Manual Input",
                    "reason": f"No {plat.upper() if plat == 'x' else plat.title()} URL was found on the website or entered manually.",
                }
            )

    for ad in advertising_audits:
        if ad["ad_status"] in ("Unable to verify", "Source unavailable") or ad["verification_status"] != "verified":
            src_row = source_by_plat_url.get((ad["platform"], ad.get("evidence_url") or "")) or source_by_plat_url.get((ad["platform"], ""))
            unanalyzed_items.append(
                {
                    "type": "advertising",
                    "platform": ad["platform"],
                    "profile_url": ad.get("evidence_url"),
                    "status_label": ad["ad_status"],
                    "http_status": src_row.http_status if src_row else None,
                    "source": ad["source"],
                    "reason": (src_row.error_detail if src_row and src_row.error_detail else None)
                    or f"{ad['source']}: {ad['ad_status']}.",
                }
            )

    potential_score = None
    if latest_score and isinstance(latest_score.component_breakdown, dict):
        potential_score = calculate_potential_score_if_verified(
            raw_score=latest_score.raw_score,
            component_breakdown=latest_score.component_breakdown,
        )

    pitch_bullets: list[str] = []
    if latest_score:
        disp = min(65, latest_score.display_score)
        pitch_bullets.append(
            f"{business.name} ({business.category}) currently scores {disp}% / 100% ({latest_score.raw_score}/65) based on verified digital presence signals across {len(profile_audits)} detected profile(s)."
        )
    else:
        pitch_bullets.append(
            f"{business.name} has {len(profile_audits)} social link(s) recorded and has not completed a verified Digital Presence score run yet."
        )
    if reasons:
        top_gaps = ", ".join(f"{r['component']} (-{r['points_lost']} pts)" for r in reasons[:2])
        pitch_bullets.append(
            f"Biggest improvement opportunities identified: {top_gaps}."
        )
    restricted_cnt = sum(1 for u in unanalyzed_items if u["type"] != "missing_platform")
    missing_cnt = sum(1 for u in unanalyzed_items if u["type"] == "missing_platform")
    pitch_bullets.append(
        f"{missing_cnt} core social platform(s) have no linked profile URL and {restricted_cnt} source(s) could not be fully verified publicly."
    )

    return {
        "reasons_for_lower_score": reasons,
        "last_activity": {
            "latest_post_date": latest_post_dt,
            "latest_post_platform": latest_post_plat,
            "last_checked_at": last_checked_at,
        },
        "potential_score_if_verified": potential_score,
        "client_pitch_summary": pitch_bullets,
        "unanalyzed_items": unanalyzed_items,
    }


@router.get("/{business_id}")
async def get_social_audit_detail(
    business_id: str,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    biz = await _get_org_business(db, business_id, ctx.organization.id)

    profiles = list(
        (
            await db.execute(
                select(SocialProfile)
                .where(SocialProfile.business_id == biz.id)
                .order_by(SocialProfile.created_at.asc())
            )
        )
        .scalars()
        .all()
    )

    latest_score = (
        await db.execute(
            select(DigitalPresenceScore)
            .where(DigitalPresenceScore.business_id == biz.id)
            .order_by(DigitalPresenceScore.calculated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    sources = list(
        (
            await db.execute(
                select(AuditSource)
                .where(AuditSource.business_id == biz.id)
                .order_by(AuditSource.observed_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    src_by_key: dict[tuple[str, str], AuditSource] = {}
    for s_row in sources:
        k_exact = (s_row.platform, s_row.evidence_url or "")
        if k_exact not in src_by_key:
            src_by_key[k_exact] = s_row
        k_plat = (s_row.platform, "")
        if k_plat not in src_by_key:
            src_by_key[k_plat] = s_row

    # Fetch latest profile audit per profile
    profile_audits: list[dict[str, Any]] = []
    for p in profiles:
        pa = (
            await db.execute(
                select(SocialProfileAudit)
                .where(SocialProfileAudit.social_profile_id == p.id)
                .order_by(SocialProfileAudit.observed_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        act = None
        eng = None
        if pa is not None:
            act = (
                await db.execute(
                    select(SocialActivityMetric).where(SocialActivityMetric.audit_id == pa.id)
                )
            ).scalar_one_or_none()
            eng = (
                await db.execute(
                    select(SocialEngagementMetric).where(SocialEngagementMetric.audit_id == pa.id)
                )
            ).scalar_one_or_none()

        matched_src = src_by_key.get((p.platform, (pa.evidence_url if pa else p.profile_url) or "")) or src_by_key.get((p.platform, ""))

        profile_audits.append(
            {
                "profile_id": p.id,
                "platform": p.platform,
                "profile_url": p.profile_url,
                "normalized_url": p.normalized_url or p.profile_url,
                "username": (pa.username if pa else p.username),
                "display_name": (pa.profile_name if pa else p.display_name),
                "source_page_url": p.source_page_url,
                "is_verified_match": p.is_verified_match,
                "profile_verification_status": p.verification_status,
                "identity_match_status": p.identity_match_status,
                "corrected_by_user_id": p.corrected_by_user_id,
                "corrected_at": p.corrected_at,
                "audit_notes": p.audit_notes,
                "status_label": (pa.status_label if pa else p.status),
                "verification_status": (pa.verification_status if pa else "unverified"),
                "http_status": matched_src.http_status if matched_src else None,
                "error_detail": matched_src.error_detail if matched_src else None,
                "has_profile_picture": pa.has_profile_picture if pa else None,
                "bio_description": pa.bio_description if pa else None,
                "website_link": pa.website_link if pa else None,
                "website_link_works": pa.website_link_works if pa else None,
                "contact_info": pa.contact_info if pa else None,
                "profile_completeness_pct": pa.profile_completeness_pct if pa else None,
                "identity_match": pa.identity_match if pa else None,
                "source": pa.source if pa else p.source,
                "evidence_url": pa.evidence_url if pa else p.profile_url,
                "confidence": pa.confidence if pa else 0.0,
                "coverage": pa.coverage if pa else 0.0,
                "observed_at": pa.observed_at if pa else p.updated_at,
                "last_post_date": (
                    (pa.last_post_date if pa and pa.last_post_date else (act.latest_post_date if act else None))
                ),
                "posts_30_days": (
                    pa.posts_30_days if pa and pa.posts_30_days is not None else (act.posts_30d if act else None)
                ),
                "posts_90_days": (
                    pa.posts_90_days if pa and pa.posts_90_days is not None else (act.posts_90d if act else None)
                ),
                "follower_count": (
                    pa.follower_count if pa and pa.follower_count is not None else (eng.followers_count if eng else None)
                ),
                "activity": {
                    "posts_30d": act.posts_30d,
                    "posts_90d": act.posts_90d,
                    "latest_post_date": act.latest_post_date,
                    "posting_frequency_per_week": act.posting_frequency_per_week,
                    "activity_status": act.activity_status,
                }
                if act
                else None,
                "engagement": {
                    "followers_count": eng.followers_count,
                    "recent_likes": eng.recent_likes,
                    "recent_comments": eng.recent_comments,
                    "recent_views": eng.recent_views,
                    "engagement_rate": eng.engagement_rate,
                }
                if eng
                else None,
            }
        )

    # Platform overview map (including "Not Provided" for missing primary platforms)
    platform_status_summary: dict[str, str] = {}
    for plat in DISPLAY_PLATFORMS:
        matching = [pa for pa in profile_audits if pa["platform"] == plat]
        platform_status_summary[plat] = matching[0]["status_label"] if matching else "Not Provided"

    # Latest advertising audit per platform
    ad_rows = list(
        (
            await db.execute(
                select(AdvertisingAudit)
                .where(AdvertisingAudit.business_id == biz.id)
                .order_by(AdvertisingAudit.observed_at.desc())
            )
        )
        .scalars()
        .all()
    )
    latest_ads_by_plat: dict[str, AdvertisingAudit] = {}
    for row in ad_rows:
        if row.platform not in latest_ads_by_plat:
            latest_ads_by_plat[row.platform] = row

    advertising_audits: list[dict[str, Any]] = []
    for plat, row in latest_ads_by_plat.items():
        evs = list(
            (
                await db.execute(
                    select(AdvertisingEvidence).where(
                        AdvertisingEvidence.advertising_audit_id == row.id
                    )
                )
            )
            .scalars()
            .all()
        )
        advertising_audits.append(
            {
                "id": row.id,
                "platform": plat,
                "source": row.source,
                "evidence_url": row.evidence_url,
                "ad_status": row.ad_status,
                "verification_status": row.verification_status,
                "advertiser_name": row.advertiser_name,
                "identity_match": row.identity_match,
                "ads_count": row.ads_count,
                "regions": row.regions,
                "latest_ad_date": row.latest_ad_date,
                "confidence": row.confidence,
                "coverage": row.coverage,
                "observed_at": row.observed_at,
                "evidence_items": [
                    {
                        "evidence_url": e.evidence_url,
                        "creative_summary": e.creative_summary,
                        "ad_start_date": e.ad_start_date,
                        "ad_end_date": e.ad_end_date,
                        "region": e.region,
                    }
                    for e in evs
                ],
            }
        )

    recs = list(
        (
            await db.execute(
                select(SocialRecommendation)
                .where(SocialRecommendation.business_id == biz.id)
                .order_by(SocialRecommendation.created_at.asc())
            )
        )
        .scalars()
        .all()
    )

    score_diagnostics = _build_score_diagnostics(
        business=biz,
        latest_score=latest_score,
        profile_audits=profile_audits,
        platform_status_summary=platform_status_summary,
        advertising_audits=advertising_audits,
        sources=sources,
    )
    distributed_platform_scores = calculate_platform_distributed_scores(profile_audits)

    latest_tech_score = (
        await db.execute(
            select(BusinessScore)
            .where(BusinessScore.business_id == biz.id)
            .order_by(BusinessScore.calculated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    combined_summary, _ = await load_business_social_and_combined_summary(
        db, biz.id, latest_tech_score
    )

    latest_crawl = (
        await db.execute(
            select(WebsiteCrawlJob)
            .where(WebsiteCrawlJob.business_id == biz.id)
            .order_by(WebsiteCrawlJob.started_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    crawled_pages_rows: list[WebsiteCrawledPage] = []
    if latest_crawl is not None:
        crawled_pages_rows = list(
            (
                await db.execute(
                    select(WebsiteCrawledPage)
                    .where(WebsiteCrawledPage.crawl_job_id == latest_crawl.id)
                    .order_by(WebsiteCrawledPage.crawled_at.asc())
                )
            )
            .scalars()
            .all()
        )

    social_history_rows = list(
        (
            await db.execute(
                select(SocialAuditHistory)
                .where(SocialAuditHistory.business_id == biz.id)
                .order_by(SocialAuditHistory.started_at.desc())
                .limit(20)
            )
        )
        .scalars()
        .all()
    )

    verified_profiles_cnt = sum(
        1
        for pa in profile_audits
        if pa["is_verified_match"] or pa["profile_verification_status"] == "Verified"
    )
    manual_review_cnt = sum(
        1
        for pa in profile_audits
        if pa["profile_verification_status"] in ("Pending", "Manual Review")
        and not pa["is_verified_match"]
    )

    return {
        "business": {
            "id": biz.id,
            "name": biz.name,
            "category": biz.category,
            "website_url": biz.website_url,
            "city": biz.city,
            "country": biz.country,
        },
        "score_diagnostics": score_diagnostics,
        "distributed_platform_scores": distributed_platform_scores,
        "suggested_industry_preset": infer_industry_preset(biz.category),
        "available_presets": {
            k: v["label"] for k, v in INDUSTRY_WEIGHT_PRESETS.items()
        },
        "platform_search_links": build_platform_search_links(
            business_name=biz.name,
            city=biz.city,
            country=biz.country,
        ),
        "crawl_summary": {
            "crawl_job_id": latest_crawl.id if latest_crawl else None,
            "website_crawled": (latest_crawl.website_url if latest_crawl else biz.website_url),
            "crawl_status": latest_crawl.status if latest_crawl else "Not Crawled Yet",
            "started_at": latest_crawl.started_at if latest_crawl else None,
            "completed_at": latest_crawl.completed_at if latest_crawl else None,
            "total_pages_discovered": latest_crawl.pages_discovered if latest_crawl else 0,
            "pages_analyzed": latest_crawl.pages_processed if latest_crawl else 0,
            "failed_pages": latest_crawl.failed_pages if latest_crawl else 0,
            "total_social_profiles_detected": len(profile_audits),
            "verified_profiles": verified_profiles_cnt,
            "profiles_requiring_manual_verification": manual_review_cnt,
            "error_message": latest_crawl.error_message if latest_crawl else None,
        },
        "crawled_pages": [
            {
                "id": pg.id,
                "page_url": pg.page_url,
                "page_title": pg.page_title,
                "http_status": pg.http_status,
                "discovered_from": pg.discovered_from,
                "contains_social_links": pg.contains_social_links,
                "social_links_count": pg.social_links_count,
                "error_message": pg.error_message,
                "crawled_at": pg.crawled_at,
            }
            for pg in crawled_pages_rows
        ],
        "audit_history": [
            {
                "id": h.id,
                "audit_id": h.audit_id,
                "crawl_job_id": h.crawl_job_id,
                "initiated_by": h.initiated_by,
                "status": h.status,
                "started_at": h.started_at,
                "completed_at": h.completed_at,
                "summary": h.summary,
            }
            for h in social_history_rows
        ],
        "score": {
            "raw_score": latest_score.raw_score,
            "maximum_score": latest_score.maximum_score,  # always 65
            "display_score": combined_summary["social_score_display"],  # capped <= 65% out of 100
            "component_breakdown": latest_score.component_breakdown,
            "evidence_coverage": latest_score.evidence_coverage,
            "confidence": latest_score.confidence,
            "audit_period_days": latest_score.audit_period_days,
            "calculated_at": latest_score.calculated_at,
        }
        if latest_score
        else None,
        "platform_status_summary": platform_status_summary,
        "combined_summary": combined_summary,
        "profiles": profile_audits,
        "advertising_audits": advertising_audits,
        "recommendations": [
            {
                "id": r.id,
                "platform": r.platform,
                "code": r.code,
                "title": r.title,
                "verified_observation": r.verified_observation,
                "recommendation": r.recommendation,
                "ai_explanation": r.ai_explanation,
                "priority": r.priority,
                "status": r.status,
            }
            for r in recs
        ],
        "audit_sources": [
            {
                "id": s.id,
                "platform": s.platform,
                "source": s.source,
                "evidence_url": s.evidence_url,
                "verification_status": s.verification_status,
                "http_status": s.http_status,
                "error_detail": s.error_detail,
                "observed_at": s.observed_at,
            }
            for s in sources
        ],
    }


@router.post("/{business_id}/profiles", status_code=status.HTTP_201_CREATED)
async def save_social_profiles(
    business_id: str,
    payload: SocialProfileBulkInput,
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    biz = await _get_org_business(db, business_id, ctx.organization.id)

    raw_inputs: list[tuple[str, str]] = []
    for field_name in ("instagram", "facebook", "linkedin", "youtube", "tiktok", "x", "pinterest", "other"):
        val = getattr(payload, field_name)
        if val and val.strip():
            raw_inputs.append((field_name, val.strip()))
    for extra in payload.extra_urls:
        if extra and extra.strip():
            raw_inputs.append(("auto", extra.strip()))

    added, invalid = await upsert_social_profiles_for_business(
        db,
        business_id=biz.id,
        organization_id=ctx.organization.id,
        raw_inputs=raw_inputs,
        source="Manual Entry",
        is_verified_match=payload.is_verified_match,
        replace_existing=payload.replace_existing,
    )

    await log_activity(
        db,
        action="social.profiles_saved",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        resource_type="business",
        resource_id=biz.id,
        details={"added": len(added), "invalid": len(invalid)},
    )
    await db.commit()
    return {"added": added, "invalid": invalid}


@router.patch("/{business_id}/profiles/{profile_id}")
async def update_social_profile(
    business_id: str,
    profile_id: str,
    payload: SocialProfilePatch,
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await _get_org_business(db, business_id, ctx.organization.id)
    prof = (
        await db.execute(
            select(SocialProfile).where(
                SocialProfile.id == profile_id,
                SocialProfile.business_id == business_id,
                SocialProfile.organization_id == ctx.organization.id,
            )
        )
    ).scalar_one_or_none()
    if prof is None:
        raise HTTPException(status_code=404, detail="Social profile not found")

    if payload.is_verified_match is not None:
        prof.is_verified_match = payload.is_verified_match
        prof.verification_status = "Verified" if payload.is_verified_match else "Manual Review"
        prof.identity_match_status = "Matched" if payload.is_verified_match else "Manual Review"
    if payload.verification_status is not None:
        prof.verification_status = payload.verification_status
    if payload.identity_match_status is not None:
        prof.identity_match_status = payload.identity_match_status
    if payload.audit_notes is not None:
        prof.audit_notes = payload.audit_notes.strip() or None
    if payload.profile_url is not None:
        norm = normalize_social_url(payload.profile_url)
        if not norm:
            raise HTTPException(status_code=400, detail="Invalid URL format")
        try:
            validate_url_for_scan(norm)
        except SSRFBlockedError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        prof.profile_url = norm
        prof.normalized_url = norm
        prof.platform = detect_social_platform(norm)
        prof.username = extract_username_from_url(norm, prof.platform)

    prof.corrected_by_user_id = ctx.user.id
    prof.corrected_at = datetime.now(timezone.utc)
    if payload.is_verified_match is not None or payload.profile_url is not None:
        biz = await _get_org_business(db, business_id, ctx.organization.id)
        await db.flush()
        await run_social_and_ads_audit(
            db,
            business=biz,
            organization_id=ctx.organization.id,
            initiated_by=ctx.user.id,
            skip_commit=True,
            skip_history=True,
        )
    await log_activity(
        db,
        action="social.profile_updated",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        resource_type="social_profile",
        resource_id=prof.id,
        details={"profile_url": prof.profile_url, "verified": prof.is_verified_match},
    )
    await db.commit()
    return {
        "id": prof.id,
        "platform": prof.platform,
        "profile_url": prof.profile_url,
        "is_verified_match": prof.is_verified_match,
        "verification_status": prof.verification_status,
        "identity_match_status": prof.identity_match_status,
        "audit_notes": prof.audit_notes,
        "corrected_by_user_id": prof.corrected_by_user_id,
        "corrected_at": prof.corrected_at,
    }


@router.delete("/{business_id}/profiles/{profile_id}")
async def delete_social_profile(
    business_id: str,
    profile_id: str,
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    await _get_org_business(db, business_id, ctx.organization.id)
    await db.execute(
        delete(SocialProfile).where(
            SocialProfile.id == profile_id,
            SocialProfile.business_id == business_id,
            SocialProfile.organization_id == ctx.organization.id,
        )
    )
    await db.commit()
    return {"message": "Social profile removed"}


@router.delete("/{business_id}/data")
async def delete_social_and_ads_data(
    business_id: str,
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Retention & privacy control: delete all social and advertising records for a business."""
    biz = await _get_org_business(db, business_id, ctx.organization.id)
    for model in (
        AuditSource,
        SocialRecommendation,
        DigitalPresenceScore,
        AdvertisingEvidence,
        AdvertisingAudit,
        SocialEngagementMetric,
        SocialActivityMetric,
        SocialProfileAudit,
        SocialAuditHistory,
        WebsiteCrawledPage,
        WebsiteCrawlJob,
        SocialProfile,
    ):
        await db.execute(delete(model).where(model.business_id == biz.id))

    await log_activity(
        db,
        action="social.data_deleted",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        resource_type="business",
        resource_id=biz.id,
    )
    await db.commit()
    return {"message": "All social media and advertising audit records deleted for this business."}


@router.post("/{business_id}/run")
async def run_social_audit_endpoint(
    business_id: str,
    payload: RunSocialAuditRequest = RunSocialAuditRequest(),
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    scan_rate_limiter.check(f"social_audit:{ctx.organization.id}")
    biz = await _get_org_business(db, business_id, ctx.organization.id)

    summary = await run_social_and_ads_audit(
        db,
        business=biz,
        organization_id=ctx.organization.id,
        audit_period_days=payload.audit_period_days,
        active_days_threshold=payload.active_days_threshold,
        irregular_days_threshold=payload.irregular_days_threshold,
        initiated_by=ctx.user.id,
        industry_preset=payload.industry_preset,
    )
    await log_activity(
        db,
        action="social.audit_run",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        resource_type="business",
        resource_id=biz.id,
        details={
            "raw_score": summary["raw_score"],
            "maximum_score": summary["maximum_score"],
            "display_score": summary["display_score"],
        },
    )
    await db.commit()
    return summary


@router.post("/{business_id}/discover-from-website")
async def discover_socials_from_website(
    business_id: str,
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Crawl the business's saved website (SSRF-safe internal discovery) to detect social profiles,
    verify identity & activity, and save complete audit history.
    """
    scan_rate_limiter.check(f"social_crawl:{ctx.organization.id}")
    biz = await _get_org_business(db, business_id, ctx.organization.id)
    now = datetime.now(timezone.utc)

    if not biz.website_url or not biz.website_url.strip():
        job = WebsiteCrawlJob(
            business_id=biz.id,
            organization_id=ctx.organization.id,
            website_url=None,
            status="Unable to Complete",
            started_at=now,
            completed_at=now,
            error_message="No website URL recorded for this business.",
        )
        db.add(job)
        await db.flush()
        db.add(
            SocialAuditHistory(
                business_id=biz.id,
                organization_id=ctx.organization.id,
                crawl_job_id=job.id,
                initiated_by=ctx.user.id,
                status="Unable to Complete",
                started_at=now,
                completed_at=now,
                summary={"reason": "No website URL recorded."},
            )
        )
        await db.commit()
        return {
            "crawl_job_id": job.id,
            "status": "Unable to Complete",
            "pages_discovered": 0,
            "pages_processed": 0,
            "social_profiles_detected": 0,
            "message": "No website URL is saved. Add social media links manually.",
        }

    raw_url = biz.website_url.strip()
    if not raw_url.lower().startswith(("http://", "https://")):
        raw_url = f"https://{raw_url}"

    job = WebsiteCrawlJob(
        business_id=biz.id,
        organization_id=ctx.organization.id,
        website_url=raw_url,
        status="Running",
        started_at=now,
    )
    db.add(job)
    await db.flush()

    fetch = await safe_fetch_website(raw_url)
    if fetch.classification not in ("HTTPS Website", "HTTP Only") or not fetch.final_url:
        job.status = "Unable to Complete"
        job.completed_at = datetime.now(timezone.utc)
        job.error_message = fetch.error_message or f"Website unavailable ({fetch.classification})"
        db.add(
            SocialAuditHistory(
                business_id=biz.id,
                organization_id=ctx.organization.id,
                crawl_job_id=job.id,
                initiated_by=ctx.user.id,
                status="Unable to Complete",
                started_at=now,
                completed_at=job.completed_at,
                summary={"reason": job.error_message},
            )
        )
        await db.commit()
        return {
            "crawl_job_id": job.id,
            "status": "Unable to Complete",
            "pages_discovered": 0,
            "pages_processed": 0,
            "social_profiles_detected": 0,
            "message": job.error_message,
        }

    crawl_out = await crawl_website_for_social_profiles(
        fetch.final_url,
        homepage_html=fetch.html_content,
        homepage_status=fetch.http_status,
    )
    for pg in crawl_out.pages:
        db.add(
            WebsiteCrawledPage(
                crawl_job_id=job.id,
                business_id=biz.id,
                page_url=pg.page_url,
                page_title=pg.page_title,
                http_status=pg.http_status,
                discovered_from=pg.discovered_from,
                contains_social_links=pg.contains_social_links,
                social_links_count=pg.social_links_count,
                error_message=pg.error_message,
                crawled_at=pg.crawled_at,
            )
        )

    existing_rows = (
        await db.execute(select(SocialProfile).where(SocialProfile.business_id == biz.id))
    ).scalars().all()
    existing_set = set()
    for er in existing_rows:
        existing_set.add(er.profile_url)
        if er.normalized_url:
            existing_set.add(er.normalized_url)

    newly_added = 0
    for cand in crawl_out.detected_socials:
        if not is_valid_social_profile_url(cand.original_url):
            continue
        if cand.normalized_url in existing_set:
            continue
        existing_set.add(cand.normalized_url)
        newly_added += 1
        db.add(
            SocialProfile(
                business_id=biz.id,
                organization_id=ctx.organization.id,
                platform=cand.platform,
                profile_url=cand.original_url,
                normalized_url=cand.normalized_url,
                username=cand.username,
                source_page_url=cand.source_page_url,
                verification_status="Pending",
                identity_match_status="Pending",
                is_verified_match=False,
                status="Not Verified",
                source="Website Crawler",
            )
        )
    await db.flush()

    job.status = "Completed" if not crawl_out.robots_disallowed else "Unable to Complete"
    job.completed_at = datetime.now(timezone.utc)
    job.pages_discovered = crawl_out.pages_discovered
    job.pages_processed = crawl_out.pages_processed
    job.failed_pages = crawl_out.failed_pages
    job.social_profiles_detected = len(crawl_out.detected_socials)
    job.error_message = crawl_out.error_message

    summary = await run_social_and_ads_audit(
        db,
        business=biz,
        organization_id=ctx.organization.id,
        initiated_by=ctx.user.id,
        crawl_job_id=job.id,
        skip_commit=True,
    )
    await log_activity(
        db,
        action="social.website_discovery",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        resource_type="business",
        resource_id=biz.id,
        details={
            "pages_discovered": job.pages_discovered,
            "pages_processed": job.pages_processed,
            "social_profiles_detected": job.social_profiles_detected,
        },
    )
    await db.commit()
    return {
        "crawl_job_id": job.id,
        "status": job.status,
        "pages_discovered": job.pages_discovered,
        "pages_processed": job.pages_processed,
        "failed_pages": job.failed_pages,
        "social_profiles_detected": job.social_profiles_detected,
        "newly_saved_profiles": newly_added,
        "social_summary": summary,
    }


@router.post("/{business_id}/export/pdf")
async def export_social_pdf(
    business_id: str,
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    detail = await get_social_audit_detail(business_id=business_id, ctx=ctx, db=db)
    biz = detail["business"]
    score = detail["score"] or {}
    findings_like = [
        {
            "severity": r["priority"],
            "category": r["platform"],
            "title": r["title"],
            "evidence": r["verified_observation"],
        }
        for r in detail["recommendations"]
    ]
    for ad in detail["advertising_audits"]:
        findings_like.append(
            {
                "severity": "Informational",
                "category": ad["platform"],
                "title": f"Ads Status: {ad['ad_status']}",
                "evidence": f"Source: {ad['source']} | Evidence: {ad['evidence_url']}",
            }
        )

    settings = get_settings()
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    file_name = f"bizscope_social_ads_{ts}_{uuid.uuid4().hex[:6]}.pdf"
    out_path = Path(settings.EXPORT_STORAGE_DIR) / ctx.organization.id / file_name

    overview_text = (
        f"Digital Presence Display Score: {score.get('display_score', 'N/A')}/100 "
        f"(Actual Backend Score: {score.get('raw_score', 'N/A')}/{score.get('maximum_score', 65)}). "
        f"Evidence Coverage: {int((score.get('evidence_coverage') or 0) * 100)}%."
        if score
        else "Social media audit not run yet."
    )

    generate_pdf_report(
        out_path,
        organization_name=ctx.organization.brand_name or ctx.organization.name,
        brand_email=ctx.organization.brand_email or "",
        brand_phone=ctx.organization.brand_phone or "",
        brand_footer=ctx.organization.brand_footer or "",
        businesses_payload=[
            {
                "business": {
                    "name": biz["name"],
                    "category": biz["category"],
                    "city": biz.get("city"),
                    "country": biz.get("country"),
                    "website_url": biz.get("website_url"),
                    "website_classification": "Social & Ads Intelligence",
                },
                "scores": {
                    "technical_health_score": score.get("display_score", "N/A"),
                    "opportunity_score": f"{score.get('raw_score', 'N/A')}/65",
                }
                if score
                else None,
                "findings": findings_like,
                "ai_report": {
                    "provider": "deterministic_social_audit",
                    "business_overview": overview_text,
                    "suggested_services": [],
                },
            }
        ],
    )

    db.add(
        ExportRecord(
            organization_id=ctx.organization.id,
            user_id=ctx.user.id,
            export_type="pdf",
            file_name=file_name,
            file_path=str(out_path),
            filters_applied={"business_id": business_id, "type": "social_and_ads"},
            row_count=1,
        )
    )
    await db.commit()
    return FileResponse(path=out_path, filename=file_name, media_type="application/pdf")


@router.post("/{business_id}/search-platforms")
async def search_missing_social_platforms(
    business_id: str,
    payload: SocialPlatformSearchRequest = SocialPlatformSearchRequest(),
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    When a business from Maps/discovery has missing social media links,
    search across all 7 major social media platforms and return candidates + direct search links.
    """
    scan_rate_limiter.check(f"social_search:{ctx.organization.id}")
    biz = await _get_org_business(db, business_id, ctx.organization.id)

    existing_rows = (
        await db.execute(select(SocialProfile).where(SocialProfile.business_id == biz.id))
    ).scalars().all()
    existing_platforms = {r.platform for r in existing_rows}

    search_out = await search_social_platforms_for_business(
        business_name=biz.name,
        city=biz.city,
        country=biz.country,
        business_website=biz.website_url,
        existing_platforms=existing_platforms,
        probe_handles=payload.probe_handles,
    )

    auto_saved: list[dict[str, Any]] = []
    if payload.auto_save_matched:
        matched_inputs = [
            (cand["platform"], cand["profile_url"])
            for cand in search_out["candidates"]
            if cand.get("identity_match") is True
        ]
        if matched_inputs:
            added, _ = await upsert_social_profiles_for_business(
                db,
                business_id=biz.id,
                organization_id=ctx.organization.id,
                raw_inputs=matched_inputs,
                source="Social Platform Search",
                is_verified_match=False,
                replace_existing=False,
            )
            auto_saved = added

    await db.flush()
    if auto_saved or existing_rows:
        await run_social_and_ads_audit(
            db,
            business=biz,
            organization_id=ctx.organization.id,
            initiated_by=ctx.user.id,
            skip_commit=True,
            skip_history=True,
        )

    await log_activity(
        db,
        action="social.platform_search",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        resource_type="business",
        resource_id=biz.id,
        details={
            "missing_platforms": search_out["missing_platforms"],
            "candidates_found": len(search_out["candidates"]),
            "auto_saved": len(auto_saved),
        },
    )
    await db.commit()
    return {
        **search_out,
        "auto_saved": auto_saved,
    }


@router.post("/{business_id}/advertising/manual-evidence")
async def record_manual_ad_evidence(
    business_id: str,
    payload: ManualAdEvidenceRequest,
    ctx: CurrentContext = Depends(require_roles(*EDITOR_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Record manual operator verification for Meta Ad Library (or other ad transparency source)
    without requiring a paid or restricted Meta Ad Library API token.
    """
    biz = await _get_org_business(db, business_id, ctx.organization.id)
    plat = (payload.platform or "meta_ads").strip().lower()
    if plat not in ("meta_ads", "google_ads", "linkedin_ads", "tiktok_ads", "youtube_ads"):
        raise HTTPException(status_code=400, detail=f"Unsupported advertising platform '{payload.platform}'.")

    if payload.evidence_url and payload.evidence_url.strip():
        ev_url = payload.evidence_url.strip()
        if not ev_url.lower().startswith(("http://", "https://")):
            raise HTTPException(status_code=400, detail="Evidence URL must use http:// or https://.")

    try:
        ad_res = build_manual_meta_ad_evidence(
            business_name=biz.name,
            country=biz.country,
            ad_status=payload.ad_status,
            advertiser_name=payload.advertiser_name,
            identity_match=payload.identity_match,
            ads_count=payload.ads_count,
            evidence_url=payload.evidence_url,
            creative_summary=payload.creative_summary,
            region=payload.region,
            recorded_by=ctx.user.email,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if plat != "meta_ads":
        ad_res.platform = plat
        ad_res.source = f"Manual {plat.replace('_', ' ').title()} Verification"

    now = datetime.now(timezone.utc)
    ad_row = AdvertisingAudit(
        business_id=biz.id,
        organization_id=ctx.organization.id,
        platform=ad_res.platform,
        source=ad_res.source,
        evidence_url=ad_res.evidence_url,
        audit_period_days=90,
        verification_status=ad_res.verification_status,
        ad_status=ad_res.ad_status,
        advertiser_name=ad_res.advertiser_name,
        identity_match=ad_res.identity_match,
        ads_count=ad_res.ads_count,
        regions=ad_res.regions,
        latest_ad_date=ad_res.latest_ad_date,
        collected_metrics=ad_res.collected_metrics,
        confidence=ad_res.confidence,
        coverage=ad_res.coverage,
        observed_at=now,
    )
    db.add(ad_row)
    await db.flush()

    for ev in ad_res.evidence_items:
        db.add(
            AdvertisingEvidence(
                advertising_audit_id=ad_row.id,
                business_id=biz.id,
                platform=ad_res.platform,
                source=ad_res.source,
                evidence_url=ev.get("evidence_url"),
                audit_period_days=90,
                verification_status=ad_res.verification_status,
                creative_summary=ev.get("creative_summary"),
                region=ev.get("region"),
                collected_metrics=ev.get("collected_metrics") or {},
                confidence=ad_res.confidence,
                coverage=ad_res.coverage,
                observed_at=now,
            )
        )

    db.add(
        AuditSource(
            business_id=biz.id,
            platform=ad_res.platform,
            source=ad_res.source,
            evidence_url=ad_res.evidence_url,
            audit_period_days=90,
            verification_status=ad_res.verification_status,
            collected_metrics=ad_res.collected_metrics,
            confidence=ad_res.confidence,
            coverage=ad_res.coverage,
            observed_at=now,
        )
    )

    await log_activity(
        db,
        action="social.manual_ad_evidence",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        resource_type="business",
        resource_id=biz.id,
        details={
            "platform": ad_res.platform,
            "ad_status": ad_res.ad_status,
            "advertiser_name": ad_res.advertiser_name,
            "ads_count": ad_res.ads_count,
        },
    )
    await db.flush()
    await run_social_and_ads_audit(
        db,
        business=biz,
        organization_id=ctx.organization.id,
        initiated_by=ctx.user.id,
        skip_commit=True,
        skip_history=True,
    )
    await db.commit()

    return {
        "id": ad_row.id,
        "platform": ad_row.platform,
        "source": ad_row.source,
        "ad_status": ad_row.ad_status,
        "verification_status": ad_row.verification_status,
        "advertiser_name": ad_row.advertiser_name,
        "identity_match": ad_row.identity_match,
        "ads_count": ad_row.ads_count,
        "evidence_url": ad_row.evidence_url,
        "observed_at": ad_row.observed_at,
    }
