import json
import xml.etree.ElementTree as ET
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Optional
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

from app.core.config import get_settings
from app.scanner.ssrf_guard import (
    SSRFBlockedError,
    host_rate_limiter,
    validate_url_for_scan,
)
from app.social.platform_detector import (
    detect_social_platform,
    extract_username_from_url,
    is_valid_social_profile_url,
    normalize_social_url,
)

MAX_REDIRECTS = 5
_SKIP_EXTENSIONS = (
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".svg",
    ".ico",
    ".css",
    ".js",
    ".woff",
    ".woff2",
    ".ttf",
    ".zip",
    ".rar",
    ".mp4",
    ".mp3",
    ".avi",
    ".mov",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
)
_SKIP_PATH_FRAGMENTS = (
    "/wp-login",
    "/wp-admin",
    "/login",
    "/signin",
    "/sign-in",
    "/logout",
    "/register",
    "/cart",
    "/checkout",
    "/my-account",
    "/cdn-cgi/",
)
_PRIORITY_KEYWORDS = (
    "contact",
    "about",
    "service",
    "product",
    "solution",
    "team",
    "blog",
    "news",
    "social",
    "connect",
)
_KNOWN_SOCIAL_HOST_TOKENS = (
    "instagram.com",
    "instagr.am",
    "facebook.com",
    "fb.com",
    "fb.me",
    "linkedin.com",
    "youtube.com",
    "youtu.be",
    "tiktok.com",
    "x.com",
    "twitter.com",
    "pinterest.com",
    "pin.it",
)


@dataclass
class CrawledPageRecord:
    page_url: str
    page_title: Optional[str]
    http_status: Optional[int]
    discovered_from: str
    contains_social_links: bool = False
    social_links_count: int = 0
    error_message: Optional[str] = None
    crawled_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class DetectedSocialCandidate:
    platform: str
    original_url: str
    normalized_url: str
    username: Optional[str]
    source_page_url: str
    detected_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class WebsiteCrawlOutput:
    start_url: str
    pages: list[CrawledPageRecord] = field(default_factory=list)
    detected_socials: list[DetectedSocialCandidate] = field(default_factory=list)
    pages_discovered: int = 0
    pages_processed: int = 0
    failed_pages: int = 0
    robots_disallowed: bool = False
    error_message: Optional[str] = None


def _base_registrable_host(hostname: str) -> str:
    h = hostname.lower().strip(".")
    if h.startswith("www."):
        h = h[4:]
    return h


def is_same_approved_domain(candidate_url: str, root_hostname: str) -> bool:
    """Restrict crawl strictly to the approved business domain and its subdomains."""
    try:
        cand_host = (urlparse(candidate_url).hostname or "").lower().strip(".")
        if not cand_host:
            return False
        base = _base_registrable_host(root_hostname)
        return cand_host == base or cand_host.endswith(f".{base}")
    except Exception:
        return False


def normalize_internal_page_url(raw_url: str) -> Optional[str]:
    try:
        parsed = urlparse(raw_url.strip())
        if parsed.scheme.lower() not in ("http", "https"):
            return None
        host = (parsed.hostname or "").lower()
        if not host:
            return None
        path = parsed.path or "/"
        if path != "/" and path.endswith("/"):
            path = path.rstrip("/")
        filtered_qs = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if not k.lower().startswith("utm_")
        ]
        qs = urlencode(filtered_qs) if filtered_qs else ""
        netloc = f"{host}:{parsed.port}" if parsed.port else host
        return urlunparse((parsed.scheme.lower(), netloc, path, "", qs, ""))
    except Exception:
        return None


def _should_skip_internal_url(url: str) -> bool:
    lower = url.lower()
    path_only = urlparse(lower).path
    if any(path_only.endswith(ext) for ext in _SKIP_EXTENSIONS):
        return True
    if any(frag in path_only for frag in _SKIP_PATH_FRAGMENTS):
        return True
    return False


def _score_priority(url: str, source_tag: str) -> int:
    lower = url.lower()
    score = 0
    if any(k in lower for k in _PRIORITY_KEYWORDS):
        score += 10
    if source_tag in ("footer", "header", "navigation"):
        score += 5
    elif source_tag == "sitemap.xml":
        score += 3
    return score


