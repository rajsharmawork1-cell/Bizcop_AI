import time
from datetime import datetime, timezone
from typing import Any

import httpx

from app.core.api_status import (
    API_STATUS_NO_RESULTS,
    API_STATUS_OK,
    API_STATUS_UNABLE_TO_VERIFY,
    classify_google_api_error,
    classify_meta_api_error,
)
from app.core.config import get_settings


def get_api_configuration_summary() -> list[dict[str, Any]]:
    """Return safe configuration metadata for all official API integrations without exposing keys."""
    settings = get_settings()
    now_iso = datetime.now(timezone.utc).isoformat()
    specs = [
        {
            "id": "google_places",
            "name": "Google Places API (New)",
            "env_vars": ["GOOGLE_PLACES_API_KEY"],
            "configured": bool(settings.GOOGLE_PLACES_API_KEY),
            "docs_url": "https://console.cloud.google.com/apis/library/places-backend.googleapis.com",
            "purpose": "Business discovery, place details, phone/website extraction & pagination",
        },
        {
            "id": "youtube_data",
            "name": "YouTube Data API v3",
            "env_vars": ["YOUTUBE_API_KEY"],
            "configured": bool(settings.YOUTUBE_API_KEY),
            "docs_url": "https://console.cloud.google.com/apis/library/youtube.googleapis.com",
            "purpose": "YouTube channel discovery, subscriber/video counts & upload activity",
        },
        {
            "id": "google_cse",
            "name": "Google Custom Search API",
            "env_vars": ["GOOGLE_CSE_API_KEY", "GOOGLE_CSE_CX"],
            "configured": bool(settings.GOOGLE_CSE_API_KEY and settings.GOOGLE_CSE_CX),
            "docs_url": "https://programmablesearchengine.google.com/",
            "purpose": "Official website & social media profile search with identity verification",
        },
        {
            "id": "meta_ad_library",
            "name": "Meta Ad Library API",
            "env_vars": ["META_AD_LIBRARY_ACCESS_TOKEN"],
            "configured": bool(settings.META_AD_LIBRARY_ACCESS_TOKEN),
            "docs_url": "https://www.facebook.com/ads/library/api/",
            "purpose": "Active & historical Facebook/Instagram advertiser transparency evidence",
        },
        {
            "id": "pagespeed_insights",
            "name": "Google PageSpeed Insights API v5",
            "env_vars": ["PAGESPEED_API_KEY"],
            "configured": bool(settings.PAGESPEED_API_KEY),
            "docs_url": "https://console.cloud.google.com/apis/library/pagespeedonline.googleapis.com",
            "purpose": "Mobile & desktop Performance, Accessibility, SEO, Best Practices & Core Web Vitals",
        },
    ]
    for item in specs:
        item["status"] = "Configured" if item["configured"] else API_STATUS_UNABLE_TO_VERIFY
        item["checked_at"] = now_iso
    return specs


