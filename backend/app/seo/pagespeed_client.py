import asyncio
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
from app.core.provider_cache import fetch_with_retries, provider_rate_limiter, social_cache
from app.scanner.ssrf_guard import SSRFBlockedError, validate_url_for_scan


class _TransientPageSpeedError(Exception):
    pass


def parse_pagespeed_response(
    raw_json: dict[str, Any],
    *,
    target_url: str,
    strategy: str = "mobile",
) -> dict[str, Any]:
    """
    Parse official Google PageSpeed Insights v5 JSON into Performance, Accessibility,
    SEO, Best Practices scores (0-100) and Core Web Vitals.
    """
    lh = raw_json.get("lighthouseResult") or {}
    categories = lh.get("categories") or {}
    audits = lh.get("audits") or {}

    def _cat_score(cat_key: str) -> Optional[float]:
        raw = (categories.get(cat_key) or {}).get("score")
        return round(float(raw) * 100.0, 1) if raw is not None else None

    def _audit_num(audit_key: str, decimals: int = 1) -> Optional[float]:
        val = (audits.get(audit_key) or {}).get("numericValue")
        return round(float(val), decimals) if val is not None else None

    perf = _cat_score("performance")
    a11y = _cat_score("accessibility")
    seo = _cat_score("seo")
    bp = _cat_score("best-practices")
    has_any = any(s is not None for s in (perf, a11y, seo, bp))

    return {
        "target_url": raw_json.get("id") or lh.get("finalDisplayedUrl") or target_url,
        "strategy": strategy,
        "source": f"Google PageSpeed Insights API ({strategy})",
        "api_status": API_STATUS_OK if has_any else API_STATUS_NO_RESULTS,
        "verification_status": "verified" if has_any else "failed",
        "performance_score": perf,
        "accessibility_score": a11y,
        "seo_score": seo,
        "best_practices_score": bp,
        "first_contentful_paint_ms": _audit_num("first-contentful-paint", 1),
        "largest_contentful_paint_ms": _audit_num("largest-contentful-paint", 1),
        "cumulative_layout_shift": _audit_num("cumulative-layout-shift", 4),
        "total_blocking_time_ms": _audit_num("total-blocking-time", 1),
        "raw_metrics": {
            "strategy": strategy,
            "api_status": API_STATUS_OK if has_any else API_STATUS_NO_RESULTS,
            "lighthouse_version": lh.get("lighthouseVersion"),
            "fetch_time": lh.get("fetchTime"),
            "loading_experience_overall": (raw_json.get("loadingExperience") or {}).get("overall_category"),
        },
        "error_detail": None if has_any else "PageSpeed Insights returned no Lighthouse categories.",
        "collected_at": datetime.now(timezone.utc),
    }