def _extract_links_and_socials_from_html(
    page_url: str,
    html_content: str,
    root_hostname: str,
) -> tuple[Optional[str], list[tuple[str, str]], list[tuple[str, str]]]:
    """
    Parse HTML once (never executes scripts) to return:
    - page_title
    - list of (internal_url, discovered_from_tag)
    - list of (raw_social_url, normalized_social_url)
    """
    if not html_content:
        return None, [], []

    soup = BeautifulSoup(html_content, "lxml")
    title = soup.title.get_text(" ", strip=True)[:480] if soup.title else None

    internal_links: list[tuple[str, str]] = []
    seen_internal: set[str] = set()
    social_candidates: list[tuple[str, str]] = []

    def _classify_anchor_region(tag: Any) -> str:
        for parent in tag.parents:
            name = getattr(parent, "name", "")
            if name == "footer":
                return "footer"
            if name == "header":
                return "header"
            if name == "nav":
                return "navigation"
            classes = " ".join(parent.get("class") or []).lower() if hasattr(parent, "get") else ""
            el_id = (parent.get("id") or "").lower() if hasattr(parent, "get") else ""
            combined = f"{classes} {el_id}"
            if "footer" in combined:
                return "footer"
            if "header" in combined or "topbar" in combined:
                return "header"
            if "nav" in combined or "menu" in combined:
                return "navigation"
        return "internal_link"

    for a in soup.find_all("a", href=True):
        href = (a.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        abs_url = urljoin(page_url, href)
        parsed = urlparse(abs_url)
        host = (parsed.hostname or "").lower()

        if any(tok in host for tok in _KNOWN_SOCIAL_HOST_TOKENS):
            if is_valid_social_profile_url(abs_url):
                norm_s = normalize_social_url(abs_url)
                if norm_s:
                    social_candidates.append((abs_url, norm_s))
            continue

        if is_same_approved_domain(abs_url, root_hostname):
            norm_p = normalize_internal_page_url(abs_url)
            if norm_p and not _should_skip_internal_url(norm_p) and norm_p not in seen_internal:
                seen_internal.add(norm_p)
                internal_links.append((norm_p, _classify_anchor_region(a)))

    # Also check rel="me" links and JSON-LD sameAs social profiles
    for link_tag in soup.find_all("link", href=True):
        rels = [r.lower() for r in (link_tag.get("rel") or [])]
        if "me" in rels:
            abs_url = urljoin(page_url, (link_tag.get("href") or "").strip())
            if any(tok in abs_url.lower() for tok in _KNOWN_SOCIAL_HOST_TOKENS):
                if is_valid_social_profile_url(abs_url):
                    norm_s = normalize_social_url(abs_url)
                    if norm_s:
                        social_candidates.append((abs_url, norm_s))

    for script in soup.find_all("script", attrs={"type": "application/ld+json"})[:6]:
        try:
            payload = json.loads(script.string or "{}")
            stack = [payload]
            while stack:
                item = stack.pop()
                if isinstance(item, list):
                    stack.extend(item[:10])
                elif isinstance(item, dict):
                    same_as = item.get("sameAs")
                    if isinstance(same_as, str):
                        same_as = [same_as]
                    if isinstance(same_as, list):
                        for cand in same_as[:20]:
                            if isinstance(cand, str) and is_valid_social_profile_url(cand):
                                norm_s = normalize_social_url(cand)
                                if norm_s:
                                    social_candidates.append((cand, norm_s))
                    for val in item.values():
                        if isinstance(val, (dict, list)):
                            stack.append(val)
        except Exception:
            continue

    return title, internal_links, social_candidates


async def _ssrf_safe_get_text(
    client: httpx.AsyncClient,
    raw_url: str,
    *,
    headers: dict[str, str],
    max_bytes: int,
    per_host_delay: float,
    root_hostname: Optional[str] = None,
    _tls_retry: bool = False,
) -> tuple[Optional[str], Optional[int], str, Optional[str]]:
    """Fetch a single URL validating SSRF before initial connection & every redirect."""
    current = raw_url
    seen: set[str] = set()
    try:
        for _ in range(MAX_REDIRECTS + 1):
            if current in seen:
                return None, None, "", "Redirect loop detected"
            seen.add(current)

            target = validate_url_for_scan(current)
            if root_hostname and not is_same_approved_domain(current, root_hostname):
                return None, None, "", "Redirected outside approved business domain"
            host_rate_limiter.wait_if_needed(target.hostname, per_host_delay)

            async with client.stream("GET", current, headers=headers) as resp:
                code = resp.status_code
                if code in (301, 302, 303, 307, 308):
                    loc = resp.headers.get("location")
                    if not loc:
                        return current, code, "", "Redirect missing Location header"
                    next_url = urljoin(current, loc)
                    validate_url_for_scan(next_url)
                    if root_hostname and not is_same_approved_domain(next_url, root_hostname):
                        return next_url, code, "", "Redirect outside approved domain blocked"
                    current = next_url
                    continue

                ctype = (resp.headers.get("content-type") or "").lower()
                if ctype and not any(
                    ok in ctype for ok in ("text/html", "application/xhtml", "text/plain", "xml")
                ):
                    return current, code, "", f"Skipped non-HTML/XML content-type ({ctype})"

                chunks: list[bytes] = []
                total = 0
                async for chunk in resp.aiter_bytes():
                    total += len(chunk)
                    if total > max_bytes:
                        chunks.append(chunk[: max_bytes - (total - len(chunk))])
                        break
                    chunks.append(chunk)
                text = b"".join(chunks).decode("utf-8", errors="replace")
                return current, code, text, None

        return current, None, "", "Exceeded maximum redirect hops"
    except SSRFBlockedError as exc:
        return current, None, "", str(exc)
    except httpx.TimeoutException:
        return current, None, "", "Request timed out"
    except httpx.HTTPError as exc:
        err_up = f"{exc}".upper()
        if not _tls_retry and ("CERTIFICATE_VERIFY_FAILED" in err_up or "SSL" in err_up):
            async with httpx.AsyncClient(
                timeout=client.timeout, follow_redirects=False, verify=False
            ) as relaxed_cli:
                return await _ssrf_safe_get_text(
                    relaxed_cli,
                    raw_url,
                    headers=headers,
                    max_bytes=max_bytes,
                    per_host_delay=per_host_delay,
                    root_hostname=root_hostname,
                    _tls_retry=True,
                )
        return current, None, "", f"HTTP error: {exc}"
    except Exception as exc:
        return current, None, "", f"Unexpected crawl error: {exc}"


async def _discover_sitemap_urls(
    client: httpx.AsyncClient,
    base_root: str,
    root_hostname: str,
    *,
    headers: dict[str, str],
    max_bytes: int,
    per_host_delay: float,
) -> tuple[Optional[RobotFileParser], list[tuple[str, str]]]:
    """Fetch robots.txt + sitemaps safely and return (RobotParser, [(url, discovered_from)])."""
    discovered: list[tuple[str, str]] = []
    sitemap_candidates: list[tuple[str, str]] = []
    robot_parser: Optional[RobotFileParser] = None

    robots_url = f"{base_root}/robots.txt"
    _, r_code, r_text, _ = await _ssrf_safe_get_text(
        client,
        robots_url,
        headers=headers,
        max_bytes=262144,
        per_host_delay=per_host_delay,
        root_hostname=root_hostname,
    )
    if r_code and 200 <= r_code < 400 and r_text:
        rp = RobotFileParser()
        rp.parse(r_text.splitlines()[:500])
        robot_parser = rp
        for line in r_text.splitlines():
            if line.lower().startswith("sitemap:"):
                sm_url = line.split(":", 1)[1].strip()
                if sm_url and is_same_approved_domain(sm_url, root_hostname):
                    sitemap_candidates.append((sm_url, "robots.txt"))

    default_sm = f"{base_root}/sitemap.xml"
    if not any(s[0] == default_sm for s in sitemap_candidates):
        sitemap_candidates.append((default_sm, "sitemap.xml"))

    seen_sm: set[str] = set()
    child_queue: list[tuple[str, str]] = list(sitemap_candidates[:4])
    while child_queue and len(seen_sm) < 4:
        sm_url, src_label = child_queue.pop(0)
        if sm_url in seen_sm:
            continue
        seen_sm.add(sm_url)
        _, sm_code, sm_xml, _ = await _ssrf_safe_get_text(
            client,
            sm_url,
            headers=headers,
            max_bytes=min(max_bytes, 1_000_000),
            per_host_delay=per_host_delay,
            root_hostname=root_hostname,
        )
        if not sm_code or sm_code >= 400 or not sm_xml or "<" not in sm_xml:
            continue
        try:
            root_el = ET.fromstring(sm_xml)
            tag_lower = root_el.tag.lower()
            for loc_el in root_el.iter():
                if loc_el.tag.lower().endswith("loc") and loc_el.text:
                    loc_url = loc_el.text.strip()
                    if not is_same_approved_domain(loc_url, root_hostname):
                        continue
                    if tag_lower.endswith("sitemapindex") and len(child_queue) < 4:
                        child_queue.append((loc_url, "sitemap.xml"))
                    else:
                        norm_u = normalize_internal_page_url(loc_url)
                        if norm_u and not _should_skip_internal_url(norm_u):
                            discovered.append((norm_u, src_label))
                    if len(discovered) >= 30:
                        break
        except ET.ParseError:
            continue

    return robot_parser, discovered


async def crawl_website_for_social_profiles(
    start_url: str,
    *,
    homepage_html: str = "",
    homepage_title: Optional[str] = None,
    homepage_status: Optional[int] = None,
    max_pages: int = 12,
    max_depth: int = 2,
    progress_callback: Optional[Callable[[int, int, int], Awaitable[None]]] = None,
) -> WebsiteCrawlOutput:
    """
    SSRF-safe internal webpage crawler starting from an already-validated business website URL.
    Discovers internal webpages via homepage nav/header/footer/body links + robots.txt + sitemap.xml,
    extracts and deduplicates social media profile links, and records all page audit outcomes.
    """
    settings = get_settings()
    output = WebsiteCrawlOutput(start_url=start_url)

    norm_start = normalize_internal_page_url(start_url) or start_url
    parsed_start = urlparse(norm_start)
    root_hostname = (parsed_start.hostname or "").lower()
    if not root_hostname:
        output.error_message = "Invalid website hostname"
        return output

    try:
        validate_url_for_scan(norm_start)
    except SSRFBlockedError as exc:
        output.error_message = str(exc)
        return output

    base_root = f"{parsed_start.scheme}://{parsed_start.netloc}"
    headers = {
        "User-Agent": settings.SCANNER_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.8",
    }
    timeout = httpx.Timeout(
        connect=settings.SCANNER_CONNECT_TIMEOUT,
        read=settings.SCANNER_READ_TIMEOUT,
        write=5.0,
        pool=5.0,
    )

    visited: set[str] = set()
    queued: set[str] = set()
    social_map: dict[tuple[str, str], DetectedSocialCandidate] = {}

    def _register_socials(page_url: str, cands: list[tuple[str, str]]) -> int:
        count_on_page = 0
        for raw_s, norm_s in cands:
            plat = detect_social_platform(norm_s)
            key = (plat, norm_s)
            count_on_page += 1
            if key not in social_map:
                social_map[key] = DetectedSocialCandidate(
                    platform=plat,
                    original_url=raw_s[:580],
                    normalized_url=norm_s[:580],
                    username=extract_username_from_url(norm_s, plat),
                    source_page_url=page_url[:580],
                )
        return count_on_page

    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        robot_parser, sitemap_urls = await _discover_sitemap_urls(
            client,
            base_root,
            root_hostname,
            headers=headers,
            max_bytes=settings.SCANNER_MAX_RESPONSE_BYTES,
            per_host_delay=settings.SCANNER_RATE_LIMIT_PER_HOST_SECONDS,
        )

        if settings.SCANNER_RESPECT_ROBOTS_TXT and robot_parser is not None:
            if not robot_parser.can_fetch(settings.SCANNER_USER_AGENT, norm_start):
                output.robots_disallowed = True
                output.error_message = "Homepage crawling disallowed by robots.txt"
                return output

        # Queue of (url, depth, discovered_from)
        queue: deque[tuple[str, int, str]] = deque()
        queued.add(norm_start)

        if homepage_html:
            visited.add(norm_start)
            hp_title, hp_links, hp_socials = _extract_links_and_socials_from_html(
                norm_start, homepage_html, root_hostname
            )
            found_cnt = _register_socials(norm_start, hp_socials)
            output.pages.append(
                CrawledPageRecord(
                    page_url=norm_start,
                    page_title=hp_title or homepage_title,
                    http_status=homepage_status or 200,
                    discovered_from="homepage",
                    contains_social_links=found_cnt > 0,
                    social_links_count=found_cnt,
                )
            )
            output.pages_processed += 1

            combined_candidates: list[tuple[str, str]] = [*hp_links, *sitemap_urls]
            combined_candidates.sort(key=lambda item: _score_priority(item[0], item[1]), reverse=True)
            for cand_url, disc_from in combined_candidates:
                if cand_url not in queued and cand_url not in visited:
                    queued.add(cand_url)
                    queue.append((cand_url, 1, disc_from))
        else:
            queue.append((norm_start, 0, "homepage"))
            for sm_u, disc_from in sitemap_urls:
                if sm_u not in queued:
                    queued.add(sm_u)
                    queue.append((sm_u, 1, disc_from))

        output.pages_discovered = len(visited) + len(queue)

        while queue and len(visited) < max_pages:
            next_url, depth, disc_from = queue.popleft()
            if next_url in visited:
                continue
            if settings.SCANNER_RESPECT_ROBOTS_TXT and robot_parser is not None:
                if not robot_parser.can_fetch(settings.SCANNER_USER_AGENT, next_url):
                    continue

            visited.add(next_url)
            final_p, http_code, body_html, err = await _ssrf_safe_get_text(
                client,
                next_url,
                headers=headers,
                max_bytes=settings.SCANNER_MAX_RESPONSE_BYTES,
                per_host_delay=settings.SCANNER_RATE_LIMIT_PER_HOST_SECONDS,
                root_hostname=root_hostname,
            )

            if err or not http_code or http_code >= 400:
                output.failed_pages += 1
                output.pages.append(
                    CrawledPageRecord(
                        page_url=final_p or next_url,
                        page_title=None,
                        http_status=http_code,
                        discovered_from=disc_from,
                        contains_social_links=False,
                        social_links_count=0,
                        error_message=err or f"HTTP {http_code}",
                    )
                )
            else:
                page_used = final_p or next_url
                p_title, child_links, page_socials = _extract_links_and_socials_from_html(
                    page_used, body_html, root_hostname
                )
                found_cnt = _register_socials(page_used, page_socials)
                output.pages.append(
                    CrawledPageRecord(
                        page_url=page_used,
                        page_title=p_title,
                        http_status=http_code,
                        discovered_from=disc_from,
                        contains_social_links=found_cnt > 0,
                        social_links_count=found_cnt,
                    )
                )
                output.pages_processed += 1

                if depth < max_depth:
                    child_links.sort(key=lambda item: _score_priority(item[0], item[1]), reverse=True)
                    for cl_url, cl_src in child_links:
                        if cl_url not in queued and cl_url not in visited and len(queued) < max_pages * 3:
                            queued.add(cl_url)
                            queue.append((cl_url, depth + 1, cl_src))
                            output.pages_discovered = len(visited) + len(queue)

            if progress_callback is not None:
                await progress_callback(
                    output.pages_discovered,
                    output.pages_processed,
                    len(social_map),
                )

    output.detected_socials = list(social_map.values())
    if progress_callback is not None:
        await progress_callback(
            output.pages_discovered,
            output.pages_processed,
            len(output.detected_socials),
        )
    return output
