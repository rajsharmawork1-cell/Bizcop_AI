import asyncio
import re
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import quote_plus

import httpx

from app.core.api_status import (
    API_STATUS_NO_RESULTS,
    API_STATUS_OK,
    API_STATUS_UNABLE_TO_VERIFY,
    classify_google_api_error,
)
from app.core.config import get_settings
from app.core.provider_cache import fetch_with_retries, provider_rate_limiter, search_cache
from app.discovery.normalizer import normalize_business_name
from app.search.google_cse_client import GoogleCustomSearchClient
from app.search.searxng_client import SearXNGClient
from app.social.platform_detector import (
    detect_social_platform,
    extract_username_from_url,
    is_valid_social_profile_url,
    normalize_social_url,
)
from app.social.platforms import get_platform_inspector
from app.social.platforms.base import check_identity_match

SEARCHABLE_PLATFORMS: tuple[str, ...] = (
    "instagram",
    "facebook",
    "linkedin",
    "youtube",
    "tiktok",
    "x",
    "pinterest",
)

_HANDLE_URL_TEMPLATES: dict[str, list[str]] = {
    "instagram": ["https://www.instagram.com/{slug}/"],
    "facebook": ["https://www.facebook.com/{slug}"],
    "linkedin": ["https://www.linkedin.com/company/{slug}"],
    "youtube": ["https://www.youtube.com/@{slug}"],
    "tiktok": ["https://www.tiktok.com/@{slug}"],
    "x": ["https://x.com/{slug}"],
    "pinterest": ["https://www.pinterest.com/{slug}/"],
}

_SITE_PREFIX_MAP: dict[str, str] = {
    "instagram": "site:instagram.com",
    "facebook": "site:facebook.com",
    "linkedin": "site:linkedin.com/company",
    "youtube": "site:youtube.com",
    "tiktok": "site:tiktok.com",
    "x": "site:x.com",
    "pinterest": "site:pinterest.com",
}


class _TransientYouTubeSearchError(Exception):
    pass


def build_platform_search_links(
    *,
    business_name: str,
    city: Optional[str] = None,
    country: Optional[str] = None,
) -> list[dict[str, str]]:
    """
    Build direct search links across all 7 major social media platforms/apps
    so operators can inspect results immediately when automated APIs lack credentials.
    """
    terms = [business_name.strip()]
    if city and city.strip():
        terms.append(city.strip())
    elif country and country.strip():
        terms.append(country.strip())
    query = " ".join(t for t in terms if t)
    q_enc = quote_plus(query)

    return [
        {
            "platform": "instagram",
            "label": "Instagram",
            "search_query": query,
            "app_search_url": f"https://www.instagram.com/explore/search/keyword/?q={q_enc}",
            "web_search_url": f"https://www.google.com/search?q={quote_plus(f'site:instagram.com {query}')}",
        },
        {
            "platform": "facebook",
            "label": "Facebook",
            "search_query": query,
            "app_search_url": f"https://www.facebook.com/search/top?q={q_enc}",
            "web_search_url": f"https://www.google.com/search?q={quote_plus(f'site:facebook.com {query}')}",
        },
        {
            "platform": "linkedin",
            "label": "LinkedIn",
            "search_query": query,
            "app_search_url": f"https://www.linkedin.com/search/results/companies/?keywords={q_enc}",
            "web_search_url": f"https://www.google.com/search?q={quote_plus(f'site:linkedin.com/company {query}')}",
        },
        {
            "platform": "youtube",
            "label": "YouTube",
            "search_query": query,
            "app_search_url": f"https://www.youtube.com/results?search_query={q_enc}",
            "web_search_url": f"https://www.google.com/search?q={quote_plus(f'site:youtube.com {query}')}",
        },
        {
            "platform": "tiktok",
            "label": "TikTok",
            "search_query": query,
            "app_search_url": f"https://www.tiktok.com/search?q={q_enc}",
            "web_search_url": f"https://www.google.com/search?q={quote_plus(f'site:tiktok.com {query}')}",
        },
        {
            "platform": "x",
            "label": "X (Twitter)",
            "search_query": query,
            "app_search_url": f"https://x.com/search?q={q_enc}&f=user",
            "web_search_url": f"https://www.google.com/search?q={quote_plus(f'site:x.com {query}')}",
        },
        {
            "platform": "pinterest",
            "label": "Pinterest",
            "search_query": query,
            "app_search_url": f"https://www.pinterest.com/search/pins/?q={q_enc}",
            "web_search_url": f"https://www.google.com/search?q={quote_plus(f'site:pinterest.com {query}')}",
        },
    ]


