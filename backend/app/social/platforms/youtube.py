import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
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
from app.scanner.website_detector import safe_fetch_website
from app.social.platforms.base import (
    BasePlatformInspector,
    PlatformInspectionResult,
    check_identity_match,
    classify_activity_status,
    compute_profile_completeness,
)


class _TransientYouTubeError(Exception):
    pass


def parse_youtube_atom_feed(
    xml_text: str,
    *,
    active_days_threshold: int = 30,
    irregular_days_threshold: int = 90,
) -> dict:
    """
    Parse public YouTube Atom RSS XML (feeds/videos.xml?channel_id=...)
    and extract real channel title + recent video publication dates without
    inventing subscriber counts or engagement numbers.
    """
    root = ET.fromstring(xml_text)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    author_name = (root.findtext("atom:author/atom:name", default="", namespaces=ns) or "").strip() or None
    channel_title = (root.findtext("atom:title", default="", namespaces=ns) or "").strip() or None

    now = datetime.now(timezone.utc)
    dates: list[datetime] = []
    recent_titles: list[str] = []
    for entry in root.findall("atom:entry", ns):
        pub = entry.findtext("atom:published", default="", namespaces=ns)
        title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
        if pub:
            try:
                dt = datetime.fromisoformat(pub.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                dates.append(dt)
                if title and len(recent_titles) < 5:
                    recent_titles.append(title)
            except ValueError:
                continue

    dates.sort(reverse=True)
    latest_post_date = dates[0] if dates else None
    posts_30d = sum(1 for d in dates if d >= now - timedelta(days=30)) if dates else None
    posts_90d = sum(1 for d in dates if d >= now - timedelta(days=90)) if dates else None
    freq_per_week = round((posts_90d or 0) / 12.85, 2) if posts_90d is not None else None
    activity_status = (
        classify_activity_status(
            latest_post_date=latest_post_date,
            posts_30d=posts_30d,
            posts_90d=posts_90d,
            active_days_threshold=active_days_threshold,
            irregular_days_threshold=irregular_days_threshold,
        )
        if dates
        else "Not Verified"
    )

    return {
        "channel_name": author_name or channel_title,
        "latest_post_date": latest_post_date,
        "posts_30d": posts_30d,
        "posts_90d": posts_90d,
        "posting_frequency_per_week": freq_per_week,
        "activity_status": activity_status,
        "entries_checked": len(dates),
        "recent_titles": recent_titles,
    }


async def _yt_api_get(url: str, params: dict[str, Any]) -> tuple[Optional[dict[str, Any]], str, Optional[str]]:
    async def _do_get() -> httpx.Response:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(url, params=params)
            if resp.status_code >= 500:
                raise _TransientYouTubeError(f"HTTP {resp.status_code}")
            return resp

    try:
        resp = await fetch_with_retries(
            _do_get,
            retries=2,
            backoff_seconds=0.4,
            retry_exceptions=(_TransientYouTubeError, httpx.TimeoutException, httpx.ConnectError),
        )
    except Exception as exc:
        return None, API_STATUS_UNABLE_TO_VERIFY, f"YouTube Data API request failed ({exc.__class__.__name__})."

    if resp.status_code != 200:
        try:
            err_json = resp.json()
        except Exception:
            err_json = {}
        api_status, msg = classify_google_api_error(resp.status_code, err_json)
        return None, api_status, msg

    return resp.json(), API_STATUS_OK, None


class YouTubeInspector(BasePlatformInspector):
    """
    Primary YouTube Data API v3 inspector (when YOUTUBE_API_KEY is configured):
    - Identifies channel by ID, @handle, or username.
    - Collects subscriber count (when public), video count, views, and description.
    - Queries the channel's uploads playlist for recent videos and exact 30d/90d activity.
    - Falls back to YouTube public Atom RSS feed when YOUTUBE_API_KEY is unconfigured.
    """

    platform = "youtube"
    source_name = "YouTube Data API v3"

    async def inspect(
        self,
        *,
        profile_url: str,
        username: Optional[str],
        business_name: str,
        business_website: Optional[str],
        active_days_threshold: int = 30,
        irregular_days_threshold: int = 90,
    ) -> PlatformInspectionResult:
        res = await super().inspect(
            profile_url=profile_url,
            username=username,
            business_name=business_name,
            business_website=business_website,
            active_days_threshold=active_days_threshold,
            irregular_days_threshold=irregular_days_threshold,
        )
        if res.status_label in ("Private", "Unable to Access") and res.http_status in (401, 403, 404, 429):
            return res

        settings = get_settings()
        channel_id: Optional[str] = None
        handle: Optional[str] = None
        legacy_user: Optional[str] = None

        m_cid = re.search(r"/channel/(UC[a-zA-Z0-9_-]{20,})", profile_url)
        if m_cid:
            channel_id = m_cid.group(1)
        m_handle = re.search(r"/@([a-zA-Z0-9._-]+)", profile_url)
        if m_handle:
            handle = f"@{m_handle.group(1)}"
        m_user = re.search(r"/(?:user|c)/([a-zA-Z0-9._-]+)", profile_url)
        if m_user and not channel_id and not handle:
            legacy_user = m_user.group(1)

        if not channel_id and not settings.YOUTUBE_API_KEY:
            fetch = await safe_fetch_website(profile_url)
            if fetch.html_content:
                m_html = re.search(r'"externalId"\s*:\s*"(UC[a-zA-Z0-9_-]{20,})"', fetch.html_content)
                if m_html:
                    channel_id = m_html.group(1)

        # 1. Primary path: Official YouTube Data API v3 when YOUTUBE_API_KEY is configured
        if settings.YOUTUBE_API_KEY:
            cache_key = f"yt_api:{channel_id or handle or legacy_user or profile_url}:{active_days_threshold}:{irregular_days_threshold}"
            cached_api = social_cache.get(cache_key)
            if cached_api is not None:
                return cached_api

            await provider_rate_limiter.wait_if_needed("youtube_api", 0.3)
            ch_params: dict[str, Any] = {
                "part": "snippet,statistics,contentDetails",
                "key": settings.YOUTUBE_API_KEY,
            }
            if channel_id:
                ch_params["id"] = channel_id
            elif handle:
                ch_params["forHandle"] = handle
            elif legacy_user:
                ch_params["forUsername"] = legacy_user

            ch_data = None
            yt_status = API_STATUS_UNABLE_TO_VERIFY
            yt_err: Optional[str] = None
            if any(k in ch_params for k in ("id", "forHandle", "forUsername")):
                ch_data, yt_status, yt_err = await _yt_api_get(
                    "https://www.googleapis.com/youtube/v3/channels",
                    ch_params,
                )

            items = (ch_data or {}).get("items") or []
            if not items and yt_status in (API_STATUS_OK, API_STATUS_UNABLE_TO_VERIFY) and legacy_user:
                # Modern /c/ vanity URLs often resolve via @handle or HTML externalId without needing 100-unit search
                h_data, h_status, h_err = await _yt_api_get(
                    "https://www.googleapis.com/youtube/v3/channels",
                    {"part": "snippet,statistics,contentDetails", "forHandle": f"@{legacy_user}", "key": settings.YOUTUBE_API_KEY},
                )
                if h_data and (h_data.get("items") or []):
                    items = h_data["items"]
                    yt_status = h_status
                else:
                    html_fetch = await safe_fetch_website(profile_url)
                    if html_fetch.html_content:
                        m_ext = re.search(r'"externalId"\s*:\s*"(UC[a-zA-Z0-9_-]{20,})"', html_fetch.html_content)
                        if m_ext:
                            cid_data, cid_status, cid_err = await _yt_api_get(
                                "https://www.googleapis.com/youtube/v3/channels",
                                {"part": "snippet,statistics,contentDetails", "id": m_ext.group(1), "key": settings.YOUTUBE_API_KEY},
                            )
                            if cid_data and (cid_data.get("items") or []):
                                items = cid_data["items"]
                                yt_status = cid_status

            if not items and yt_status in (API_STATUS_OK, API_STATUS_UNABLE_TO_VERIFY) and (legacy_user or not channel_id):
                # Fallback via search API for custom /c/ vanity names
                search_q = legacy_user or handle or business_name
                s_data, s_status, s_err = await _yt_api_get(
                    "https://www.googleapis.com/youtube/v3/search",
                    {"part": "snippet", "type": "channel", "maxResults": 1, "q": search_q, "key": settings.YOUTUBE_API_KEY},
                )
                yt_status = s_status if s_data is None else yt_status
                yt_err = s_err or yt_err
                s_items = (s_data or {}).get("items") or []
                found_cid = (s_items[0].get("id") or {}).get("channelId") if s_items else None
                if found_cid:
                    ch_data, yt_status, yt_err = await _yt_api_get(
                        "https://www.googleapis.com/youtube/v3/channels",
                        {"part": "snippet,statistics,contentDetails", "id": found_cid, "key": settings.YOUTUBE_API_KEY},
                    )
                    items = (ch_data or {}).get("items") or []

            if yt_status in ("API Limit Reached", "Permission Required"):
                res.source = "YouTube Data API v3"
                res.verification_status = "inaccessible"
                res.status_label = yt_status
                res.activity_status = yt_status
                res.error_detail = yt_err
                res.collected_metrics["api_status"] = yt_status
                res.collected_metrics["collected_at"] = datetime.now(timezone.utc).isoformat()
                return res

            if items:
                item = items[0]
                channel_id = item.get("id") or channel_id
                snip = item.get("snippet") or {}
                stats = item.get("statistics") or {}
                content_det = item.get("contentDetails") or {}
                uploads_pl = (content_det.get("relatedPlaylists") or {}).get("uploads")

                res.source = "YouTube Data API v3"
                res.profile_name = snip.get("title") or res.profile_name
                res.bio_description = snip.get("description") or res.bio_description
                res.has_profile_picture = bool((snip.get("thumbnails") or {}).get("default"))
                if stats.get("subscriberCount") is not None and not stats.get("hiddenSubscriberCount"):
                    res.followers_count = int(stats["subscriberCount"])
                if stats.get("viewCount") is not None:
                    res.recent_views = int(stats["viewCount"])
                if stats.get("videoCount") is not None:
                    res.collected_metrics["video_count"] = int(stats["videoCount"])
                res.collected_metrics["channel_id"] = channel_id
                res.collected_metrics["api_status"] = API_STATUS_OK
                res.collected_metrics["collected_at"] = datetime.now(timezone.utc).isoformat()

                dates: list[datetime] = []
                recent_titles: list[str] = []
                if uploads_pl:
                    pl_data, pl_status, _ = await _yt_api_get(
                        "https://www.googleapis.com/youtube/v3/playlistItems",
                        {
                            "part": "snippet,contentDetails",
                            "playlistId": uploads_pl,
                            "maxResults": 15,
                            "key": settings.YOUTUBE_API_KEY,
                        },
                    )
                    if pl_data:
                        for pitem in pl_data.get("items") or []:
                            psnip = pitem.get("snippet") or {}
                            pdet = pitem.get("contentDetails") or {}
                            pub = pdet.get("videoPublishedAt") or psnip.get("publishedAt")
                            title = (psnip.get("title") or "").strip()
                            if pub:
                                try:
                                    dt = datetime.fromisoformat(str(pub).replace("Z", "+00:00"))
                                    if dt.tzinfo is None:
                                        dt = dt.replace(tzinfo=timezone.utc)
                                    dates.append(dt)
                                    if title and len(recent_titles) < 5:
                                        recent_titles.append(title)
                                except ValueError:
                                    continue

                now = datetime.now(timezone.utc)
                if dates:
                    dates.sort(reverse=True)
                    res.latest_post_date = dates[0]
                    res.posts_30d = sum(1 for d in dates if d >= now - timedelta(days=30))
                    res.posts_90d = sum(1 for d in dates if d >= now - timedelta(days=90))
                    res.posting_frequency_per_week = round((res.posts_90d or 0) / 12.85, 2)
                    res.activity_status = classify_activity_status(
                        latest_post_date=res.latest_post_date,
                        posts_30d=res.posts_30d,
                        posts_90d=res.posts_90d,
                        active_days_threshold=active_days_threshold,
                        irregular_days_threshold=irregular_days_threshold,
                    )
                    res.status_label = res.activity_status
                    res.verification_status = "verified"
                    res.confidence = 0.95
                    res.coverage = 0.95
                    res.collected_metrics["recent_video_titles"] = recent_titles
                else:
                    res.verification_status = "verified"
                    res.activity_status = API_STATUS_NO_RESULTS
                    res.status_label = "Not Verified"
                    res.confidence = 0.75
                    res.coverage = 0.7

                res.profile_completeness_pct = compute_profile_completeness(
                    profile_name=res.profile_name,
                    has_profile_picture=res.has_profile_picture,
                    bio_description=res.bio_description,
                    website_link=res.website_link,
                    contact_info=res.contact_info,
                )
                res.identity_match = check_identity_match(
                    business_name=business_name,
                    business_website=business_website,
                    profile_name=res.profile_name,
                    username=res.username,
                    bio_description=res.bio_description,
                    profile_website=res.website_link,
                )
                social_cache.set(cache_key, res, 600.0)
                return res

        # 2. Public Atom RSS feed path when YOUTUBE_API_KEY is unconfigured
        if channel_id:
            feed_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
            cache_key = f"yt_rss:{channel_id}:{active_days_threshold}:{irregular_days_threshold}"
            parsed = social_cache.get(cache_key)
            if parsed is None:
                await provider_rate_limiter.wait_if_needed("youtube_rss", 0.3)

                async def _fetch_feed() -> Optional[dict]:
                    async with httpx.AsyncClient(
                        timeout=10.0,
                        headers={"User-Agent": settings.SCANNER_USER_AGENT},
                    ) as client:
                        feed_resp = await client.get(feed_url)
                        if feed_resp.status_code == 200 and "<feed" in feed_resp.text:
                            return parse_youtube_atom_feed(
                                feed_resp.text,
                                active_days_threshold=active_days_threshold,
                                irregular_days_threshold=irregular_days_threshold,
                            )
                        return None

                try:
                    parsed = await fetch_with_retries(_fetch_feed, retries=1, backoff_seconds=0.4)
                    if parsed is not None:
                        social_cache.set(cache_key, parsed, 600.0)
                except Exception:
                    parsed = None

            if parsed is not None:
                res.source = "YouTube Public Atom RSS Feed"
                if parsed.get("channel_name") and not res.profile_name:
                    res.profile_name = parsed["channel_name"]
                res.collected_metrics["channel_id"] = channel_id
                res.collected_metrics["rss_feed_url"] = feed_url
                res.collected_metrics["feed_entries_checked"] = parsed["entries_checked"]
                res.collected_metrics["api_status"] = API_STATUS_UNABLE_TO_VERIFY if not settings.YOUTUBE_API_KEY else API_STATUS_OK
                res.collected_metrics["collected_at"] = datetime.now(timezone.utc).isoformat()
                if parsed["entries_checked"] > 0:
                    res.latest_post_date = parsed["latest_post_date"]
                    res.posts_30d = parsed["posts_30d"]
                    res.posts_90d = parsed["posts_90d"]
                    res.posting_frequency_per_week = parsed["posting_frequency_per_week"]
                    res.activity_status = parsed["activity_status"]
                    res.status_label = parsed["activity_status"]
                    res.verification_status = "verified"
                    res.confidence = 0.85
                    res.coverage = 0.8
                    if parsed.get("recent_titles"):
                        res.collected_metrics["recent_video_titles"] = parsed["recent_titles"]
                else:
                    res.verification_status = "unverified"
                    res.activity_status = "Not Verified"
                    res.status_label = "Not Verified"

        if not settings.YOUTUBE_API_KEY and "api_status" not in res.collected_metrics:
            res.collected_metrics["api_status"] = API_STATUS_UNABLE_TO_VERIFY

        res.profile_completeness_pct = compute_profile_completeness(
            profile_name=res.profile_name,
            has_profile_picture=res.has_profile_picture,
            bio_description=res.bio_description,
            website_link=res.website_link,
            contact_info=res.contact_info,
        )
        res.identity_match = check_identity_match(
            business_name=business_name,
            business_website=business_website,
            profile_name=res.profile_name,
            username=res.username,
            bio_description=res.bio_description,
            profile_website=res.website_link,
        )
        return res
