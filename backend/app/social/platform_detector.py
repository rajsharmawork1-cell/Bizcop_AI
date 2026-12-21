import re
from typing import Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

SUPPORTED_PLATFORMS = (
    "instagram",
    "facebook",
    "linkedin",
    "youtube",
    "tiktok",
    "x",
    "pinterest",
    "other",
)

_PLATFORM_DOMAINS: list[tuple[str, tuple[str, ...]]] = [
    ("instagram", ("instagram.com", "instagr.am")),
    ("facebook", ("facebook.com", "fb.com", "fb.me")),
    ("linkedin", ("linkedin.com",)),
    ("youtube", ("youtube.com", "youtu.be")),
    ("tiktok", ("tiktok.com",)),
    ("x", ("x.com", "twitter.com")),
    ("pinterest", ("pinterest.com", "pin.it")),
]

_SHARE_OR_GENERIC_PATH_TOKENS = (
    "/sharer",
    "/share.php",
    "/sharearticle",
    "/sharing/",
    "/dialog/",
    "/intent/",
    "/share?",
    "/pin/create",
    "/accounts/login",
    "/accounts/signup",
    "/login",
    "/signup",
    "/oauth",
    "/privacy",
    "/terms",
    "/policies",
    "/help",
    "/plugins/",
)

_TRACKING_QUERY_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "fbclid",
    "igshid",
    "si",
    "ref",
    "feature",
    "source",
    "mibextid",
}


def detect_social_platform(raw_url: str) -> str:
    try:
        parsed = urlparse(raw_url.strip())
        host = (parsed.hostname or "").lower()
        for platform, domains in _PLATFORM_DOMAINS:
            if any(host == d or host.endswith(f".{d}") for d in domains):
                return platform
    except Exception:
        pass
    return "other"


def is_valid_social_profile_url(raw_url: str) -> bool:
    """
    Return True only for plausible social profile/business pages;
    reject bare platform homepages, share buttons, login/oauth links, and generic utility URLs.
    """
    norm = normalize_social_url(raw_url)
    if not norm:
        return False
    platform = detect_social_platform(norm)
    if platform == "other":
        # Only accept known extra social profile domains if explicitly provided;
        # crawler extracts known social domains only.
        host = (urlparse(norm).hostname or "").lower()
        if not any(d in host for d in ("threads.net", "wa.me", "whatsapp.com", "t.me")):
            return False

    parsed = urlparse(norm)
    path_clean = (parsed.path or "").strip("/")
    full_lower = norm.lower()
    if any(tok in full_lower for tok in _SHARE_OR_GENERIC_PATH_TOKENS):
        return False

    # Reject bare homepages with no path & no profile query id (e.g. https://facebook.com/)
    if not path_clean:
        if platform == "facebook" and "id=" in parsed.query.lower():
            return True
        return False

    segments = [s for s in path_clean.split("/") if s]
    if platform == "linkedin" and segments[0].lower() in ("share", "sharing", "feed", "jobs", "learning"):
        return False
    if platform == "youtube" and segments[0].lower() in ("watch", "embed", "shorts", "results"):
        return False
    if platform == "x" and segments[0].lower() in ("home", "explore", "search", "share", "i"):
        if not (len(segments) >= 3 and segments[0].lower() == "i"):
            return False
    if platform == "instagram" and segments[0].lower() in ("p", "reel", "explore", "accounts", "stories"):
        return False
    if platform == "facebook" and segments[0].lower() in ("sharer.php", "share.php", "dialog", "plugins", "watch"):
        return False
    return True


def normalize_social_url(raw_url: str) -> Optional[str]:
    raw = (raw_url or "").strip()
    if not raw or raw.startswith(("mailto:", "tel:", "javascript:", "#")):
        return None
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", raw):
        raw = f"https://{raw}"
    try:
        parsed = urlparse(raw)
        if parsed.scheme.lower() not in ("http", "https"):
            return None
        host = (parsed.hostname or "").lower()
        if not host or "." not in host:
            return None
        if host.startswith("m.") and len(host) > 4:
            host = host[2:]
        if host in ("twitter.com", "www.twitter.com"):
            host = "x.com"

        clean_path = re.sub(r"/+", "/", parsed.path or "").rstrip("/")
        filtered_qs = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if k.lower() not in _TRACKING_QUERY_PARAMS
        ]
        query_str = urlencode(filtered_qs) if filtered_qs else ""
        return urlunparse(("https", host, clean_path, "", query_str, ""))
    except Exception:
        return None


def extract_username_from_url(url: str, platform: str) -> Optional[str]:
    try:
        parsed = urlparse(url)
        parts = [p for p in parsed.path.split("/") if p]
        if not parts:
            return None
        if platform == "linkedin" and len(parts) >= 2 and parts[0] in ("company", "in", "school"):
            return parts[1].strip("@")
        if platform == "youtube":
            if parts[0].startswith("@"):
                return parts[0]
            if len(parts) >= 2 and parts[0] in ("c", "channel", "user"):
                return parts[1]
        if platform in ("instagram", "tiktok", "x", "facebook", "pinterest"):
            first = parts[0].strip("@")
            if first.lower() not in ("pages", "p", "reel", "watch", "share", "groups"):
                return first
        return parts[0].strip("@")
    except Exception:
        return None
