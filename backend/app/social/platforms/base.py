import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any, Optional

from bs4 import BeautifulSoup

from app.discovery.normalizer import normalize_business_name, normalize_url_and_domain
from app.scanner.website_detector import safe_fetch_website

_LOGIN_WALL_PHRASES = (
    "log in to continue",
    "login • instagram",
    "sign in to continue",
    "you must log in to continue",
    "private account",
    "this account is private",
    "join linkedin",
    "authwall",
)


@dataclass
class PlatformInspectionResult:
    platform: str
    profile_url: str
    source: str
    evidence_url: Optional[str]
    verification_status: str  # verified | unverified | inaccessible | private | invalid
    status_label: str  # Active | Inactive | Irregular | Not Verified | Private | Unable to Access
    profile_name: Optional[str] = None
    username: Optional[str] = None
    has_profile_picture: Optional[bool] = None
    bio_description: Optional[str] = None
    website_link: Optional[str] = None
    website_link_works: Optional[bool] = None
    contact_info: Optional[str] = None
    profile_completeness_pct: Optional[float] = None
    identity_match: Optional[bool] = None
    posts_30d: Optional[int] = None
    posts_90d: Optional[int] = None
    latest_post_date: Optional[datetime] = None
    posting_frequency_per_week: Optional[float] = None
    activity_status: str = "Not Verified"
    followers_count: Optional[int] = None
    recent_likes: Optional[int] = None
    recent_comments: Optional[int] = None
    recent_views: Optional[int] = None
    engagement_rate: Optional[float] = None
    http_status: Optional[int] = None
    error_detail: Optional[str] = None
    collected_metrics: dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.0
    coverage: float = 0.0


def classify_activity_status(
    *,
    latest_post_date: Optional[datetime],
    posts_30d: Optional[int],
    posts_90d: Optional[int],
    active_days_threshold: int = 30,
    irregular_days_threshold: int = 90,
) -> str:
    if latest_post_date is None and posts_30d is None and posts_90d is None:
        return "Not Verified"
    now = datetime.now(timezone.utc)
    if latest_post_date is not None:
        dt = latest_post_date if latest_post_date.tzinfo else latest_post_date.replace(tzinfo=timezone.utc)
        age_days = (now - dt).days
        if age_days <= active_days_threshold:
            if posts_30d is not None and posts_30d <= 1 and (posts_90d or 0) <= 2:
                return "Irregular"
            return "Active"
        if age_days <= irregular_days_threshold:
            return "Irregular"
        return "Inactive"
    if (posts_30d or 0) >= 2:
        return "Active"
    if (posts_90d or 0) >= 1:
        return "Irregular"
    return "Inactive"


def compute_profile_completeness(
    *,
    profile_name: Optional[str],
    has_profile_picture: Optional[bool],
    bio_description: Optional[str],
    website_link: Optional[str],
    contact_info: Optional[str],
) -> Optional[float]:
    checks = [
        bool(profile_name),
        has_profile_picture is True,
        bool(bio_description and len(bio_description.strip()) >= 15),
        bool(website_link),
        bool(contact_info),
    ]
    if not any(checks):
        return None
    return round((sum(1 for c in checks if c) / len(checks)) * 100.0, 1)


def check_identity_match(
    *,
    business_name: str,
    business_website: Optional[str],
    profile_name: Optional[str],
    username: Optional[str],
    bio_description: Optional[str],
    profile_website: Optional[str],
) -> Optional[bool]:
    if not profile_name and not username and not profile_website:
        return None
    _, biz_dom = normalize_url_and_domain(business_website)
    _, prof_dom = normalize_url_and_domain(profile_website)
    if biz_dom and prof_dom and biz_dom == prof_dom:
        return True

    norm_biz = normalize_business_name(business_name)
    candidates = [
        normalize_business_name(profile_name or ""),
        normalize_business_name(username or ""),
    ]
    for cand in candidates:
        if not cand or not norm_biz:
            continue
        if norm_biz in cand or cand in norm_biz:
            return True
        if SequenceMatcher(None, norm_biz, cand).ratio() >= 0.65:
            return True

    if bio_description and norm_biz and norm_biz.split()[0] in bio_description.lower():
        return True
    return False


