import re
from typing import Any, Optional
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from app.core.config import get_settings
from app.intelligence.authenticity import extract_established_year_from_text
from app.scanner.ssrf_guard import SSRFBlockedError, validate_url_for_scan
from app.seo.lighthouse_runner import run_lighthouse_audit
from app.seo.pagespeed_client import run_pagespeed_insights_audit

_EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
_PHONE_RE = re.compile(r"(?:\+?\d[\d\s\-().]{7,18}\d)")
_SOCIAL_DOMAINS = (
    "facebook.com",
    "instagram.com",
    "linkedin.com",
    "twitter.com",
    "x.com",
    "youtube.com",
)


async def _check_url_exists(client: httpx.AsyncClient, url: str) -> bool:
    try:
        validate_url_for_scan(url)
        resp = await client.head(url, follow_redirects=False)
        if resp.status_code == 405:
            resp = await client.get(url, follow_redirects=False)
        return 200 <= resp.status_code < 400
    except (SSRFBlockedError, httpx.HTTPError):
        return False


async def audit_seo_and_content(
    final_url: Optional[str],
    html_content: str,
    html_size_bytes: int,
    response_time_ms: Optional[float],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """
    Extract public content, contact signals, and SEO technical indicators from fetched HTML.
    Never executes scripts; operates strictly on static parsed HTML.
    """
    findings: list[dict[str, Any]] = []
    if not final_url or not html_content:
        return {}, findings

    soup = BeautifulSoup(html_content, "lxml")
    parsed_base = urlparse(final_url)
    base_root = f"{parsed_base.scheme}://{parsed_base.netloc}"

    # Title & meta description
    title_tag = soup.find("title")
    page_title = title_tag.get_text(strip=True)[:480] if title_tag else None

    meta_desc_tag = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
    meta_description = (
        (meta_desc_tag.get("content") or "").strip()[:1000] if meta_desc_tag else None
    )

    # Headings
    h1_tags = [h.get_text(" ", strip=True) for h in soup.find_all("h1") if h.get_text(strip=True)]
    h2_tags = [
        h.get_text(" ", strip=True)[:200]
        for h in soup.find_all("h2")
        if h.get_text(strip=True)
    ][:20]
    h1_heading = h1_tags[0][:480] if h1_tags else None

    # Canonical & viewport
    canon_tag = soup.find("link", rel=lambda r: r and "canonical" in [x.lower() for x in r] if isinstance(r, list) else (r or "").lower() == "canonical")
    canonical_url = (canon_tag.get("href") or "").strip()[:480] if canon_tag else None

    viewport_tag = soup.find("meta", attrs={"name": re.compile(r"^viewport$", re.I)})
    has_mobile_viewport = viewport_tag is not None and bool(viewport_tag.get("content"))

    # Images & alt text
    imgs = soup.find_all("img")
    images_total = len(imgs)
    images_missing_alt = sum(1 for img in imgs if not (img.get("alt") or "").strip())

    # Links, key pages, social links
    internal_links: list[str] = []
    social_links: set[str] = set()
    has_contact_page = False
    has_about_page = False
    has_services_page = False

    for a in soup.find_all("a", href=True):
        href = (a.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:")):
            continue
        text_lower = a.get_text(" ", strip=True).lower()
        abs_url = urljoin(final_url, href)
        p = urlparse(abs_url)
        host_lower = (p.hostname or "").lower()

        if any(sd in host_lower for sd in _SOCIAL_DOMAINS):
            social_links.add(abs_url)

        if host_lower == (parsed_base.hostname or "").lower():
            if abs_url not in internal_links:
                internal_links.append(abs_url)
            path_and_text = f"{p.path.lower()} {text_lower}"
            if "contact" in path_and_text:
                has_contact_page = True
            if "about" in path_and_text:
                has_about_page = True
            if "service" in path_and_text or "product" in path_and_text or "solution" in path_and_text:
                has_services_page = True

    # Contact extraction from visible text + mailto/tel links
    visible_text = soup.get_text(" ", strip=True)
    word_count = len(visible_text.split())
    observed_established_year = extract_established_year_from_text(visible_text)

    emails: set[str] = set(_EMAIL_RE.findall(visible_text))
    phones: set[str] = set()
    for a in soup.find_all("a", href=True):
        href = (a.get("href") or "").strip()
        if href.lower().startswith("mailto:"):
            addr = href[7:].split("?")[0].strip()
            if _EMAIL_RE.fullmatch(addr):
                emails.add(addr)
        elif href.lower().startswith("tel:"):
            tel = href[4:].strip()
            if len(re.sub(r"\D", "", tel)) >= 7:
                phones.add(tel)

    for match in _PHONE_RE.findall(visible_text[:8000]):
        digits = re.sub(r"\D", "", match)
        if 8 <= len(digits) <= 15:
            phones.add(match.strip())

    # Fetch same-domain contact/about/service pages to recover details missing from the homepage.
    settings = get_settings()
    max_extra = max(1, settings.SCANNER_MAX_PAGES_PER_SITE - 1)
    for link in internal_links[:max_extra]:
        if not any(
            marker in urlparse(link).path.lower()
            for marker in ("contact", "about", "team", "service", "location")
        ):
            continue
        try:
            validate_url_for_scan(link)
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(connect=3.0, read=5.0, write=3.0, pool=3.0),
                headers={"User-Agent": settings.SCANNER_USER_AGENT},
                follow_redirects=True,
            ) as page_client:
                page_response = await page_client.get(link)
            if page_response.status_code >= 400:
                continue
            page_soup = BeautifulSoup(page_response.text, "lxml")
            page_visible_text = page_soup.get_text(" ", strip=True)
            emails.update(_EMAIL_RE.findall(page_visible_text))
            for mailto in page_soup.find_all("a", href=True):
                href = (mailto.get("href") or "").strip()
                abs_href = urljoin(link, href)
                abs_host = (urlparse(abs_href).hostname or "").lower()
                if any(sd in abs_host for sd in _SOCIAL_DOMAINS):
                    social_links.add(abs_href)
                if href.lower().startswith("mailto:"):
                    addr = href[7:].split("?")[0].strip()
                    if _EMAIL_RE.fullmatch(addr):
                        emails.add(addr)
                elif href.lower().startswith("tel:"):
                    tel = href[4:].strip()
                    if len(re.sub(r"\D", "", tel)) >= 7:
                        phones.add(tel)
            for match in _PHONE_RE.findall(page_visible_text[:8000]):
                digits = re.sub(r"\D", "", match)
                if 8 <= len(digits) <= 15:
                    phones.add(match.strip())
        except (SSRFBlockedError, httpx.HTTPError):
            continue

    # Bounded network checks: robots.txt, sitemap.xml, and up to (MAX_PAGES - 1) internal links
    broken_links: list[str] = []

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(connect=3.0, read=5.0, write=3.0, pool=3.0),
        headers={"User-Agent": settings.SCANNER_USER_AGENT},
    ) as client:
        has_robots_txt = await _check_url_exists(client, f"{base_root}/robots.txt")
        has_sitemap_xml = await _check_url_exists(client, f"{base_root}/sitemap.xml")

        for link in internal_links[:max_extra]:
            ok = await _check_url_exists(client, link)
            if not ok:
                broken_links.append(link)

    if settings.PAGESPEED_API_KEY and (settings.PERFORMANCE_PROVIDER or "pagespeed").strip().lower() != "disabled":
        lighthouse_report = await run_pagespeed_insights_audit(final_url, strategy="mobile")
    else:
        lighthouse_report = await run_lighthouse_audit(final_url, force=False)
    pagespeed_score = lighthouse_report.get("performance_score")

    # Evidence-backed SEO findings
    if not page_title:
        findings.append(
            {
                "category": "seo",
                "code": "MISSING_TITLE",
                "title": "Missing HTML <title> tag",
                "severity": "High",
                "description": "The homepage HTML does not define a non-empty <title> element.",
                "evidence": f"Inspected <head> on {final_url}; no <title> text found.",
                "recommendation": "Add a descriptive, unique <title> tag (50–60 characters) summarizing business name, service, and location.",
                "source_url": final_url,
            }
        )

    if not meta_description:
        findings.append(
            {
                "category": "seo",
                "code": "MISSING_META_DESCRIPTION",
                "title": "Missing meta description",
                "severity": "Medium",
                "description": "The homepage does not include a meta description tag for search result snippets.",
                "evidence": f"Homepage HTML at {final_url} lacks <meta name='description'>.",
                "recommendation": "Add a relevant, unique meta description (120–155 characters) describing core services.",
                "source_url": final_url,
            }
        )

    if len(h1_tags) == 0:
        findings.append(
            {
                "category": "seo",
                "code": "MISSING_H1",
                "title": "Missing H1 heading",
                "severity": "Medium",
                "description": "No primary <h1> heading was found on the homepage.",
                "evidence": f"0 <h1> elements found in HTML of {final_url}.",
                "recommendation": "Add a clear <h1> heading describing the primary business offering.",
                "source_url": final_url,
            }
        )

    if not has_mobile_viewport:
        findings.append(
            {
                "category": "seo",
                "code": "MISSING_MOBILE_VIEWPORT",
                "title": "Missing mobile viewport meta tag",
                "severity": "High",
                "description": "The page lacks <meta name='viewport'>, which often causes poor mobile layout scaling.",
                "evidence": f"No viewport meta tag detected in {final_url} <head>.",
                "recommendation": "Add <meta name='viewport' content='width=device-width, initial-scale=1'> and verify responsive CSS.",
                "source_url": final_url,
            }
        )

    if not has_contact_page and not phones and not emails:
        findings.append(
            {
                "category": "seo",
                "code": "MISSING_CONTACT_SIGNALS",
                "title": "No clear contact page or public contact details on homepage",
                "severity": "Medium",
                "description": "Neither a dedicated Contact link nor clickable phone/email details were detected on the homepage.",
                "evidence": f"Checked {len(internal_links)} internal links and visible homepage text on {final_url}.",
                "recommendation": "Add a dedicated /contact page and display visible phone/email contact options.",
                "source_url": final_url,
            }
        )

    if broken_links:
        findings.append(
            {
                "category": "seo",
                "code": "BROKEN_INTERNAL_LINKS",
                "title": "Broken internal links detected",
                "severity": "Medium",
                "description": f"{len(broken_links)} sampled internal link(s) returned an error or unreachable status.",
                "evidence": f"Broken sample URL(s): {', '.join(broken_links[:3])}",
                "recommendation": "Fix or remove broken internal URLs and add redirects where pages moved.",
                "source_url": final_url,
            }
        )

    if images_total > 0 and images_missing_alt > 0:
        findings.append(
            {
                "category": "seo",
                "code": "IMAGES_MISSING_ALT",
                "title": "Images missing alt attributes",
                "severity": "Low",
                "description": f"{images_missing_alt} of {images_total} images on the homepage lack descriptive alt text.",
                "evidence": f"{images_missing_alt}/{images_total} <img> elements missing non-empty alt attribute on {final_url}.",
                "recommendation": "Add concise, descriptive alt attributes to meaningful images for accessibility and image search.",
                "source_url": final_url,
            }
        )

    if not has_sitemap_xml:
        findings.append(
            {
                "category": "seo",
                "code": "MISSING_SITEMAP",
                "title": "No sitemap.xml found at site root",
                "severity": "Low",
                "description": "A standard /sitemap.xml file was not found.",
                "evidence": f"Checked {base_root}/sitemap.xml and received non-2xx status.",
                "recommendation": "Publish an XML sitemap at /sitemap.xml and reference it in robots.txt.",
                "source_url": f"{base_root}/sitemap.xml",
            }
        )

    if response_time_ms is not None and response_time_ms > 2500:
        findings.append(
            {
                "category": "performance",
                "code": "SLOW_RESPONSE_TIME",
                "title": "Slow initial server response time",
                "severity": "Medium",
                "description": "Homepage response took longer than 2.5 seconds during inspection.",
                "evidence": f"Measured response_time_ms={response_time_ms} ms for {final_url}.",
                "recommendation": "Enable page caching, compress assets (Gzip/Brotli), and optimize server/CDN response latency.",
                "source_url": final_url,
            }
        )

    seo_data = {
        "page_title": page_title,
        "meta_description": meta_description,
        "h1_heading": h1_heading,
        "h1_count": len(h1_tags),
        "h2_headings": h2_tags,
        "canonical_url": canonical_url,
        "has_robots_txt": has_robots_txt,
        "has_sitemap_xml": has_sitemap_xml,
        "has_mobile_viewport": has_mobile_viewport,
        "images_total": images_total,
        "images_missing_alt": images_missing_alt,
        "internal_links_count": len(internal_links),
        "broken_links_count": len(broken_links),
        "broken_links_sample": broken_links,
        "has_contact_page": has_contact_page,
        "has_about_page": has_about_page,
        "has_services_page": has_services_page,
        "extracted_emails": sorted(emails)[:10],
        "extracted_phones": sorted(phones)[:10],
        "social_links": sorted(social_links)[:10],
        "word_count": word_count,
        "html_size_bytes": html_size_bytes,
        "pagespeed_score": pagespeed_score,
        "lighthouse_report": lighthouse_report,
        "observed_established_year": observed_established_year,
    }
    return seo_data, findings
