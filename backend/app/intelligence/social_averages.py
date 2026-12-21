from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import BusinessScore
from app.models.social import (
    DigitalPresenceScore,
    SocialActivityMetric,
    SocialProfile,
    SocialProfileAudit,
)


def cap_display_65(raw_val: float) -> int:
    """Display a /65 score out of 100 without ever exceeding 65%."""
    return max(0, min(65, int(round(raw_val))))


def compute_social_and_combined_summary(
    *,
    profiles: list[Any],
    latest_audits: list[Any],
    activity_metrics: list[Any],
    latest_tech_score: Any | None,
    latest_dp_score: Any | None,
) -> dict[str, Any]:
    """Compute /65 raw scores and <=65% (/100) display scores for Tech, Social, Combined Avg & Opportunity.

    Computes averages strictly from persisted observed records; never invents missing metrics.
    """
    tech_raw: Optional[float] = None
    tech_display: Optional[int] = None
    opp_raw: Optional[float] = None
    opp_display: Optional[int] = None
    if latest_tech_score is not None:
        tb = getattr(latest_tech_score, "technical_breakdown", None) or {}
        if isinstance(tb, dict) and tb.get("raw_score") is not None and tb.get("maximum_score") == 65:
            tech_raw = round(min(65.0, float(tb["raw_score"])), 2)
        else:
            tech_raw = round(min(65.0, (float(latest_tech_score.technical_health_score) / 100.0) * 65.0), 2)
        tech_display = cap_display_65(tech_raw)

        if isinstance(tb, dict) and tb.get("opportunity_raw") is not None and tb.get("opportunity_max") == 65:
            opp_raw = round(min(65.0, float(tb["opportunity_raw"])), 2)
        else:
            opp_raw = round(min(65.0, (float(latest_tech_score.opportunity_score) / 100.0) * 65.0), 2)
        opp_display = cap_display_65(opp_raw)

    social_raw: Optional[float] = None
    social_display: Optional[int] = None
    if latest_dp_score is not None:
        social_raw = round(min(65.0, float(latest_dp_score.raw_score)), 2)
        social_display = cap_display_65(social_raw)

    raw_parts = [v for v in (tech_raw, social_raw) if v is not None]
    if raw_parts:
        combined_average_raw: Optional[float] = round(min(65.0, sum(raw_parts) / len(raw_parts)), 2)
        combined_average_display: Optional[int] = cap_display_65(combined_average_raw)
    else:
        combined_average_raw = None
        combined_average_display = None

    def _get(obj: Any, key: str, default: Any = None) -> Any:
        return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)

    ig_profile = next((p for p in profiles if _get(p, "platform") == "instagram"), None)
    ig_audit = next((a for a in latest_audits if _get(a, "platform") == "instagram"), None)
    ig_activity = next((m for m in activity_metrics if _get(m, "platform") == "instagram"), None)

    instagram_status = (
        _get(ig_audit, "status_label")
        if ig_audit is not None
        else (_get(ig_profile, "status") if ig_profile is not None else "Not Provided")
    )

    completeness_vals = [
        float(v)
        for a in latest_audits
        if (v := _get(a, "profile_completeness_pct")) is not None
    ]
    posts_30d_vals = [
        int(v) for m in activity_metrics if (v := _get(m, "posts_30d")) is not None
    ]
    posts_90d_vals = [
        int(v) for m in activity_metrics if (v := _get(m, "posts_90d")) is not None
    ]

    social_averages = {
        "profiles_count": len(profiles),
        "platforms_linked": [_get(p, "platform") for p in profiles],
        "instagram_status": instagram_status,
        "instagram_url": _get(ig_profile, "profile_url") if ig_profile is not None else None,
        "instagram_completeness_pct": _get(ig_audit, "profile_completeness_pct") if ig_audit else None,
        "instagram_posts_30d": _get(ig_activity, "posts_30d") if ig_activity else None,
        "instagram_posts_90d": _get(ig_activity, "posts_90d") if ig_activity else None,
        "avg_completeness_pct": (
            round(sum(completeness_vals) / len(completeness_vals), 1)
            if completeness_vals
            else None
        ),
        "avg_posts_30d": (
            round(sum(posts_30d_vals) / len(posts_30d_vals), 1)
            if posts_30d_vals
            else None
        ),
        "avg_posts_90d": (
            round(sum(posts_90d_vals) / len(posts_90d_vals), 1)
            if posts_90d_vals
            else None
        ),
    }

    return {
        "technical_health_raw": tech_raw,
        "technical_health_display": tech_display,
        "technical_maximum_score": 65,
        "opportunity_raw": opp_raw,
        "opportunity_display": opp_display,
        "opportunity_maximum_score": 65,
        "social_score_raw": social_raw,
        "social_score_display": social_display,
        "social_maximum_score": 65,
        "combined_average_raw": combined_average_raw,
        "combined_average_display": combined_average_display,
        "combined_maximum_score": 65,
        "scored_dimensions_count": len(raw_parts),
        "social_averages": social_averages,
    }


async def load_business_social_and_combined_summary(
    db: AsyncSession,
    business_id: str,
    latest_tech_score: BusinessScore | None,
) -> tuple[dict[str, Any], DigitalPresenceScore | None]:
    """Load latest social profiles, audits, activity metrics, and DigitalPresenceScore for a business."""
    profiles = list(
        (
            await db.execute(
                select(SocialProfile)
                .where(SocialProfile.business_id == business_id)
                .order_by(SocialProfile.created_at.asc())
            )
        )
        .scalars()
        .all()
    )

    latest_dp_score = (
        await db.execute(
            select(DigitalPresenceScore)
            .where(DigitalPresenceScore.business_id == business_id)
            .order_by(DigitalPresenceScore.calculated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    latest_audits: list[SocialProfileAudit] = []
    activity_metrics: list[SocialActivityMetric] = []
    for prof in profiles:
        pa = (
            await db.execute(
                select(SocialProfileAudit)
                .where(SocialProfileAudit.social_profile_id == prof.id)
                .order_by(SocialProfileAudit.observed_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if pa is not None:
            latest_audits.append(pa)
            act = (
                await db.execute(
                    select(SocialActivityMetric).where(SocialActivityMetric.audit_id == pa.id)
                )
            ).scalar_one_or_none()
            if act is not None:
                activity_metrics.append(act)

    summary = compute_social_and_combined_summary(
        profiles=profiles,
        latest_audits=latest_audits,
        activity_metrics=activity_metrics,
        latest_tech_score=latest_tech_score,
        latest_dp_score=latest_dp_score,
    )
    return summary, latest_dp_score