async def test_single_api_connection(provider_id: str) -> dict[str, Any]:
    """Execute a live verification check for one configured external API provider."""
    settings = get_settings()
    started = time.monotonic()
    tested_at = datetime.now(timezone.utc).isoformat()

    async def _finish(
        *,
        name: str,
        env_vars: list[str],
        configured: bool,
        status: str,
        message: str,
        docs_url: str,
    ) -> dict[str, Any]:
        return {
            "id": provider_id,
            "name": name,
            "env_vars": env_vars,
            "configured": configured,
            "status": status,
            "latency_ms": round((time.monotonic() - started) * 1000.0, 1),
            "message": message,
            "docs_url": docs_url,
            "tested_at": tested_at,
        }

    if provider_id == "google_places":
        docs = "https://console.cloud.google.com/apis/library/places-backend.googleapis.com"
        if not settings.GOOGLE_PLACES_API_KEY:
            return await _finish(
                name="Google Places API (New)",
                env_vars=["GOOGLE_PLACES_API_KEY"],
                configured=False,
                status=API_STATUS_UNABLE_TO_VERIFY,
                message="GOOGLE_PLACES_API_KEY is not set in backend environment.",
                docs_url=docs,
            )
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                r = await client.post(
                    "https://places.googleapis.com/v1/places:searchText",
                    headers={
                        "Content-Type": "application/json",
                        "X-Goog-Api-Key": settings.GOOGLE_PLACES_API_KEY,
                        "X-Goog-FieldMask": "places.id,places.displayName",
                    },
                    json={"textQuery": "restaurant in Pune", "pageSize": 1},
                )
            if r.status_code == 200:
                cnt = len((r.json() or {}).get("places") or [])
                return await _finish(
                    name="Google Places API (New)",
                    env_vars=["GOOGLE_PLACES_API_KEY"],
                    configured=True,
                    status=API_STATUS_OK if cnt > 0 else API_STATUS_NO_RESULTS,
                    message=f"Connected successfully (returned {cnt} place result).",
                    docs_url=docs,
                )
            err_st, err_msg = classify_google_api_error(r.status_code, r.json() if r.content else {})
            return await _finish(
                name="Google Places API (New)",
                env_vars=["GOOGLE_PLACES_API_KEY"],
                configured=True,
                status=err_st,
                message=err_msg,
                docs_url=docs,
            )
        except Exception as exc:
            return await _finish(
                name="Google Places API (New)",
                env_vars=["GOOGLE_PLACES_API_KEY"],
                configured=True,
                status=API_STATUS_UNABLE_TO_VERIFY,
                message=f"Connection failed ({exc.__class__.__name__}).",
                docs_url=docs,
            )

    if provider_id == "youtube_data":
        docs = "https://console.cloud.google.com/apis/library/youtube.googleapis.com"
        if not settings.YOUTUBE_API_KEY:
            return await _finish(
                name="YouTube Data API v3",
                env_vars=["YOUTUBE_API_KEY"],
                configured=False,
                status=API_STATUS_UNABLE_TO_VERIFY,
                message="YOUTUBE_API_KEY is not set in backend environment.",
                docs_url=docs,
            )
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                r = await client.get(
                    "https://www.googleapis.com/youtube/v3/channels",
                    params={"part": "snippet", "forHandle": "@YouTube", "key": settings.YOUTUBE_API_KEY},
                )
            if r.status_code == 200:
                cnt = len((r.json() or {}).get("items") or [])
                return await _finish(
                    name="YouTube Data API v3",
                    env_vars=["YOUTUBE_API_KEY"],
                    configured=True,
                    status=API_STATUS_OK if cnt > 0 else API_STATUS_NO_RESULTS,
                    message="Connected successfully to YouTube Data API v3.",
                    docs_url=docs,
                )
            err_st, err_msg = classify_google_api_error(r.status_code, r.json() if r.content else {})
            return await _finish(
                name="YouTube Data API v3",
                env_vars=["YOUTUBE_API_KEY"],
                configured=True,
                status=err_st,
                message=err_msg,
                docs_url=docs,
            )
        except Exception as exc:
            return await _finish(
                name="YouTube Data API v3",
                env_vars=["YOUTUBE_API_KEY"],
                configured=True,
                status=API_STATUS_UNABLE_TO_VERIFY,
                message=f"Connection failed ({exc.__class__.__name__}).",
                docs_url=docs,
            )

    if provider_id == "google_cse":
        docs = "https://programmablesearchengine.google.com/"
        if not (settings.GOOGLE_CSE_API_KEY and settings.GOOGLE_CSE_CX):
            return await _finish(
                name="Google Custom Search API",
                env_vars=["GOOGLE_CSE_API_KEY", "GOOGLE_CSE_CX"],
                configured=False,
                status=API_STATUS_UNABLE_TO_VERIFY,
                message="GOOGLE_CSE_API_KEY or GOOGLE_CSE_CX is not set in backend environment.",
                docs_url=docs,
            )
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                r = await client.get(
                    "https://www.googleapis.com/customsearch/v1",
                    params={
                        "key": settings.GOOGLE_CSE_API_KEY,
                        "cx": settings.GOOGLE_CSE_CX,
                        "q": "example.com",
                        "num": 1,
                    },
                )
            if r.status_code == 200:
                cnt = len((r.json() or {}).get("items") or [])
                return await _finish(
                    name="Google Custom Search API",
                    env_vars=["GOOGLE_CSE_API_KEY", "GOOGLE_CSE_CX"],
                    configured=True,
                    status=API_STATUS_OK if cnt > 0 else API_STATUS_NO_RESULTS,
                    message=f"Connected successfully (returned {cnt} search result).",
                    docs_url=docs,
                )
            err_st, err_msg = classify_google_api_error(r.status_code, r.json() if r.content else {})
            return await _finish(
                name="Google Custom Search API",
                env_vars=["GOOGLE_CSE_API_KEY", "GOOGLE_CSE_CX"],
                configured=True,
                status=err_st,
                message=err_msg,
                docs_url=docs,
            )
        except Exception as exc:
            return await _finish(
                name="Google Custom Search API",
                env_vars=["GOOGLE_CSE_API_KEY", "GOOGLE_CSE_CX"],
                configured=True,
                status=API_STATUS_UNABLE_TO_VERIFY,
                message=f"Connection failed ({exc.__class__.__name__}).",
                docs_url=docs,
            )

    if provider_id == "meta_ad_library":
        docs = "https://www.facebook.com/ads/library/api/"
        if not settings.META_AD_LIBRARY_ACCESS_TOKEN:
            return await _finish(
                name="Meta Ad Library API",
                env_vars=["META_AD_LIBRARY_ACCESS_TOKEN"],
                configured=False,
                status=API_STATUS_UNABLE_TO_VERIFY,
                message="META_AD_LIBRARY_ACCESS_TOKEN is not set in backend environment.",
                docs_url=docs,
            )
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                r = await client.get(
                    "https://graph.facebook.com/v21.0/ads_archive",
                    params={
                        "access_token": settings.META_AD_LIBRARY_ACCESS_TOKEN,
                        "search_terms": "Meta",
                        "ad_type": "ALL",
                        "ad_reached_countries": '["US"]',
                        "fields": "id,page_name",
                        "limit": 1,
                    },
                )
            if r.status_code == 200:
                cnt = len((r.json() or {}).get("data") or [])
                return await _finish(
                    name="Meta Ad Library API",
                    env_vars=["META_AD_LIBRARY_ACCESS_TOKEN"],
                    configured=True,
                    status=API_STATUS_OK if cnt > 0 else API_STATUS_NO_RESULTS,
                    message="Connected successfully to Meta Ad Library Graph API.",
                    docs_url=docs,
                )
            err_st, err_msg = classify_meta_api_error(r.status_code, r.json() if r.content else {})
            return await _finish(
                name="Meta Ad Library API",
                env_vars=["META_AD_LIBRARY_ACCESS_TOKEN"],
                configured=True,
                status=err_st,
                message=err_msg,
                docs_url=docs,
            )
        except Exception as exc:
            return await _finish(
                name="Meta Ad Library API",
                env_vars=["META_AD_LIBRARY_ACCESS_TOKEN"],
                configured=True,
                status=API_STATUS_UNABLE_TO_VERIFY,
                message=f"Connection failed ({exc.__class__.__name__}).",
                docs_url=docs,
            )

    if provider_id == "pagespeed_insights":
        docs = "https://console.cloud.google.com/apis/library/pagespeedonline.googleapis.com"
        if not settings.PAGESPEED_API_KEY:
            return await _finish(
                name="Google PageSpeed Insights API v5",
                env_vars=["PAGESPEED_API_KEY"],
                configured=False,
                status=API_STATUS_UNABLE_TO_VERIFY,
                message="PAGESPEED_API_KEY is not set in backend environment.",
                docs_url=docs,
            )
        try:
            async with httpx.AsyncClient(timeout=25.0) as client:
                r = await client.get(
                    "https://www.googleapis.com/pagespeedonline/v5/runPagespeed",
                    params={
                        "url": "https://example.com",
                        "key": settings.PAGESPEED_API_KEY,
                        "strategy": "mobile",
                    },
                )
            if r.status_code == 200:
                return await _finish(
                    name="Google PageSpeed Insights API v5",
                    env_vars=["PAGESPEED_API_KEY"],
                    configured=True,
                    status=API_STATUS_OK,
                    message="Connected successfully to PageSpeed Insights API v5.",
                    docs_url=docs,
                )
            err_st, err_msg = classify_google_api_error(r.status_code, r.json() if r.content else {})
            return await _finish(
                name="Google PageSpeed Insights API v5",
                env_vars=["PAGESPEED_API_KEY"],
                configured=True,
                status=err_st,
                message=err_msg,
                docs_url=docs,
            )
        except Exception as exc:
            return await _finish(
                name="Google PageSpeed Insights API v5",
                env_vars=["PAGESPEED_API_KEY"],
                configured=True,
                status=API_STATUS_UNABLE_TO_VERIFY,
                message=f"Connection failed ({exc.__class__.__name__}).",
                docs_url=docs,
            )

    return await _finish(
        name=provider_id,
        env_vars=[],
        configured=False,
        status=API_STATUS_UNABLE_TO_VERIFY,
        message=f"Unknown provider '{provider_id}'.",
        docs_url="",
    )


async def test_all_api_connections() -> list[dict[str, Any]]:
    import asyncio

    ids = [
        "google_places",
        "youtube_data",
        "google_cse",
        "meta_ad_library",
        "pagespeed_insights",
    ]
    return list(await asyncio.gather(*(test_single_api_connection(pid) for pid in ids)))
