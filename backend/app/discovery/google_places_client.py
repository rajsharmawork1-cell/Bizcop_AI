import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from app.core.api_status import (
    API_STATUS_NO_RESULTS,
    API_STATUS_OK,
    API_STATUS_UNABLE_TO_VERIFY,
    classify_google_api_error,
)
from app.core.config import get_settings
from app.core.provider_cache import discovery_cache, fetch_with_retries, provider_rate_limiter

GOOGLE_PLACES_ATTRIBUTION = "Powered by Google Places API (subject to Google Maps Platform Terms)"

_CLOSED_STATUSES = {"CLOSED_TEMPORARILY", "CLOSED_PERMANENTLY"}

_SEARCH_FIELD_MASK = (
    "places.id,places.displayName,places.formattedAddress,"
    "places.nationalPhoneNumber,places.internationalPhoneNumber,"
    "places.websiteUri,places.googleMapsUri,places.primaryTypeDisplayName,"
    "places.editorialSummary,places.businessStatus,places.rating,places.userRatingCount,"
    "nextPageToken"
)

_DETAILS_FIELD_MASK = (
    "id,displayName,formattedAddress,nationalPhoneNumber,internationalPhoneNumber,"
    "websiteUri,googleMapsUri,primaryTypeDisplayName,editorialSummary,"
    "businessStatus,rating,userRatingCount"
)

_CATEGORY_QUERY_EXPANSIONS: dict[str, tuple[str, ...]] = {
    "dental": (
        "dental clinic",
        "dentist",
        "dental hospital",
        "dental services",
        "dental solutions",
    ),
    "dentist": ("dentist", "dental clinic", "dental practice"),
    "clinic": ("clinic", "medical clinic", "health clinic"),
}


def _category_queries(category: str, keyword: Optional[str]) -> list[str]:
    if keyword:
        return [keyword]

    normalized = (category or "").strip().lower()
    for key, variants in _CATEGORY_QUERY_EXPANSIONS.items():
        if key in normalized:
            return list(dict.fromkeys(variants))
    return [category]


class _TransientPlacesError(Exception):
    pass


def _cache_key(prefix: str, payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str)
    return f"{prefix}:{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:24]}"


async def get_google_place_details(place_id: str) -> dict[str, Any]:
    """Fetch enriched details for a specific Google Place ID via Places API (New)."""
    settings = get_settings()
    collected_at = datetime.now(timezone.utc).isoformat()
    if not settings.GOOGLE_PLACES_API_KEY:
        return {
            "place": None,
            "api_status": API_STATUS_UNABLE_TO_VERIFY,
            "source": "Google Places API",
            "collected_at": collected_at,
            "warning": "GOOGLE_PLACES_API_KEY is not configured.",
        }

    key = _cache_key("gplaces_detail", {"place_id": place_id})
    cached = discovery_cache.get(key)
    if cached is not None:
        return {**cached, "cached": True}

    await provider_rate_limiter.wait_if_needed("google_places", settings.DISCOVERY_RATE_LIMIT_SECONDS)
    url = f"https://places.googleapis.com/v1/places/{place_id}"
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": settings.GOOGLE_PLACES_API_KEY,
        "X-Goog-FieldMask": _DETAILS_FIELD_MASK,
    }

    async def _call() -> httpx.Response:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(url, headers=headers)
            if resp.status_code >= 500:
                raise _TransientPlacesError(f"HTTP {resp.status_code}")
            return resp

    try:
        resp = await fetch_with_retries(
            _call,
            retries=2,
            backoff_seconds=0.4,
            retry_exceptions=(_TransientPlacesError, httpx.TimeoutException, httpx.ConnectError),
        )
    except Exception as exc:
        return {
            "place": None,
            "api_status": API_STATUS_UNABLE_TO_VERIFY,
            "source": "Google Places API",
            "collected_at": collected_at,
            "warning": f"Google Places Details request failed ({exc.__class__.__name__}).",
        }

    if resp.status_code != 200:
        try:
            err_json = resp.json()
        except Exception:
            err_json = {}
        api_status, msg = classify_google_api_error(resp.status_code, err_json)
        return {
            "place": None,
            "api_status": api_status,
            "source": "Google Places API",
            "collected_at": collected_at,
            "warning": msg,
        }

    place = resp.json()
    out = {
        "place": place,
        "api_status": API_STATUS_OK,
        "source": "Google Places API",
        "collected_at": collected_at,
        "warning": None,
        "cached": False,
    }
    discovery_cache.set(key, out, float(settings.DISCOVERY_CACHE_TTL_SECONDS))
    return out