def generate_handle_slugs(business_name: str, city: Optional[str] = None) -> list[str]:
    norm = normalize_business_name(business_name)
    tokens = [t for t in re.split(r"\s+", norm) if len(t) >= 2]
    if not tokens:
        return []

    slugs: list[str] = []
    compact = "".join(tokens)
    underscored = "_".join(tokens)
    dashed = "-".join(tokens)

    for s in (compact, underscored, dashed):
        if len(s) >= 3 and s not in slugs:
            slugs.append(s)

    if city and city.strip():
        city_tok = re.sub(r"[^a-z0-9]", "", city.strip().lower())
        if city_tok:
            with_city = f"{compact}{city_tok}"
            if with_city not in slugs:
                slugs.append(with_city)

    return slugs[:3]


async def _search_youtube_api(
    *,
    query: str,
    business_name: str,
    business_website: Optional[str],
    api_key: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    collected_at = datetime.now(timezone.utc).isoformat()
    cache_key = f"yt_search:{query.lower().strip()}"
    cached = search_cache.get(cache_key)
    if cached is not None:
        return cached

    await provider_rate_limiter.wait_if_needed("youtube_api", 0.3)

    async def _call_yt() -> httpx.Response:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                "https://www.googleapis.com/youtube/v3/search",
                params={
                    "part": "snippet",
                    "type": "channel",
                    "maxResults": 3,
                    "q": query,
                    "key": api_key,
                },
            )
            if resp.status_code >= 500:
                raise _TransientYouTubeSearchError(f"HTTP {resp.status_code}")
            return resp

    try:
        resp = await fetch_with_retries(
            _call_yt,
            retries=2,
            backoff_seconds=0.4,
            retry_exceptions=(_TransientYouTubeSearchError, httpx.TimeoutException, httpx.ConnectError),
        )
    except Exception as exc:
        return [], {
            "provider": "youtube_api",
            "status": API_STATUS_UNABLE_TO_VERIFY,
            "error": f"YouTube Data API search failed ({exc.__class__.__name__}).",
        }

    if resp.status_code != 200:
        try:
            err_json = resp.json()
        except Exception:
            err_json = {}
        api_status, msg = classify_google_api_error(resp.status_code, err_json)
        return [], {"provider": "youtube_api", "status": api_status, "error": msg}

    items = (resp.json() or {}).get("items") or []
    results: list[dict[str, Any]] = []
    for item in items:
        cid = (item.get("id") or {}).get("channelId")
        snip = item.get("snippet") or {}
        if not cid:
            continue
        url = f"https://www.youtube.com/channel/{cid}"
        title = snip.get("channelTitle") or snip.get("title")
        desc = snip.get("description")
        matched = check_identity_match(
            business_name=business_name,
            business_website=business_website,
            profile_name=title,
            username=cid,
            bio_description=desc,
            profile_website=None,
        )
        results.append(
            {
                "platform": "youtube",
                "profile_url": url,
                "display_name": title,
                "bio_snippet": desc[:220] if desc else None,
                "identity_match": bool(matched),
                "source": "YouTube Data API v3",
                "verification_status": "verified" if matched else "unverified",
                "collected_at": collected_at,
                "status": "Matched" if matched else "Candidate",
            }
        )

    out = (
        results,
        {
            "provider": "youtube_api",
            "status": API_STATUS_OK if results else API_STATUS_NO_RESULTS,
            "error": None,
        },
    )
    search_cache.set(cache_key, out, 600.0)
    return out


