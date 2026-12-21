from typing import Any

from app.social.advertising.meta_ads import AdAuditResult
from app.social.platforms.base import PlatformInspectionResult

MAX_DIGITAL_PRESENCE_SCORE = 65

SCORE_WEIGHTS: dict[str, int] = {
    "social_profile_presence": 10,
    "recent_activity": 15,
    "posting_consistency": 10,
    "public_engagement": 8,
    "profile_completeness": 7,
    "cross_platform_presence": 5,
    "advertising_transparency": 5,
    "business_identity_consistency": 5,
}

INDUSTRY_WEIGHT_PRESETS: dict[str, dict[str, Any]] = {
    "general": {
        "label": "General Business (Default)",
        "weights": dict(SCORE_WEIGHTS),
    },
    "local_consumer": {
        "label": "Local Consumer (Food, Salon, Retail, Clinics)",
        "weights": {
            "social_profile_presence": 9,
            "recent_activity": 16,
            "posting_consistency": 11,
            "public_engagement": 10,
            "profile_completeness": 6,
            "cross_platform_presence": 4,
            "advertising_transparency": 5,
            "business_identity_consistency": 4,
        },
    },
    "b2b_services": {
        "label": "B2B & Services (Agencies, Contractors, Consulting)",
        "weights": {
            "social_profile_presence": 10,
            "recent_activity": 12,
            "posting_consistency": 8,
            "public_engagement": 6,
            "profile_completeness": 10,
            "cross_platform_presence": 5,
            "advertising_transparency": 6,
            "business_identity_consistency": 8,
        },
    },
    "ecommerce": {
        "label": "E-Commerce & Growth Brands",
        "weights": {
            "social_profile_presence": 8,
            "recent_activity": 14,
            "posting_consistency": 10,
            "public_engagement": 9,
            "profile_completeness": 6,
            "cross_platform_presence": 7,
            "advertising_transparency": 7,
            "business_identity_consistency": 4,
        },
    },
}


def infer_industry_preset(category: str | None) -> str:
    cat = (category or "").lower()
    if any(k in cat for k in ("restaurant", "cafe", "salon", "spa", "gym", "clinic", "dental", "hotel", "bakery", "retail")):
        return "local_consumer"
    if any(k in cat for k in ("ecommerce", "e-commerce", "store", "shop", "fashion", "boutique")):
        return "ecommerce"
    if any(k in cat for k in ("waterproof", "construct", "consulting", "agency", "software", "it", "manufactur", "real estate", "legal", "repair")):
        return "b2b_services"
    return "general"


