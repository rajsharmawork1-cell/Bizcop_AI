from dataclasses import dataclass, field
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any, Optional
from urllib.parse import quote_plus

import httpx

from app.core.api_status import (
    API_STATUS_NO_RESULTS,
    API_STATUS_UNABLE_TO_VERIFY,
    classify_meta_api_error,
)
from app.core.config import get_settings
from app.core.provider_cache import fetch_with_retries, provider_rate_limiter, social_cache
from app.discovery.normalizer import normalize_business_name


@dataclass
class AdAuditResult:
    platform: str
    source: str
    evidence_url: str
    verification_status: str
    ad_status: str  # Active ads found | No ads found in checked sources | Historical ads found | Advertiser identity mismatch | Unable to verify | Source unavailable
    advertiser_name: Optional[str] = None
    identity_match: Optional[bool] = None
    ads_count: Optional[int] = None
    regions: list[str] = field(default_factory=list)
    latest_ad_date: Optional[datetime] = None
    evidence_items: list[dict[str, Any]] = field(default_factory=list)
    collected_metrics: dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.0
    coverage: float = 0.0
    error_detail: Optional[str] = None


def _names_match(business_name: str, advertiser_name: str) -> bool:
    nb = normalize_business_name(business_name)
    na = normalize_business_name(advertiser_name)
    if not nb or not na:
        return False
    if nb in na or na in nb:
        return True
    return SequenceMatcher(None, nb, na).ratio() >= 0.65


ALLOWED_MANUAL_AD_STATUSES: tuple[str, ...] = (
    "Active ads found",
    "No ads found in checked sources",
    "Historical ads found",
    "Advertiser identity mismatch",
    "Unable to verify",
)


def build_meta_ad_library_url(business_name: str, country: Optional[str] = None) -> tuple[str, str]:
    country_code = "IN" if (country or "").lower() in ("india", "in", "") else "US"
    library_url = (
        "https://www.facebook.com/ads/library/"
        f"?active_status=all&ad_type=all&country={country_code}&q={quote_plus(business_name)}"
    )
    return library_url, country_code


def build_manual_meta_ad_evidence(
    *,
    business_name: str,
    country: Optional[str] = None,
    ad_status: str,
    advertiser_name: Optional[str] = None,
    identity_match: Optional[bool] = None,
    ads_count: Optional[int] = None,
    evidence_url: Optional[str] = None,
    creative_summary: Optional[str] = None,
    region: Optional[str] = None,
    recorded_by: Optional[str] = None,
) -> AdAuditResult:
    """
    Construct an evidence-backed Meta Ad Library verification result from manual operator inspection.
    Never infers 'No ads found' unless the user explicitly records checking the public Meta Ad Library.
    """
    clean_status = ad_status.strip()
    if clean_status not in ALLOWED_MANUAL_AD_STATUSES:
        raise ValueError(f"Unsupported ad_status '{ad_status}'. Allowed: {', '.join(ALLOWED_MANUAL_AD_STATUSES)}")

    default_url, default_country = build_meta_ad_library_url(business_name, country)
    final_url = (evidence_url or "").strip() or default_url
    final_region = (region or "").strip() or default_country

    computed_match = identity_match
    if computed_match is None and advertiser_name:
        computed_match = _names_match(business_name, advertiser_name)

    verification_status = "unverified" if clean_status == "Unable to verify" else "verified"
    confidence = 0.25 if verification_status == "unverified" else 0.9
    coverage = 0.25 if verification_status == "unverified" else 1.0

    now = datetime.now(timezone.utc)
    evidence_items = [
        {
            "evidence_url": final_url,
            "creative_summary": (creative_summary or "").strip()
            or f"Manual Meta Ad Library inspection recorded ({clean_status}).",
            "region": final_region,
            "collected_metrics": {
                "manual_verification": True,
                "recorded_by": recorded_by,
                "advertiser_name": advertiser_name,
                "recorded_at": now.isoformat(),
            },
        }
    ]

    return AdAuditResult(
        platform="meta_ads",
        source="Manual Meta Ad Library Verification",
        evidence_url=final_url,
        verification_status=verification_status,
        ad_status=clean_status,
        advertiser_name=(advertiser_name or "").strip() or None,
        identity_match=computed_match,
        ads_count=ads_count,
        regions=[final_region],
        latest_ad_date=now if clean_status == "Active ads found" else None,
        evidence_items=evidence_items,
        collected_metrics={
            "manual_verification": True,
            "recorded_by": recorded_by,
            "observed_at": now.isoformat(),
        },
        confidence=confidence,
        coverage=coverage,
    )


