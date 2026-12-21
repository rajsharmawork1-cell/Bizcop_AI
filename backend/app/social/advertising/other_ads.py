from urllib.parse import quote_plus

from app.social.advertising.meta_ads import AdAuditResult


def inspect_planned_ad_platforms(*, business_name: str) -> list[AdAuditResult]:
    """
    Planned official advertising library adapters for LinkedIn Ads, TikTok Ads, and YouTube Ads.
    Returns honest 'Unable to verify' status with official transparency library URLs.
    """
    q = quote_plus(business_name)
    return [
        AdAuditResult(
            platform="linkedin_ads",
            source="LinkedIn Ad Library (Planned Adapter)",
            evidence_url=f"https://www.linkedin.com/ad-library/search?keyword={q}",
            verification_status="unverified",
            ad_status="Unable to verify",
            collected_metrics={"adapter_status": "planned_official_api"},
            confidence=0.0,
            coverage=0.0,
            error_detail="Official LinkedIn Ad Library API adapter planned; verify via evidence URL.",
        ),
        AdAuditResult(
            platform="tiktok_ads",
            source="TikTok Commercial Content Library (Planned Adapter)",
            evidence_url=f"https://library.tiktok.com/ads?adv_name={q}",
            verification_status="unverified",
            ad_status="Unable to verify",
            collected_metrics={"adapter_status": "planned_official_api"},
            confidence=0.0,
            coverage=0.0,
            error_detail="Official TikTok Ad Library API adapter planned; verify via evidence URL.",
        ),
        AdAuditResult(
            platform="youtube_ads",
            source="Google Ads Transparency Center — YouTube (Planned Adapter)",
            evidence_url=f"https://adstransparency.google.com/?text={q}&platform=YOUTUBE",
            verification_status="unverified",
            ad_status="Unable to verify",
            collected_metrics={"adapter_status": "planned_official_api"},
            confidence=0.0,
            coverage=0.0,
            error_detail="YouTube Ads check covered under Google Ads Transparency Center; verify via evidence URL.",
        ),
    ]