def calculate_digital_presence_score_65(
    *,
    profile_results: list[PlatformInspectionResult],
    ad_results: list[AdAuditResult],
    industry_preset: str = "general",
) -> dict[str, Any]:
    """
    Deterministic 65-point Digital Presence Score calculation.
    - Denominator is strictly 65 (`maximum_score = 65`).
    - `display_score = min(65, round(raw_score))` (displayed out of 100, never exceeding 65%).
    - Tracks evidence_coverage & confidence separately without inventing metrics.
    """
    total_profiles = len(profile_results)

    # 1. Social profile presence (max 10)
    if total_profiles == 0:
        presence_pts = 0.0
        presence_status = "not_provided"
    else:
        accessible_count = sum(
            1
            for p in profile_results
            if p.status_label not in ("Unable to Access",) or p.identity_match is True
        )
        presence_pts = min(10.0, round((accessible_count / max(1, min(total_profiles, 3))) * 10.0, 2))
        if presence_pts == 0 and total_profiles > 0:
            presence_pts = 3.0  # URL supplied even if platform blocked automated access
        presence_status = "verified" if accessible_count > 0 else "unverified"

    # 2. Recent activity (max 15)
    activity_measured = [p for p in profile_results if p.activity_status in ("Active", "Irregular", "Inactive")]
    if not activity_measured:
        activity_pts = 0.0
        activity_status = "unverified"
    else:
        if any(p.activity_status == "Active" for p in activity_measured):
            activity_pts = 15.0
        elif any(p.activity_status == "Irregular" for p in activity_measured):
            activity_pts = 8.0
        else:
            activity_pts = 2.0
        activity_status = "verified"

    # 3. Posting consistency (max 10)
    freq_measured = [p for p in profile_results if p.posting_frequency_per_week is not None]
    if not freq_measured:
        consistency_pts = 0.0
        consistency_status = "unverified"
    else:
        max_freq = max(p.posting_frequency_per_week or 0.0 for p in freq_measured)
        if max_freq >= 2.0:
            consistency_pts = 10.0
        elif max_freq >= 0.75:
            consistency_pts = 7.0
        elif max_freq > 0:
            consistency_pts = 4.0
        else:
            consistency_pts = 1.0
        consistency_status = "verified"

    # 4. Public engagement (max 8)
    eng_measured = [
        p
        for p in profile_results
        if p.followers_count is not None
        or p.recent_likes is not None
        or p.recent_comments is not None
        or p.recent_views is not None
    ]
    if not eng_measured:
        engagement_pts = 0.0
        engagement_status = "unverified"
    else:
        best_followers = max((p.followers_count or 0) for p in eng_measured)
        best_views = max((p.recent_views or 0) for p in eng_measured)
        if best_followers >= 1000 or best_views >= 5000:
            engagement_pts = 8.0
        elif best_followers >= 100 or best_views >= 500:
            engagement_pts = 5.0
        else:
            engagement_pts = 3.0
        engagement_status = "verified"

    # 5. Profile completeness (max 7)
    comp_measured = [p.profile_completeness_pct for p in profile_results if p.profile_completeness_pct is not None]
    if not comp_measured:
        completeness_pts = 0.0
        completeness_status = "unverified"
    else:
        avg_comp = sum(comp_measured) / len(comp_measured)
        completeness_pts = round((avg_comp / 100.0) * 7.0, 2)
        completeness_status = "verified"

    # 6. Cross-platform presence (max 5)
    distinct_platforms = {p.platform for p in profile_results}
    if not distinct_platforms:
        cross_pts = 0.0
        cross_status = "not_provided"
    else:
        cross_pts = min(5.0, round((len(distinct_platforms) / 4.0) * 5.0, 2))
        cross_status = "verified"

    # 7. Advertising transparency (max 5)
    verified_ads = [a for a in ad_results if a.verification_status == "verified"]
    if not verified_ads:
        ad_pts = 0.0
        ad_status = "unverified"
    else:
        if any(a.ad_status == "Active ads found" for a in verified_ads):
            ad_pts = 5.0
        elif any(a.ad_status == "Historical ads found" for a in verified_ads):
            ad_pts = 3.5
        elif any(a.ad_status == "No ads found in checked sources" for a in verified_ads):
            ad_pts = 2.0
        else:
            ad_pts = 1.0
        ad_status = "verified"

    # 8. Business identity consistency (max 5)
    id_checked = [p for p in profile_results if p.identity_match is not None]
    if not id_checked:
        identity_pts = 0.0
        identity_status = "unverified"
    else:
        matches = sum(1 for p in id_checked if p.identity_match is True)
        identity_pts = round((matches / len(id_checked)) * 5.0, 2)
        identity_status = "verified"

    preset_key = industry_preset if industry_preset in INDUSTRY_WEIGHT_PRESETS else "general"
    preset_weights: dict[str, int] = INDUSTRY_WEIGHT_PRESETS[preset_key]["weights"]

    def _scale(key: str, base_score: float, status: str) -> dict[str, Any]:
        base_max = float(SCORE_WEIGHTS[key])
        target_max = float(preset_weights[key])
        scaled = round((base_score / base_max) * target_max, 2) if base_max > 0 else 0.0
        return {"score": scaled, "max": int(target_max), "status": status}

    components = {
        "social_profile_presence": _scale("social_profile_presence", presence_pts, presence_status),
        "recent_activity": _scale("recent_activity", activity_pts, activity_status),
        "posting_consistency": _scale("posting_consistency", consistency_pts, consistency_status),
        "public_engagement": _scale("public_engagement", engagement_pts, engagement_status),
        "profile_completeness": _scale("profile_completeness", completeness_pts, completeness_status),
        "cross_platform_presence": _scale("cross_platform_presence", cross_pts, cross_status),
        "advertising_transparency": _scale("advertising_transparency", ad_pts, ad_status),
        "business_identity_consistency": _scale("business_identity_consistency", identity_pts, identity_status),
    }

    raw_score = round(sum(c["score"] for c in components.values()), 2)
    raw_score = max(0.0, min(float(MAX_DIGITAL_PRESENCE_SCORE), raw_score))
    display_score = min(MAX_DIGITAL_PRESENCE_SCORE, int(round(raw_score)))

    verified_components = sum(1 for c in components.values() if c["status"] == "verified")
    evidence_coverage = round(verified_components / len(components), 2)

    all_conf = [p.confidence for p in profile_results] + [a.confidence for a in ad_results]
    confidence = round(sum(all_conf) / len(all_conf), 2) if all_conf else 0.0

    return {
        "raw_score": raw_score,
        "maximum_score": MAX_DIGITAL_PRESENCE_SCORE,
        "display_score": display_score,
        "industry_preset": preset_key,
        "component_breakdown": components,
        "evidence_coverage": evidence_coverage,
        "confidence": confidence,
    }


