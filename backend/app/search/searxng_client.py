import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import quote_plus, urlparse

import httpx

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


class SearXNGClient:
    """
    Adapter for a configurable self-hosted SearXNG instance (/search?format=json).
    Eliminates dependency on paid Google Custom Search & YouTube Search APIs.
    """

    source_name = "SearXNG Self-Hosted Search"

    def __init__(self, base_url: Optional[str] = None) -> None:
        settings = get_settings()
        raw = base_url if base_url is not None else settings.SEARXNG_BASE_URL
        self.base_url = (raw or "").strip().rstrip("/")
        self.timeout_seconds = float(settings.SEARXNG_TIMEOUT_SECONDS)
        self.cache_ttl_seconds = float(settings.SEARXNG_CACHE_TTL_SECONDS)
        self.rate_limit_seconds = float(settings.SEARXNG_RATE_LIMIT_SECONDS)
        self.enabled = (
            (settings.WEB_SEARCH_PROVIDER or "").strip().lower() != "disabled"
            and bool(self.base_url)
        )

    def build_browser_search_url(self, query: str) -> Optional[str]:
        if not self.base_url:
            return None
        return f"{self.base_url}/search?q={quote_plus(query)}"

    async def search(
        self,
        query: str,
        *,
        categories: str = "general",
        limit: int = 10,
    ) -> dict[str, Any]:
        collected_at = datetime.now(timezone.utc).isoformat()
        clean_q = (query or "").strip()
        if not clean_q:
            return {
                "configured": self.enabled,
                "status": "invalid_query",
                "source": self.source_name,
                "collected_at": collected_at,
                "verification_status": "unverified",
                "results": [],
                "error": "Empty query",
            }

        if not self.enabled:
            return {
                "configured": False,
                "status": "unconfigured",
                "source": self.source_name,
                "collected_at": collected_at,
                "verification_status": "unavailable",
                "results": [],
                "error": "SEARXNG_BASE_URL is not configured.",
            }

        key_raw = json.dumps(
            {"url": self.base_url, "q": clean_q, "categories": categories, "limit": limit},
            sort_keys=True,
        )
        cache_key = "searxng:" + hashlib.sha256(key_raw.encode("utf-8")).hexdigest()[:24]
        cached = search_cache.get(cache_key)
        if cached is not None:
            return {**cached, "cached": True}

        await provider_rate_limiter.wait_if_needed("searxng", self.rate_limit_seconds)
        settings = get_settings()

        async def _call_searxng() -> dict[str, Any]:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                headers={"User-Agent": settings.SCANNER_USER_AGENT, "Accept": "application/json"},
            ) as client:
                resp = await client.get(
                    f"{self.base_url}/search",
                    params={
                        "q": clean_q,
                        "format": "json",
                        "categories": categories,
                        "language": "en",
                    },
                )
                resp.raise_for_status()
                return resp.json()

        try:
            payload = await fetch_with_retries(
                _call_searxng,
                retries=1,
                backoff_seconds=0.35,
                retry_exceptions=(httpx.HTTPError, ValueError),
            )
            raw_results = payload.get("results") or []
            trimmed: list[dict[str, Any]] = []
            for item in raw_results[: max(1, min(limit, 25))]:
                url = (item.get("url") or "").strip()
                if not url.startswith(("http://", "https://")):
                    continue
                trimmed.append(
                    {
                        "title": (item.get("title") or "").strip() or None,
                        "url": url,
                        "content": (item.get("content") or "").strip() or None,
                        "engine": item.get("engine") or "searxng",
                    }
                )
            out = {
                "configured": True,
                "status": "ok",
                "source": self.source_name,
                "collected_at": collected_at,
                "verification_status": "unverified",
                "results": trimmed,
                "error": None,
                "cached": False,
            }
            search_cache.set(cache_key, out, self.cache_ttl_seconds)
            return out
        except Exception as exc:
            return {
                "configured": True,
                "status": "unavailable",
                "source": self.source_name,
                "collected_at": collected_at,
                "verification_status": "unavailable",
                "results": [],
                "error": f"SearXNG instance unreachable ({exc.__class__.__name__}).",
                "cached": False,
            }

    async def search_business_website(
        self,
        *,
        business_name: str,
        city: Optional[str] = None,
        country: Optional[str] = None,
    ) -> dict[str, Any]:
        parts = [business_name.strip()]
        if city:
            parts.append(city.strip())
        elif country:
            parts.append(country.strip())
        parts.append("official website")
        res = await self.search(" ".join(p for p in parts if p), limit=10)
        website_candidates: list[dict[str, Any]] = []
        for row in res.get("results") or []:
            host = (urlparse(row["url"]).hostname or "").lower().removeprefix("www.")
            if not host or any(host == agg or host.endswith("." + agg) for agg in _AGGREGATOR_HOSTS):
                continue
            website_candidates.append(row)
        return {**res, "website_candidates": website_candidates[:5]}