async def search_google_places_businesses(
    *,
    continent: Optional[str] = None,
    country: Optional[str] = None,
    state: Optional[str],
    city: Optional[str],
    locality: Optional[str],
    category: str,
    keyword: Optional[str],
    limit: int = 20,
    exclude_closed: bool = True,
) -> dict[str, Any]:
    """
    Authorized Google Places API (New) Text Search connector with pagination (pageToken),
    TTL caching, throttling, exponential-backoff retries, and explicit API status reporting.
    """
    settings = get_settings()
    collected_at = datetime.now(timezone.utc).isoformat()
    if not settings.GOOGLE_PLACES_API_KEY:
        return {
            "records": [],
            "filtered_closed_count": 0,
            "source": "Google Places API",
            "attribution": GOOGLE_PLACES_ATTRIBUTION,
            "configured": False,
            "api_status": API_STATUS_UNABLE_TO_VERIFY,
            "collected_at": collected_at,
            "warning": None,
            "cached": False,
        }

    loc_parts = [p for p in [locality, city, state, country] if p]
    location_text = ", ".join(loc_parts)
    query_variants = _category_queries(category, keyword)
    text_queries = [
        f"{variant} in {location_text}" if location_text else variant
        for variant in query_variants
    ]
    capped_limit = max(1, min(limit, 40))

    ckey = _cache_key(
        "gplaces_search",
        {"q": "|".join(text_queries).lower(), "limit": capped_limit, "exclude_closed": exclude_closed},
    )
    cached = discovery_cache.get(ckey)
    if cached is not None:
        return {**cached, "cached": True}

    url = "https://places.googleapis.com/v1/places:searchText"
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": settings.GOOGLE_PLACES_API_KEY,
        "X-Goog-FieldMask": _SEARCH_FIELD_MASK,
    }

    raw_places: list[dict[str, Any]] = []
    next_page_token: Optional[str] = None
    pages_fetched = 0

    try:
        for text_query in text_queries:
            if len(raw_places) >= capped_limit:
                break
            while len(raw_places) < capped_limit and pages_fetched < 2:
                await provider_rate_limiter.wait_if_needed("google_places", settings.DISCOVERY_RATE_LIMIT_SECONDS)
                body: dict[str, Any] = {
                    "textQuery": text_query,
                    "pageSize": min(20, capped_limit - len(raw_places)),
                }
                if next_page_token:
                    body["pageToken"] = next_page_token

                async def _post_page(req_body: dict[str, Any] = body) -> httpx.Response:
                    async with httpx.AsyncClient(timeout=20.0) as client:
                        r = await client.post(url, headers=headers, json=req_body)
                        if r.status_code >= 500:
                            raise _TransientPlacesError(f"HTTP {r.status_code}")
                        return r

                resp = await fetch_with_retries(
                    _post_page,
                    retries=2,
                    backoff_seconds=0.5,
                    retry_exceptions=(_TransientPlacesError, httpx.TimeoutException, httpx.ConnectError),
                )
                if resp.status_code != 200:
                    try:
                        err_json = resp.json()
                    except Exception:
                        err_json = {}
                    api_status, msg = classify_google_api_error(resp.status_code, err_json)
                    return {
                        "records": [],
                        "filtered_closed_count": 0,
                        "source": "Google Places API",
                        "attribution": GOOGLE_PLACES_ATTRIBUTION,
                        "configured": True,
                        "api_status": api_status,
                        "collected_at": collected_at,
                        "warning": f"Google Places API ({api_status}): {msg}",
                        "cached": False,
                    }

                data = resp.json()
                raw_places.extend(data.get("places") or [])
                next_page_token = data.get("nextPageToken")
                pages_fetched += 1
                if not next_page_token:
                    break
            next_page_token = None
            pages_fetched = 0
    except (httpx.HTTPError, _TransientPlacesError, ValueError) as exc:
        return {
            "records": [],
            "filtered_closed_count": 0,
            "source": "Google Places API",
            "attribution": GOOGLE_PLACES_ATTRIBUTION,
            "configured": True,
            "api_status": API_STATUS_UNABLE_TO_VERIFY,
            "collected_at": collected_at,
            "warning": f"Google Places API request error ({exc.__class__.__name__}).",
            "cached": False,
        }

    records: list[dict[str, Any]] = []
    filtered_closed_count = 0

    for place in raw_places[:capped_limit]:
        display_name = (place.get("displayName") or {}).get("text")
        if not display_name:
            continue

        b_status = place.get("businessStatus") or "OPERATIONAL"
        if exclude_closed and b_status in _CLOSED_STATUSES:
            filtered_closed_count += 1
            continue

        summary = (place.get("editorialSummary") or {}).get("text")
        ptype = (place.get("primaryTypeDisplayName") or {}).get("text") or category
        records.append(
            {
                "name": display_name,
                "category": ptype,
                "description": summary,
                "address": place.get("formattedAddress"),
                "locality": locality,
                "city": city,
                "state": state,
                "country": country,
                "continent": continent,
                "primary_phone": place.get("internationalPhoneNumber")
                or place.get("nationalPhoneNumber"),
                "primary_email": None,
                "website_url": place.get("websiteUri"),
                "business_status": b_status,
                "google_rating": place.get("rating"),
                "google_review_count": place.get("userRatingCount"),
                "source_name": "Google Places API",
                "source_record_url": place.get("googleMapsUri"),
                "external_id": place.get("id"),
                "collected_at": collected_at,
                "verification_status": "verified",
                "raw_payload": place,
            }
        )

    out = {
        "records": records,
        "filtered_closed_count": filtered_closed_count,
        "source": "Google Places API",
        "attribution": GOOGLE_PLACES_ATTRIBUTION,
        "configured": True,
        "api_status": API_STATUS_OK if records else API_STATUS_NO_RESULTS,
        "collected_at": collected_at,
        "next_page_token": next_page_token,
        "warning": None,
        "cached": False,
    }
    discovery_cache.set(ckey, out, float(settings.DISCOVERY_CACHE_TTL_SECONDS))
    return out
