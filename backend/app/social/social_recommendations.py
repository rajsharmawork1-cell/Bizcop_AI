from typing import Any

from app.social.advertising.meta_ads import AdAuditResult
from app.social.platforms.base import PlatformInspectionResult


def generate_social_recommendations(
    *,
    business_name: str,
    profile_results: list[PlatformInspectionResult],
    ad_results: list[AdAuditResult],
) -> list[dict[str, Any]]:
    """
    Generate evidence-grounded recommendations distinguishing verified observations from suggestions.
    """
    recs: list[dict[str, Any]] = []
    platforms_present = {p.platform for p in profile_results}

    if not profile_results:
        recs.append(
            {
                "platform": "general",
                "code": "NO_SOCIAL_PROFILES_PROVIDED",
                "title": "No social media profiles supplied for this business",
                "verified_observation": f"0 social media URLs are linked to {business_name} in BizScope AI.",
                "recommendation": "Supply official Instagram, Facebook, LinkedIn, or YouTube URLs to evaluate social presence.",
                "ai_explanation": "Verifiable social profiles help prospects evaluate brand activity and credibility.",
                "priority": "High",
            }
        )

    if "linkedin" not in platforms_present:
        recs.append(
            {
                "platform": "linkedin",
                "code": "NO_LINKEDIN_SUPPLIED",
                "title": "No public LinkedIn company profile supplied or verified",
                "verified_observation": "No LinkedIn company page URL was found or provided during the audit.",
                "recommendation": "Create or link a verified LinkedIn Company Page with services, address, and website URL.",
                "ai_explanation": "LinkedIn improves B2B credibility and enterprise search visibility.",
                "priority": "Medium",
            }
        )

    for p in profile_results:
        if p.activity_status == "Inactive":
            recs.append(
                {
                    "platform": p.platform,
                    "code": f"{p.platform.upper()}_INACTIVE",
                    "title": f"{p.platform.title()} account has no recent posts",
                    "verified_observation": f"Latest observed activity on {p.profile_url} falls outside the active window.",
                    "recommendation": f"Publish consistent updates on {p.platform.title()} at least 2–3 times per week.",
                    "ai_explanation": "Recent posts signal to customers that the business is active and responsive.",
                    "priority": "High",
                }
            )
        elif p.activity_status == "Irregular":
            recs.append(
                {
                    "platform": p.platform,
                    "code": f"{p.platform.upper()}_IRREGULAR",
                    "title": f"{p.platform.title()} posting activity is irregular",
                    "verified_observation": f"Observed {p.posts_30d or 0} posts in 30d and {p.posts_90d or 0} in 90d on {p.profile_url}.",
                    "recommendation": f"Establish a regular weekly publishing calendar on {p.platform.title()}.",
                    "ai_explanation": "Consistent cadence improves organic reach and audience retention.",
                    "priority": "Medium",
                }
            )

        if p.profile_completeness_pct is not None and p.profile_completeness_pct < 70:
            recs.append(
                {
                    "platform": p.platform,
                    "code": f"{p.platform.upper()}_INCOMPLETE_PROFILE",
                    "title": f"{p.platform.title()} profile has incomplete business information",
                    "verified_observation": f"Public metadata completeness measured at {p.profile_completeness_pct}% on {p.profile_url}.",
                    "recommendation": "Complete bio description, profile image, external website link, and public contact details.",
                    "ai_explanation": "Complete social profiles reduce friction for prospects trying to contact the business.",
                    "priority": "Medium",
                }
            )

        if p.status_label not in ("Private", "Unable to Access") and not p.website_link:
            recs.append(
                {
                    "platform": p.platform,
                    "code": f"{p.platform.upper()}_MISSING_WEBSITE",
                    "title": f"Website link missing from {p.platform.title()} bio metadata",
                    "verified_observation": f"No external website URL was observed in public metadata for {p.profile_url}.",
                    "recommendation": f"Add your official HTTPS website URL to the {p.platform.title()} bio/about section.",
                    "ai_explanation": "Linking the website captures referral traffic directly from social visitors.",
                    "priority": "Medium",
                }
            )
        elif p.website_link and p.website_link_works is False:
            recs.append(
                {
                    "platform": p.platform,
                    "code": f"{p.platform.upper()}_BROKEN_BIO_LINK",
                    "title": f"Website link in {p.platform.title()} bio failed reachability check",
                    "verified_observation": f"Bio URL {p.website_link} returned a non-2xx/3xx or unreachable status.",
                    "recommendation": "Update the bio link to a working HTTPS URL.",
                    "ai_explanation": "Broken bio links cause immediate drop-off for interested visitors.",
                    "priority": "High",
                }
            )

        if p.identity_match is False:
            recs.append(
                {
                    "platform": p.platform,
                    "code": f"{p.platform.upper()}_IDENTITY_MISMATCH",
                    "title": f"{p.platform.title()} profile details do not clearly match business identity",
                    "verified_observation": f"Profile name '{p.profile_name or p.username}' did not strongly match '{business_name}'.",
                    "recommendation": "Verify that this social profile belongs to the business and align branding/name/website.",
                    "ai_explanation": "Consistent business names across channels prevent customer confusion.",
                    "priority": "High",
                }
            )

        if p.status_label in ("Private", "Unable to Access"):
            recs.append(
                {
                    "platform": p.platform,
                    "code": f"{p.platform.upper()}_RESTRICTED",
                    "title": f"{p.platform.title()} profile is {p.status_label}",
                    "verified_observation": p.error_detail or f"Automated public check could not access {p.profile_url}.",
                    "recommendation": "Ensure the business profile is set to public/business mode or connect an official platform API.",
                    "ai_explanation": "Private or login-gated business profiles limit organic discovery by new customers.",
                    "priority": "Low",
                }
            )

    for ad in ad_results:
        if ad.ad_status == "No ads found in checked sources":
            recs.append(
                {
                    "platform": ad.platform,
                    "code": f"{ad.platform.upper()}_NO_ADS",
                    "title": f"No advertisements found in checked {ad.platform.replace('_', ' ').title()} sources",
                    "verified_observation": f"Official query to {ad.source} returned 0 matching advertisements for '{business_name}'.",
                    "recommendation": "Consider targeted local search or social lead campaigns if customer acquisition is a priority.",
                    "ai_explanation": "Paid local ads can complement organic SEO and social presence.",
                    "priority": "Low",
                }
            )
        elif ad.ad_status == "Advertiser identity mismatch":
            recs.append(
                {
                    "platform": ad.platform,
                    "code": f"{ad.platform.upper()}_MISMATCH",
                    "title": f"{ad.platform.replace('_', ' ').title()} advertiser identity mismatch",
                    "verified_observation": f"Ad library returned '{ad.advertiser_name}' which does not clearly match '{business_name}'.",
                    "recommendation": "Verify advertiser page ownership via the official Ad Library evidence link.",
                    "ai_explanation": "Confirmed identity ensures accurate competitive and agency reporting.",
                    "priority": "Medium",
                }
            )

    return recs
