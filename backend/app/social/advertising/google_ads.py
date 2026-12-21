from urllib.parse import quote_plus

import httpx

from app.core.config import get_settings
from app.social.advertising.meta_ads import AdAuditResult


async def inspect_google_ads(
    *,
    business_name: str,
    website_domain: str | None = None,
) -> AdAuditResult:
    """
    Check Google Ads Transparency Center link & reachability.
    Because Google Ads Transparency Center is a client-rendered portal without an open
    unauthenticated JSON search API, unreachable/dynamic responses are honestly marked
    'Unable to verify' (never assumed to mean 'no ads' and never fabricated).
    """
    settings = get_settings()
    query_term = website_domain or business_name
    transparency_url = f"https://adstransparency.google.com/?text={quote_plus(query_term)}"

    try:
        async with httpx.AsyncClient(
            timeout=8.0,
            headers={"User-Agent": settings.SCANNER_USER_AGENT},
            follow_redirects=False,
        ) as client:
            resp = await client.get(transparency_url)
            status_code = resp.status_code
    except httpx.HTTPError as exc:
        return AdAuditResult(
            platform="google_ads",
            source="Google Ads Transparency Center",
            evidence_url=transparency_url,
            verification_status="inaccessible",
            ad_status="Source unavailable",
            collected_metrics={"query": query_term},
            confidence=0.0,
            coverage=0.0,
            error_detail=f"Could not reach Google Ads Transparency Center ({exc.__class__.__name__}).",
        )

    return AdAuditResult(
        platform="google_ads",
        source="Google Ads Transparency Center",
        evidence_url=transparency_url,
        verification_status="unverified",
        ad_status="Unable to verify",
        collected_metrics={
            "query": query_term,
            "http_status": status_code,
            "note": "Google Ads Transparency Center requires interactive JS portal inspection.",
        },
        confidence=0.0,
        coverage=0.2,
        error_detail="Automated HTTP check cannot verify JS-rendered Google Ads Transparency results; open evidence URL for manual verification.",
    )
