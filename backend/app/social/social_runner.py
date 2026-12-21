from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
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
)
from app.services.activity import record_usage
from app.social.advertising.google_ads import inspect_google_ads
from app.social.advertising.meta_ads import AdAuditResult, inspect_meta_ads
from app.social.advertising.other_ads import inspect_planned_ad_platforms
from app.social.platforms import get_platform_inspector
from app.social.platforms.base import PlatformInspectionResult
from app.social.scoring_65 import calculate_digital_presence_score_65
from app.social.social_recommendations import generate_social_recommendations


async def run_social_and_ads_audit(
    db: AsyncSession,
    *,
    business: Business,
    organization_id: str,
    audit_period_days: int = 90,
    active_days_threshold: int | None = None,
    irregular_days_threshold: int | None = None,
    audit_session_id: Optional[str] = None,
    initiated_by: Optional[str] = None,
    crawl_job_id: Optional[str] = None,
    industry_preset: Optional[str] = None,
    skip_commit: bool = False,
    skip_history: bool = False,
) -> dict[str, Any]:
    """
    Execute complete Social Media & Digital Advertising Intelligence audit for a business,
    persisting all normalized tables, SocialAuditHistory, and computing both raw_score (/65)
    and display_score (/100).
    """
    settings = get_settings()
    active_days = active_days_threshold or settings.SOCIAL_ACTIVE_DAYS_THRESHOLD
    irregular_days = irregular_days_threshold or settings.SOCIAL_IRREGULAR_DAYS_THRESHOLD
    started_at = datetime.now(timezone.utc)
    now = started_at

    profiles = list(
        (
            await db.execute(
                select(SocialProfile).where(
                    SocialProfile.business_id == business.id,
                    SocialProfile.organization_id == organization_id,
                )
            )
        )
        .scalars()
        .all()
    )

    profile_results: list[PlatformInspectionResult] = []
    for prof in profiles:
        inspector = get_platform_inspector(prof.platform)
        res = await inspector.inspect(
            profile_url=prof.profile_url,
            username=prof.username,
            business_name=business.name,
            business_website=business.website_url,
            active_days_threshold=active_days,
            irregular_days_threshold=irregular_days,
        )
        is_first_party_site_link = prof.source in ("Website Crawler", "Website HTML Extraction")
        if prof.is_verified_match or (is_first_party_site_link and res.identity_match is None):
            res.identity_match = True
            if res.verification_status == "unverified":
                res.verification_status = "verified"
        profile_results.append(res)

        prof.status = res.status_label
        if res.verification_status == "verified" or prof.is_verified_match:
            prof.verification_status = "Verified"
        elif res.verification_status == "manual_review":
            prof.verification_status = "Manual Review"
        elif res.verification_status == "private":
            prof.verification_status = "Private"
        elif res.verification_status == "inaccessible":
            prof.verification_status = "Unavailable"
        elif res.verification_status == "invalid":
            prof.verification_status = "Invalid"
        else:
            prof.verification_status = "Pending"

        if res.identity_match is True or prof.is_verified_match:
            prof.identity_match_status = "Matched"
        elif res.identity_match is False:
            prof.identity_match_status = "Manual Review"
        else:
            prof.identity_match_status = "Pending"

        if res.profile_name and not prof.display_name:
            prof.display_name = res.profile_name

        eng_snapshot = {
            "followers_count": res.followers_count,
            "recent_likes": res.recent_likes,
            "recent_comments": res.recent_comments,
            "recent_views": res.recent_views,
            "engagement_rate": res.engagement_rate,
        }

        audit_row = SocialProfileAudit(
            business_id=business.id,
            organization_id=organization_id,
            social_profile_id=prof.id,
            audit_session_id=audit_session_id,
            platform=prof.platform,
            source=res.source,
            evidence_url=res.evidence_url,
            audit_period_days=audit_period_days,
            verification_status=res.verification_status,
            status_label=res.status_label,
            activity_status=res.activity_status,
            last_post_date=res.latest_post_date,
            posts_30_days=res.posts_30d,
            posts_90_days=res.posts_90d,
            follower_count=res.followers_count,
            engagement_metrics=eng_snapshot,
            evidence_coverage=res.coverage,
            audited_at=now,
            profile_name=res.profile_name,
            username=res.username,
            has_profile_picture=res.has_profile_picture,
            bio_description=res.bio_description,
            website_link=res.website_link,
            website_link_works=res.website_link_works,
            contact_info=res.contact_info,
            profile_completeness_pct=res.profile_completeness_pct,
            identity_match=res.identity_match,
            collected_metrics=res.collected_metrics,
            confidence=res.confidence,
            coverage=res.coverage,
            observed_at=now,
        )
        db.add(audit_row)
        await db.flush()

        db.add(
            SocialActivityMetric(
                audit_id=audit_row.id,
                business_id=business.id,
                platform=prof.platform,
                source=res.source,
                evidence_url=res.evidence_url,
                audit_period_days=audit_period_days,
                verification_status=res.verification_status,
                posts_30d=res.posts_30d,
                posts_90d=res.posts_90d,
                latest_post_date=res.latest_post_date,
                posting_frequency_per_week=res.posting_frequency_per_week,
                activity_status=res.activity_status,
                collected_metrics={
                    "active_days_threshold": active_days,
                    "irregular_days_threshold": irregular_days,
                },
                confidence=res.confidence,
                coverage=res.coverage,
                observed_at=now,
            )
        )

        db.add(
            SocialEngagementMetric(
                audit_id=audit_row.id,
                business_id=business.id,
                platform=prof.platform,
                source=res.source,
                evidence_url=res.evidence_url,
                audit_period_days=audit_period_days,
                verification_status=res.verification_status,
                followers_count=res.followers_count,
                recent_likes=res.recent_likes,
                recent_comments=res.recent_comments,
                recent_views=res.recent_views,
                engagement_rate=res.engagement_rate,
                collected_metrics=res.collected_metrics,
                confidence=res.confidence,
                coverage=res.coverage,
                observed_at=now,
            )
        )

        db.add(
            AuditSource(
                business_id=business.id,
                platform=prof.platform,
                source=res.source,
                evidence_url=res.evidence_url,
                audit_period_days=audit_period_days,
                verification_status=res.verification_status,
                http_status=res.http_status,
                error_detail=res.error_detail,
                collected_metrics=res.collected_metrics,
                confidence=res.confidence,
                coverage=res.coverage,
                observed_at=now,
            )
        )

    # Advertising intelligence checks (Google Ads, Meta Ads, LinkedIn/TikTok/YouTube Ads)
    google_ad = await inspect_google_ads(
        business_name=business.name,
        website_domain=business.normalized_domain,
    )
    meta_ad = await inspect_meta_ads(
        business_name=business.name,
        country=business.country,
    )
    if meta_ad.verification_status == "unverified":
        # Preserve previous manual Meta Ad Library verification if recorded earlier
        prior_manual_meta = (
            await db.execute(
                select(AdvertisingAudit)
                .where(
                    AdvertisingAudit.business_id == business.id,
                    AdvertisingAudit.platform == "meta_ads",
                    AdvertisingAudit.source == "Manual Meta Ad Library Verification",
                )
                .order_by(AdvertisingAudit.observed_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if prior_manual_meta is not None:
            meta_ad = AdAuditResult(
                platform="meta_ads",
                source=prior_manual_meta.source,
                evidence_url=prior_manual_meta.evidence_url or meta_ad.evidence_url,
                verification_status=prior_manual_meta.verification_status,
                ad_status=prior_manual_meta.ad_status,
                advertiser_name=prior_manual_meta.advertiser_name,
                identity_match=prior_manual_meta.identity_match,
                ads_count=prior_manual_meta.ads_count,
                regions=prior_manual_meta.regions or meta_ad.regions,
                latest_ad_date=prior_manual_meta.latest_ad_date,
                collected_metrics=prior_manual_meta.collected_metrics or {},
                confidence=prior_manual_meta.confidence,
                coverage=prior_manual_meta.coverage,
            )
    planned_ads = inspect_planned_ad_platforms(business_name=business.name)
    ad_results: list[AdAuditResult] = [google_ad, meta_ad, *planned_ads]

    for ad in ad_results:
        ad_row = AdvertisingAudit(
            business_id=business.id,
            organization_id=organization_id,
            platform=ad.platform,
            source=ad.source,
            evidence_url=ad.evidence_url,
            audit_period_days=audit_period_days,
            verification_status=ad.verification_status,
            ad_status=ad.ad_status,
            advertiser_name=ad.advertiser_name,
            identity_match=ad.identity_match,
            ads_count=ad.ads_count,
            regions=ad.regions,
            latest_ad_date=ad.latest_ad_date,
            collected_metrics=ad.collected_metrics,
            confidence=ad.confidence,
            coverage=ad.coverage,
            observed_at=now,
        )
        db.add(ad_row)
        await db.flush()

        for ev in ad.evidence_items:
            db.add(
                AdvertisingEvidence(
                    advertising_audit_id=ad_row.id,
                    business_id=business.id,
                    platform=ad.platform,
                    source=ad.source,
                    evidence_url=ev.get("evidence_url"),
                    audit_period_days=audit_period_days,
                    verification_status=ad.verification_status,
                    creative_summary=ev.get("creative_summary"),
                    ad_start_date=ev.get("ad_start_date"),
                    ad_end_date=ev.get("ad_end_date"),
                    region=ev.get("region"),
                    collected_metrics=ev.get("collected_metrics") or {},
                    confidence=ad.confidence,
                    coverage=ad.coverage,
                    observed_at=now,
                )
            )

        db.add(
            AuditSource(
                business_id=business.id,
                platform=ad.platform,
                source=ad.source,
                evidence_url=ad.evidence_url,
                audit_period_days=audit_period_days,
                verification_status=ad.verification_status,
                error_detail=ad.error_detail,
                collected_metrics=ad.collected_metrics,
                confidence=ad.confidence,
                coverage=ad.coverage,
                observed_at=now,
            )
        )

    # Compute 65-point score & normalized /100 display score
    score_data = calculate_digital_presence_score_65(
        profile_results=profile_results,
        ad_results=ad_results,
        industry_preset=industry_preset or "general",
    )
    score_row = DigitalPresenceScore(
        business_id=business.id,
        organization_id=organization_id,
        raw_score=score_data["raw_score"],
        maximum_score=score_data["maximum_score"],
        display_score=score_data["display_score"],
        component_breakdown=score_data["component_breakdown"],
        evidence_coverage=score_data["evidence_coverage"],
        confidence=score_data["confidence"],
        audit_period_days=audit_period_days,
        calculated_at=now,
    )
    db.add(score_row)

    # Refresh social recommendations
    await db.execute(
        delete(SocialRecommendation).where(
            SocialRecommendation.business_id == business.id,
            SocialRecommendation.organization_id == organization_id,
        )
    )
    recs = generate_social_recommendations(
        business_name=business.name,
        profile_results=profile_results,
        ad_results=ad_results,
    )
    for r in recs:
        db.add(
            SocialRecommendation(
                business_id=business.id,
                organization_id=organization_id,
                **r,
            )
        )

    completed_at = datetime.now(timezone.utc)
    verified_count = sum(1 for r in profile_results if r.verification_status == "verified")
    manual_review_count = sum(1 for r in profile_results if r.verification_status in ("manual_review", "unverified"))
    hist_status = "Completed" if profiles else "Completed (No Profiles)"
    if not skip_history:
        db.add(
            SocialAuditHistory(
                business_id=business.id,
                organization_id=organization_id,
                audit_id=audit_session_id,
                crawl_job_id=crawl_job_id,
                initiated_by=initiated_by,
                status=hist_status,
                started_at=started_at,
                completed_at=completed_at,
                summary={
                    "profiles_audited": len(profile_results),
                    "verified_profiles": verified_count,
                    "manual_review_profiles": manual_review_count,
                    "ads_checked": len(ad_results),
                    "raw_score": score_row.raw_score,
                    "maximum_score": score_row.maximum_score,
                    "display_score": score_row.display_score,
                },
            )
        )
        await record_usage(db, organization_id=organization_id, metric_name="social_audit", quantity=1)
    if not skip_commit:
        await db.commit()

    return {
        "business_id": business.id,
        "audit_id": audit_session_id,
        "raw_score": score_row.raw_score,
        "maximum_score": score_row.maximum_score,
        "display_score": score_row.display_score,
        "profiles_audited": len(profile_results),
        "ads_checked": len(ad_results),
        "calculated_at": now,
    }