async def _search_google_cse(
    *,
    query: str,
    missing_platforms: list[str],
    business_name: str,
    business_website: Optional[str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    cse = GoogleCustomSearchClient()
    if not cse.configured:
        return [], {
            "provider": "google_cse",
            "status": API_STATUS_UNABLE_TO_VERIFY,
            "warning": "GOOGLE_CSE_API_KEY and GOOGLE_CSE_CX are not configured.",
        }

    site_terms = [_SITE_PREFIX_MAP[p] for p in missing_platforms if p in _SITE_PREFIX_MAP]
    if not site_terms:
        return [], {"provider": "google_cse", "status": API_STATUS_NO_RESULTS, "warning": None}

    cse_res = await cse.search(f"{query} ({' OR '.join(site_terms)})", num=10)
    collected_at = cse_res.get("collected_at") or datetime.now(timezone.utc).isoformat()
    candidates: list[dict[str, Any]] = []

    for item in cse_res.get("results") or []:
        raw_link = item.get("url") or ""
        if not is_valid_social_profile_url(raw_link):
            continue
        norm = normalize_social_url(raw_link)
        if not norm:
            continue
        plat = detect_social_platform(norm)
        title = item.get("title")
        snippet = item.get("snippet")
        matched = check_identity_match(
            business_name=business_name,
            business_website=business_website,
            profile_name=title,
            username=extract_username_from_url(norm, plat),
            bio_description=snippet,
            profile_website=None,
        )
        candidates.append(
            {
                "platform": plat,
                "profile_url": norm,
                "display_name": title,
                "bio_snippet": snippet[:220] if snippet else None,
                "identity_match": bool(matched),
                "source": "Google Custom Search API",
                "verification_status": "verified" if matched else "unverified",
                "collected_at": collected_at,
                "status": "Matched" if matched else "Candidate",
            }
        )

    return candidates, {
        "provider": "google_cse",
        "status": cse_res.get("api_status"),
        "warning": cse_res.get("error"),
    }


async def _search_via_searxng(
    *,
    query: str,
    missing_platforms: list[str],
    business_name: str,
    business_website: Optional[str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    searx = SearXNGClient()
    if not searx.enabled:
        return [], {"provider": "searxng", "status": "unconfigured", "warning": None}

    site_terms = [_SITE_PREFIX_MAP[p] for p in missing_platforms if p in _SITE_PREFIX_MAP]
    if not site_terms:
        return [], {"provider": "searxng", "status": "skipped", "warning": None}

    search_res = await searx.search(f"{query} ({' OR '.join(site_terms)})", limit=15)
    candidates: list[dict[str, Any]] = []
    collected_at = search_res.get("collected_at") or datetime.now(timezone.utc).isoformat()

    for item in search_res.get("results") or []:
        raw_link = item.get("url") or ""
        if not is_valid_social_profile_url(raw_link):
            continue
        norm = normalize_social_url(raw_link)
        if not norm:
            continue
        plat = detect_social_platform(norm)
        if plat not in missing_platforms:
            continue
        title = item.get("title")
        snippet = item.get("content")
        matched = check_identity_match(
            business_name=business_name,
            business_website=business_website,
            profile_name=title,
            username=extract_username_from_url(norm, plat),
            bio_description=snippet,
            profile_website=None,
        )
        candidates.append(
            {
                "platform": plat,
                "profile_url": norm,
                "display_name": title,
                "bio_snippet": snippet[:220] if snippet else None,
                "identity_match": bool(matched),
                "source": f"SearXNG ({item.get('engine') or 'web'})",
                "verification_status": "verified" if matched else "unverified",
                "collected_at": collected_at,
                "status": "Matched" if matched else "Candidate",
            }
        )

    return candidates, {
        "provider": "searxng",
        "status": search_res.get("status"),
        "warning": search_res.get("error"),
    }


async def _probe_public_handle_candidates(
    *,
    missing_platforms: list[str],
    business_name: str,
    city: Optional[str],
    business_website: Optional[str],
) -> list[dict[str, Any]]:
    slugs = generate_handle_slugs(business_name, city)
    if not slugs or not missing_platforms:
        return []

    primary_slug = slugs[0]
    tasks = []
    targets: list[tuple[str, str]] = []
    for plat in missing_platforms:
        templates = _HANDLE_URL_TEMPLATES.get(plat, [])
        if not templates:
            continue
        slug_to_try = slugs[2] if (plat == "linkedin" and len(slugs) >= 3) else primary_slug
        cand_url = templates[0].format(slug=slug_to_try)
        inspector = get_platform_inspector(plat)
        targets.append((plat, cand_url))
        tasks.append(
            inspector.inspect(
                profile_url=cand_url,
                username=slug_to_try,
                business_name=business_name,
                business_website=business_website,
            )
        )

    if not tasks:
        return []

    results: list[dict[str, Any]] = []
    collected_at = datetime.now(timezone.utc).isoformat()
    inspected = await asyncio.gather(*tasks, return_exceptions=True)
    for (plat, cand_url), outcome in zip(targets, inspected):
        if isinstance(outcome, Exception):
            continue
        if outcome.status_label in ("Unable to Access", "Private") or outcome.http_status in (401, 403, 404, 429):
            continue
        if outcome.identity_match is True:
            results.append(
                {
                    "platform": plat,
                    "profile_url": outcome.evidence_url or cand_url,
                    "display_name": outcome.profile_name,
                    "bio_snippet": outcome.bio_description[:220] if outcome.bio_description else None,
                    "identity_match": True,
                    "source": "Public Handle Verification",
                    "verification_status": "verified",
                    "collected_at": collected_at,
                    "status": "Matched",
                }
            )
    return results


async def search_social_platforms_for_business(
    *,
    business_name: str,
    city: Optional[str] = None,
    country: Optional[str] = None,
    business_website: Optional[str] = None,
    existing_platforms: Optional[set[str]] = None,
    probe_handles: bool = True,
) -> dict[str, Any]:
    """
    Search across all supported social media platforms using official APIs primarily:
      1. Google Custom Search API (GOOGLE_CSE_API_KEY + GOOGLE_CSE_CX) across all social networks.
      2. YouTube Data API v3 (YOUTUBE_API_KEY) for YouTube channels.
      3. Optional SearXNG (if explicitly enabled) & SSRF-safe public handle verification.
      4. Direct per-platform search links.
    """
    settings = get_settings()
    already = existing_platforms or set()
    missing_platforms = [p for p in SEARCHABLE_PLATFORMS if p not in already]
    links = build_platform_search_links(
        business_name=business_name,
        city=city,
        country=country,
    )
    query = links[0]["search_query"] if links else business_name

    candidates: list[dict[str, Any]] = []
    api_statuses: dict[str, Any] = {}

    if settings.YOUTUBE_API_KEY and "youtube" in missing_platforms:
        yt_cands, yt_meta = await _search_youtube_api(
            query=query,
            business_name=business_name,
            business_website=business_website,
            api_key=settings.YOUTUBE_API_KEY,
        )
        candidates.extend(yt_cands)
        api_statuses["youtube_api"] = yt_meta
    else:
        api_statuses["youtube_api"] = {
            "provider": "youtube_api",
            "status": API_STATUS_UNABLE_TO_VERIFY,
            "error": "YOUTUBE_API_KEY not configured." if not settings.YOUTUBE_API_KEY else "Already present.",
        }

    cse_cands, cse_meta = await _search_google_cse(
        query=query,
        missing_platforms=missing_platforms,
        business_name=business_name,
        business_website=business_website,
    )
    candidates.extend(cse_cands)
    api_statuses["google_cse"] = cse_meta

    searx_cands, searx_meta = await _search_via_searxng(
        query=query,
        missing_platforms=missing_platforms,
        business_name=business_name,
        business_website=business_website,
    )
    if searx_cands:
        candidates.extend(searx_cands)
    if searx_meta.get("status") not in ("unconfigured", "skipped"):
        api_statuses["searxng"] = searx_meta

    if probe_handles and missing_platforms:
        candidates.extend(
            await _probe_public_handle_candidates(
                missing_platforms=missing_platforms,
                business_name=business_name,
                city=city,
                business_website=business_website,
            )
        )

    deduped: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for cand in candidates:
        norm = normalize_social_url(cand["profile_url"]) or cand["profile_url"]
        if norm in seen_urls:
            continue
        seen_urls.add(norm)
        cand["profile_url"] = norm
        deduped.append(cand)

    return {
        "query": query,
        "missing_platforms": missing_platforms,
        "searched_platforms": list(SEARCHABLE_PLATFORMS),
        "candidates": deduped,
        "platform_search_links": links,
        "search_provider": cse_meta,
        "api_statuses": api_statuses,
    }
