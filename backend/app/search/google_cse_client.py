import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urlparse

import httpx

from app.core.api_status import (
    API_STATUS_NO_RESULTS,
    API_STATUS_OK,
    API_STATUS_UNABLE_TO_VERIFY,
    classify_google_api_error,
)
from app.core.config import get_settings
from app.core.provider_cache import fetch_with_retries, provider_rate_limiter, search_cache

_AGGREGATOR_HOSTS = {
    "facebook.com",
    "instagram.com",
    "linkedin.com",
    "youtube.com",
    "tiktok.com",
    "x.com",
    "twitter.com",
    "pinterest.com",
    "justdial.com",
    "indiamart.com",
    "yelp.com",
    "yellowpages.com",
    "wikipedia.org",
}


class _TransientCSEError(Exception):
    pass


class GoogleCustomSearchClient:
    """
    Official Google Custom Search JSON API client (GOOGLE_CSE_API_KEY + GOOGLE_CSE_CX)
    for discovering official business websites and social media profiles.
    """

    source_name = "Google Custom Search API"

    def __init__(
        self,
        api_key: Optional[str] = None,
        cx: Optional[str] = None,
    ) -> None:
        settings = get_settings()
        self.api_key = (api_key if api_key is not None else settings.GOOGLE_CSE_API_KEY).strip()
        self.cx = (cx if cx is not None else settings.GOOGLE_CSE_CX).strip()
        self.configured = bool(self.api_key and self.cx)

    async def search(self, query: str, *, num: int = 10) -> dict[str, Any]:
        collected_at = datetime.now(timezone.utc).isoformat()
        clean_q = (query or "").strip()
        if not clean_q:
            return {
                "configured": self.configured,
                "api_status": API_STATUS_NO_RESULTS,
                "source": self.source_name,
                "collected_at": collected_at,
                "results": [],
                "error": "Empty query.",
                "cached": False,
            }
        if not self.configured:
            return {
                "configured": False,
                "api_status": API_STATUS_UNABLE_TO_VERIFY,
                "source": self.source_name,
                "collected_at": collected_at,
                "results": [],
                "error": "GOOGLE_CSE_API_KEY and GOOGLE_CSE_CX are not configured.",
                "cached": False,
            }

        capped_num = max(1, min(num, 10))
        key_raw = json.dumps({"cx": self.cx, "q": clean_q, "num": capped_num}, sort_keys=True)
        cache_key = "gcse:" + hashlib.sha256(key_raw.encode("utf-8")).hexdigest()[:24]
        cached = search_cache.get(cache_key)
        if cached is not None:
            return {**cached, "cached": True}

        await provider_rate_limiter.wait_if_needed("google_cse", 0.4)

        async def _call_cse() -> httpx.Response:
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.get(
                    "https://www.googleapis.com/customsearch/v1",
                    params={
                        "key": self.api_key,
                        "cx": self.cx,
                        "q": clean_q,
                        "num": capped_num,
                    },
                )
                if resp.status_code >= 500:
                    raise _TransientCSEError(f"HTTP {resp.status_code}")
                return resp

        try:
            resp = await fetch_with_retries(
                _call_cse,
                retries=2,
                backoff_seconds=0.4,
                retry_exceptions=(_TransientCSEError, httpx.TimeoutException, httpx.ConnectError),
            )
        except Exception as exc:
            return {
                "configured": True,
                "api_status": API_STATUS_UNABLE_TO_VERIFY,
                "source": self.source_name,
                "collected_at": collected_at,
                "results": [],
                "error": f"Google Custom Search request error ({exc.__class__.__name__}).",
                "cached": False,
            }

        if resp.status_code != 200:
            try:
                err_json = resp.json()
            except Exception:
                err_json = {}
            api_status, msg = classify_google_api_error(resp.status_code, err_json)
            return {
                "configured": True,
                "api_status": api_status,
                "source": self.source_name,
                "collected_at": collected_at,
                "results": [],
                "error": msg,
                "cached": False,
            }

        items = (resp.json() or {}).get("items") or []
        results: list[dict[str, Any]] = []
        for item in items:
            link = (item.get("link") or "").strip()
            if not link.startswith(("http://", "https://")):
                continue
            results.append(
                {
                    "title": (item.get("title") or "").strip() or None,
                    "url": link,
                    "snippet": (item.get("snippet") or "").strip() or None,
                    "display_link": item.get("displayLink"),
                }
            )

        out = {
            "configured": True,
            "api_status": API_STATUS_OK if results else API_STATUS_NO_RESULTS,
            "source": self.source_name,
            "collected_at": collected_at,
            "results": results,
            "error": None,
            "cached": False,
        }
        search_cache.set(cache_key, out, 600.0)
        return out

    async def search_official_website(
        self,
        *,
        business_name: str,
        city: Optional[str] = None,
        country: Optional[str] = None,
    ) -> dict[str, Any]:
        terms = [business_name.strip()]
        if city and city.strip():
            terms.append(city.strip())
        elif country and country.strip():
            terms.append(country.strip())
        terms.append("official website")
        res = await self.search(" ".join(t for t in terms if t), num=10)
        website_candidates: list[dict[str, Any]] = []
        for row in res.get("results") or []:
            host = (urlparse(row["url"]).hostname or "").lower().removeprefix("www.")
            if not host or any(host == agg or host.endswith("." + agg) for agg in _AGGREGATOR_HOSTS):
                continue
            website_candidates.append(row)
        return {**res, "website_candidates": website_candidates[:5]}