async def inspect_meta_ads(
    *,
    business_name: str,
    country: Optional[str] = None,
) -> AdAuditResult:
    """
    Provide a public Meta Ad Library reference link for manual verification without
    requiring paid or restricted Meta API tokens. If META_AD_LIBRARY_ACCESS_TOKEN
    is optionally supplied, queries the official API transparently.
    Never claims zero ads exist merely because automated API access is unavailable.
    """
    settings = get_settings()
    library_url, country_code = build_meta_ad_library_url(business_name, country)

    collected_at = datetime.now(timezone.utc).isoformat()
    if not settings.META_AD_LIBRARY_ACCESS_TOKEN:
        return AdAuditResult(
            platform="meta_ads",
            source="Meta Ad Library Public Reference",
            evidence_url=library_url,
            verification_status="unverified",
            ad_status="Unable to verify",
            regions=[country_code],
            collected_metrics={
                "api_status": API_STATUS_UNABLE_TO_VERIFY,
                "collected_at": collected_at,
                "reason": "META_AD_LIBRARY_ACCESS_TOKEN not configured; manual verification available.",
                "requires_manual_evidence": True,
            },
            confidence=0.0,
            coverage=0.0,
            error_detail="META_AD_LIBRARY_ACCESS_TOKEN is not configured; inspect public Meta Ad Library or record manual evidence.",
        )

    cache_key = f"meta_ads:{country_code}:{business_name.strip().lower()}"
    cached = social_cache.get(cache_key)
    if cached is not None:
        return cached

    await provider_rate_limiter.wait_if_needed("meta_ads", 0.5)
    api_url = "https://graph.facebook.com/v21.0/ads_archive"
    params = {
        "access_token": settings.META_AD_LIBRARY_ACCESS_TOKEN,
        "search_terms": business_name,
        "ad_type": "ALL",
        "ad_active_status": "ALL",
        "ad_reached_countries": f'["{country_code}"]',
        "fields": "id,page_name,ad_creation_time,ad_delivery_start_time,ad_delivery_stop_time,publisher_platforms,ad_creative_bodies,ad_snapshot_url",
        "limit": 10,
    }

    class _TransientMetaError(Exception):
        pass

    async def _call_meta() -> httpx.Response:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(api_url, params=params)
            if resp.status_code >= 500:
                raise _TransientMetaError(f"HTTP {resp.status_code}")
            return resp

    try:
        resp = await fetch_with_retries(
            _call_meta,
            retries=2,
            backoff_seconds=0.5,
            retry_exceptions=(_TransientMetaError, httpx.TimeoutException, httpx.ConnectError),
        )
    except Exception as exc:
        return AdAuditResult(
            platform="meta_ads",
            source="Meta Ad Library API",
            evidence_url=library_url,
            verification_status="inaccessible",
            ad_status=API_STATUS_UNABLE_TO_VERIFY,
            collected_metrics={"api_status": API_STATUS_UNABLE_TO_VERIFY, "collected_at": collected_at},
            error_detail=f"Meta Ad Library request failed ({exc.__class__.__name__}).",
        )

    if resp.status_code != 200:
        try:
            err_json = resp.json()
        except Exception:
            err_json = {}
        api_status, msg = classify_meta_api_error(resp.status_code, err_json)
        return AdAuditResult(
            platform="meta_ads",
            source="Meta Ad Library API",
            evidence_url=library_url,
            verification_status="inaccessible",
            ad_status=api_status,
            collected_metrics={"api_status": api_status, "collected_at": collected_at},
            error_detail=msg,
        )

    data = resp.json()
    ads = data.get("data") or []
    if not ads:
        empty_res = AdAuditResult(
            platform="meta_ads",
            source="Meta Ad Library API",
            evidence_url=library_url,
            verification_status="verified",
            ad_status="No ads found in checked sources",
            ads_count=0,
            regions=[country_code],
            collected_metrics={
                "api_status": API_STATUS_NO_RESULTS,
                "checked_country": country_code,
                "collected_at": collected_at,
            },
            confidence=0.75,
            coverage=0.8,
        )
        social_cache.set(cache_key, empty_res, 600.0)
        return empty_res

    matched_ads = [a for a in ads if _names_match(business_name, a.get("page_name") or "")]
    if not matched_ads:
        first_page = ads[0].get("page_name")
        return AdAuditResult(
            platform="meta_ads",
            source="Meta Ad Library API",
            evidence_url=library_url,
            verification_status="verified",
            ad_status="Advertiser identity mismatch",
            advertiser_name=first_page,
            identity_match=False,
            ads_count=len(ads),
            regions=[country_code],
            confidence=0.6,
            coverage=0.7,
        )

    has_active = any(not a.get("ad_delivery_stop_time") for a in matched_ads)
    latest_dt: Optional[datetime] = None
    evidence_items: list[dict[str, Any]] = []
    for a in matched_ads[:5]:
        start_s = a.get("ad_delivery_start_time") or a.get("ad_creation_time")
        stop_s = a.get("ad_delivery_stop_time")
        if start_s:
            try:
                dt = datetime.fromisoformat(str(start_s).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if latest_dt is None or dt > latest_dt:
                    latest_dt = dt
            except ValueError:
                pass
        bodies = a.get("ad_creative_bodies") or []
        evidence_items.append(
            {
                "evidence_url": a.get("ad_snapshot_url") or library_url,
                "creative_summary": (bodies[0][:300] if bodies else f"Meta ad on {', '.join(a.get('publisher_platforms') or ['Meta'])}"),
                "ad_start_date": str(start_s) if start_s else None,
                "ad_end_date": str(stop_s) if stop_s else None,
                "region": country_code,
                "collected_metrics": {
                    "page_name": a.get("page_name"),
                    "publisher_platforms": a.get("publisher_platforms"),
                },
            }
        )

    return AdAuditResult(
        platform="meta_ads",
        source="Meta Ad Library API",
        evidence_url=library_url,
        verification_status="verified",
        ad_status="Active ads found" if has_active else "Historical ads found",
        advertiser_name=matched_ads[0].get("page_name"),
        identity_match=True,
        ads_count=len(matched_ads),
        regions=[country_code],
        latest_ad_date=latest_dt,
        evidence_items=evidence_items,
        collected_metrics={"matched_ads": len(matched_ads), "has_active": has_active},
        confidence=0.9,
        coverage=0.9,
    )