def calculate_potential_score_if_verified(
    *,
    raw_score: float,
    component_breakdown: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """
    Informational estimate showing what the score could reach if restricted/unverified
    social accounts and ad libraries were connected and active.
    """
    unverified_gap = 0.0
    for comp in component_breakdown.values():
        if comp.get("status") == "unverified":
            unverified_gap += max(0.0, float(comp.get("max", 0)) - float(comp.get("score", 0)))
    potential_raw = round(min(float(MAX_DIGITAL_PRESENCE_SCORE), float(raw_score) + unverified_gap), 2)
    potential_display = min(MAX_DIGITAL_PRESENCE_SCORE, int(round(potential_raw)))
    return {
        "verified_raw_score": round(float(raw_score), 2),
        "unverified_potential_points": round(unverified_gap, 2),
        "potential_raw_score": potential_raw,
        "potential_display_score": potential_display,
    }


CORE_SOCIAL_PLATFORMS = (
    "instagram",
    "facebook",
    "linkedin",
    "youtube",
    "tiktok",
    "x",
    "pinterest",
)


def calculate_platform_distributed_scores(
    profile_audits: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Compute deterministic per-platform distributed score breakdown across every supported
    social platform (out of 65 backend points and <= 65% normalized /100 display).
    """
    by_platform: dict[str, list[dict[str, Any]]] = {p: [] for p in CORE_SOCIAL_PLATFORMS}
    for pa in profile_audits:
        plat = str(pa.get("platform") or "other").lower()
        by_platform.setdefault(plat, []).append(pa)

    rows: list[dict[str, Any]] = []
    for plat, items in by_platform.items():
        if not items:
            rows.append(
                {
                    "platform": plat,
                    "profile_url": None,
                    "status_label": "Not Provided",
                    "raw_score": 0.0,
                    "maximum_score": MAX_DIGITAL_PRESENCE_SCORE,
                    "display_score": 0,
                    "share_of_total_pct": 0.0,
                    "last_post_date": None,
                    "posts_30_days": None,
                    "components": {
                        "presence": {"score": 0.0, "max": 10},
                        "activity": {"score": 0.0, "max": 15},
                        "consistency": {"score": 0.0, "max": 10},
                        "engagement": {"score": 0.0, "max": 10},
                        "completeness": {"score": 0.0, "max": 12},
                        "identity_match": {"score": 0.0, "max": 8},
                    },
                    "note": "No profile link found or provided for this platform.",
                }
            )
            continue

        # Take the best/primary inspected profile for this platform
        best_row: dict[str, Any] | None = None
        for item in items:
            st = item.get("status_label") or "Not Verified"
            act_info = item.get("activity") or {}
            eng_info = item.get("engagement") or {}
            act_st = act_info.get("activity_status") or st
            freq = act_info.get("posting_frequency_per_week")
            followers = item.get("follower_count") if item.get("follower_count") is not None else eng_info.get("followers_count")
            views = eng_info.get("recent_views")
            likes = eng_info.get("recent_likes")
            comp_pct = item.get("profile_completeness_pct")
            id_match = item.get("identity_match") or item.get("is_verified_match")

            # 1. Presence & Accessibility (max 10)
            if st == "Unable to Access":
                p_pts = 3.0
            elif st == "Private":
                p_pts = 5.0
            else:
                p_pts = 10.0

            # 2. Recent Activity (max 15)
            if act_st == "Active":
                a_pts = 15.0
            elif act_st == "Irregular":
                a_pts = 8.0
            elif act_st == "Inactive":
                a_pts = 2.0
            else:
                a_pts = 0.0

            # 3. Posting Consistency (max 10)
            if freq is None:
                c_pts = 0.0
            elif freq >= 2.0:
                c_pts = 10.0
            elif freq >= 0.75:
                c_pts = 7.0
            elif freq > 0:
                c_pts = 4.0
            else:
                c_pts = 1.0

            # 4. Public Engagement (max 10)
            if followers is None and views is None and likes is None:
                e_pts = 0.0
            elif (followers or 0) >= 1000 or (views or 0) >= 5000:
                e_pts = 10.0
            elif (followers or 0) >= 100 or (views or 0) >= 500 or (likes or 0) >= 50:
                e_pts = 6.0
            else:
                e_pts = 3.0

            # 5. Profile Completeness (max 12)
            comp_pts = round((float(comp_pct) / 100.0) * 12.0, 2) if comp_pct is not None else 0.0

            # 6. Identity Match (max 8)
            id_pts = 8.0 if id_match is True else 0.0

            plat_raw = round(min(float(MAX_DIGITAL_PRESENCE_SCORE), p_pts + a_pts + c_pts + e_pts + comp_pts + id_pts), 2)
            plat_disp = min(MAX_DIGITAL_PRESENCE_SCORE, int(round(plat_raw)))

            note = item.get("error_detail")
            if not note:
                if act_st in ("Not Verified", "Unavailable"):
                    note = "Public post timestamps/frequency were not accessible without API auth."
                elif act_st == "Private":
                    note = "Profile exists but content is private or login-gated."
                elif act_st == "Inactive":
                    note = "No recent posts observed within the configured activity window."
                else:
                    note = "Public profile and recent activity verified."

            candidate = {
                "platform": plat,
                "profile_url": item.get("profile_url"),
                "status_label": act_st if act_st in ("Active", "Irregular", "Inactive") else st,
                "raw_score": plat_raw,
                "maximum_score": MAX_DIGITAL_PRESENCE_SCORE,
                "display_score": plat_disp,
                "share_of_total_pct": 0.0,
                "last_post_date": item.get("last_post_date") or act_info.get("latest_post_date"),
                "posts_30_days": item.get("posts_30_days") if item.get("posts_30_days") is not None else act_info.get("posts_30d"),
                "components": {
                    "presence": {"score": p_pts, "max": 10},
                    "activity": {"score": a_pts, "max": 15},
                    "consistency": {"score": c_pts, "max": 10},
                    "engagement": {"score": e_pts, "max": 10},
                    "completeness": {"score": comp_pts, "max": 12},
                    "identity_match": {"score": id_pts, "max": 8},
                },
                "note": note,
            }
            if best_row is None or candidate["raw_score"] > best_row["raw_score"]:
                best_row = candidate

        if best_row is not None:
            rows.append(best_row)

    total_plat_raw = sum(r["raw_score"] for r in rows)
    if total_plat_raw > 0:
        for r in rows:
            r["share_of_total_pct"] = round((r["raw_score"] / total_plat_raw) * 100.0, 1)

    return rows