class BasePlatformInspector:
    """Base inspector using SSRF-safe public HTML/OpenGraph inspection without bypassing auth."""

    platform: str = "other"
    source_name: str = "Public Profile Metadata"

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
        fetch = await safe_fetch_website(profile_url)
        res = PlatformInspectionResult(
            platform=self.platform,
            profile_url=profile_url,
            source=self.source_name,
            evidence_url=fetch.final_url or profile_url,
            verification_status="unverified",
            status_label="Not Verified",
            username=username,
            http_status=fetch.http_status,
            error_detail=fetch.error_message,
        )

        if fetch.status == "blocked_ssrf":
            res.verification_status = "invalid"
            res.status_label = "Unable to Access"
            return res

        if fetch.http_status in (401, 403):
            res.verification_status = "private"
            res.status_label = "Private"
            res.error_detail = f"Platform returned HTTP {fetch.http_status} (requires login or access restricted)."
            return res

        if fetch.http_status == 429:
            res.verification_status = "inaccessible"
            res.status_label = "Unable to Access"
            res.error_detail = "Platform rate-limited automated inspection (HTTP 429)."
            return res

        if not fetch.html_content or (fetch.http_status and fetch.http_status >= 400):
            res.verification_status = "inaccessible"
            res.status_label = "Unable to Access"
            return res

        html_lower = fetch.html_content[:12000].lower()
        if any(phrase in html_lower for phrase in _LOGIN_WALL_PHRASES) and "og:title" not in html_lower:
            res.verification_status = "private"
            res.status_label = "Private"
            res.error_detail = "Profile content is behind a login wall or marked private."
            return res

        soup = BeautifulSoup(fetch.html_content, "lxml")

        def meta_prop(prop: str) -> Optional[str]:
            tag = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
            val = (tag.get("content") or "").strip() if tag else ""
            return val or None

        og_title = meta_prop("og:title") or (soup.title.get_text(strip=True) if soup.title else None)
        og_desc = meta_prop("og:description") or meta_prop("description")
        og_image = meta_prop("og:image")

        res.profile_name = og_title[:240] if og_title else None
        res.bio_description = og_desc[:1000] if og_desc else None
        res.has_profile_picture = bool(og_image)

        # Look for JSON-LD structured social metadata if publicly present
        for script in soup.find_all("script", attrs={"type": "application/ld+json"})[:5]:
            try:
                data = json.loads(script.string or "{}")
                if isinstance(data, dict):
                    if data.get("name") and not res.profile_name:
                        res.profile_name = str(data["name"])[:240]
                    if data.get("description") and not res.bio_description:
                        res.bio_description = str(data["description"])[:1000]
                    if data.get("url"):
                        u_str = str(data["url"])
                        if self.platform not in u_str.lower():
                            res.website_link = u_str[:480]
            except Exception:
                continue

        # Extract public email/phone/external website only if visibly present in bio/metadata
        if res.bio_description:
            em = re.search(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", res.bio_description)
            ph = re.search(r"\+?\d[\d\s\-().]{7,15}\d", res.bio_description)
            contacts = [m.group(0) for m in (em, ph) if m]
            if contacts:
                res.contact_info = " | ".join(contacts)

        if res.website_link:
            w_fetch = await safe_fetch_website(res.website_link)
            res.website_link_works = bool(w_fetch.http_status and 200 <= w_fetch.http_status < 400)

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

        # Honest status: public HTML without post timestamps stays Not Verified for activity
        # Never fabricate metrics or classify unknown activity as Inactive.
        if res.profile_name or res.bio_description:
            if res.identity_match is True:
                res.verification_status = "verified"
            elif res.identity_match is False:
                res.verification_status = "manual_review"
            else:
                res.verification_status = "unverified"
            res.status_label = "Not Verified"
            res.activity_status = "Not Verified"
            res.confidence = 0.55 if res.identity_match else 0.35
            res.coverage = 0.45
        else:
            res.verification_status = "inaccessible"
            res.status_label = "Unable to Access"
            res.activity_status = "Unavailable"
            res.confidence = 0.1
            res.coverage = 0.1

        res.collected_metrics = {
            "og_title_found": bool(og_title),
            "og_description_found": bool(og_desc),
            "og_image_found": bool(og_image),
            "http_status": fetch.http_status,
        }
        return res