async def run_pagespeed_insights_audit(
    target_url: str,
    *,
    strategy: str = "mobile",
) -> dict[str, Any]:
    """
    Execute Google PageSpeed Insights v5 API audit (mobile or desktop) with SSRF guard,
    TTL caching, throttling, exponential-backoff retries, and distinct error classification.
    """
    collected_at = datetime.now(timezone.utc)
    clean_strategy = "desktop" if str(strategy).lower() == "desktop" else "mobile"
    try:
        validate_url_for_scan(target_url)
    except SSRFBlockedError as exc:
        return {
            "target_url": target_url,
            "strategy": clean_strategy,
            "source": f"Google PageSpeed Insights API ({clean_strategy})",
            "api_status": API_STATUS_UNABLE_TO_VERIFY,
            "verification_status": "failed",
            "performance_score": None,
            "accessibility_score": None,
            "seo_score": None,
            "best_practices_score": None,
            "first_contentful_paint_ms": None,
            "largest_contentful_paint_ms": None,
            "cumulative_layout_shift": None,
            "total_blocking_time_ms": None,
            "raw_metrics": {"strategy": clean_strategy, "api_status": API_STATUS_UNABLE_TO_VERIFY},
            "error_detail": f"SSRF protection blocked URL: {exc}",
            "collected_at": collected_at,
        }

    settings = get_settings()
    if not settings.PAGESPEED_API_KEY:
        return {
            "target_url": target_url,
            "strategy": clean_strategy,
            "source": f"Google PageSpeed Insights API ({clean_strategy})",
            "api_status": API_STATUS_UNABLE_TO_VERIFY,
            "verification_status": "unavailable",
            "performance_score": None,
            "accessibility_score": None,
            "seo_score": None,
            "best_practices_score": None,
            "first_contentful_paint_ms": None,
            "largest_contentful_paint_ms": None,
            "cumulative_layout_shift": None,
            "total_blocking_time_ms": None,
            "raw_metrics": {"strategy": clean_strategy, "api_status": API_STATUS_UNABLE_TO_VERIFY},
            "error_detail": "PAGESPEED_API_KEY is not configured.",
            "collected_at": collected_at,
        }

    key_raw = json.dumps({"url": target_url, "strategy": clean_strategy}, sort_keys=True)
    cache_key = "psi:" + hashlib.sha256(key_raw.encode("utf-8")).hexdigest()[:24]
    cached = social_cache.get(cache_key)
    if cached is not None:
        return cached

    await provider_rate_limiter.wait_if_needed("pagespeed", 0.4)

    params: list[tuple[str, str]] = [
        ("url", target_url),
        ("key", settings.PAGESPEED_API_KEY),
        ("strategy", clean_strategy),
        ("category", "performance"),
        ("category", "accessibility"),
        ("category", "seo"),
        ("category", "best-practices"),
    ]

    async def _call_psi() -> httpx.Response:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(
                "https://www.googleapis.com/pagespeedonline/v5/runPagespeed",
                params=params,
            )
            if resp.status_code >= 500:
                raise _TransientPageSpeedError(f"HTTP {resp.status_code}")
            return resp

    try:
        resp = await fetch_with_retries(
            _call_psi,
            retries=2,
            backoff_seconds=0.6,
            retry_exceptions=(_TransientPageSpeedError, httpx.TimeoutException, httpx.ConnectError),
        )
    except Exception as exc:
        return {
            "target_url": target_url,
            "strategy": clean_strategy,
            "source": f"Google PageSpeed Insights API ({clean_strategy})",
            "api_status": API_STATUS_UNABLE_TO_VERIFY,
            "verification_status": "failed",
            "performance_score": None,
            "accessibility_score": None,
            "seo_score": None,
            "best_practices_score": None,
            "first_contentful_paint_ms": None,
            "largest_contentful_paint_ms": None,
            "cumulative_layout_shift": None,
            "total_blocking_time_ms": None,
            "raw_metrics": {"strategy": clean_strategy, "api_status": API_STATUS_UNABLE_TO_VERIFY},
            "error_detail": f"PageSpeed Insights request error ({exc.__class__.__name__}).",
            "collected_at": collected_at,
        }

    if resp.status_code != 200:
        try:
            err_json = resp.json()
        except Exception:
            err_json = {}
        api_status, msg = classify_google_api_error(resp.status_code, err_json)
        return {
            "target_url": target_url,
            "strategy": clean_strategy,
            "source": f"Google PageSpeed Insights API ({clean_strategy})",
            "api_status": api_status,
            "verification_status": "failed",
            "performance_score": None,
            "accessibility_score": None,
            "seo_score": None,
            "best_practices_score": None,
            "first_contentful_paint_ms": None,
            "largest_contentful_paint_ms": None,
            "cumulative_layout_shift": None,
            "total_blocking_time_ms": None,
            "raw_metrics": {"strategy": clean_strategy, "api_status": api_status},
            "error_detail": msg,
            "collected_at": collected_at,
        }

    parsed = parse_pagespeed_response(resp.json(), target_url=target_url, strategy=clean_strategy)
    social_cache.set(cache_key, parsed, float(settings.PAGESPEED_CACHE_TTL_SECONDS))
    return parsed


async def run_pagespeed_mobile_and_desktop(target_url: str) -> dict[str, dict[str, Any]]:
    mobile, desktop = await asyncio.gather(
        run_pagespeed_insights_audit(target_url, strategy="mobile"),
        run_pagespeed_insights_audit(target_url, strategy="desktop"),
    )
    return {"mobile": mobile, "desktop": desktop}
