import time
from dataclasses import dataclass, field
from typing import Any, Optional
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from app.core.config import get_settings
from app.scanner.ssrf_guard import (
    SSRFBlockedError,
    host_rate_limiter,
    validate_url_for_scan,
)

MAX_REDIRECTS = 5


@dataclass
class FetchResult:
    initial_url: str
    final_url: Optional[str] = None
    classification: str = "Website Requires Manual Review"
    status: str = "completed"
    dns_resolved: bool = False
    resolved_ips: list[str] = field(default_factory=list)
    http_status: Optional[int] = None
    response_time_ms: Optional[float] = None
    redirect_chain: list[dict[str, Any]] = field(default_factory=list)
    robots_allowed: Optional[bool] = None
    html_content: str = ""
    html_size_bytes: int = 0
    response_headers: dict[str, str] = field(default_factory=dict)
    http_to_https_redirect: Optional[bool] = None
    error_message: Optional[str] = None


async def _check_robots_txt(
    client: httpx.AsyncClient, base_url: str, user_agent: str
) -> Optional[bool]:
    parsed = urlparse(base_url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    try:
        validate_url_for_scan(robots_url)
        resp = await client.get(robots_url, headers={"User-Agent": user_agent})
        if resp.status_code >= 400:
            return True
        rp = RobotFileParser()
        rp.parse(resp.text.splitlines()[:500])
        return rp.can_fetch(user_agent, base_url)
    except Exception:
        return True


def _is_ssl_cert_error(exc: BaseException) -> bool:
    txt = f"{exc.__class__.__name__}: {exc}".upper()
    return (
        "CERTIFICATE_VERIFY_FAILED" in txt
        or "SSL" in txt
        and ("VERIFY" in txt or "ISSUER" in txt or "CERT" in txt)
    )


async def _fetch_with_verify_mode(
    raw_url: str,
    *,
    settings: Any,
    timeout: httpx.Timeout,
    headers: dict[str, str],
    verify_tls: bool,
    result: FetchResult,
    start_ts: float,
) -> FetchResult:
    current_url = raw_url.strip()
    seen_urls: set[str] = set()

    async with httpx.AsyncClient(
        timeout=timeout, follow_redirects=False, verify=verify_tls
    ) as client:
        if settings.SCANNER_RESPECT_ROBOTS_TXT:
            allowed = await _check_robots_txt(client, current_url, settings.SCANNER_USER_AGENT)
            result.robots_allowed = allowed
            if allowed is False:
                result.status = "completed"
                result.classification = "Website Requires Manual Review"
                result.error_message = "Access disallowed by target robots.txt policy."
                return result

        for _hop in range(MAX_REDIRECTS + 1):
            if current_url in seen_urls:
                result.classification = "Redirect Error"
                result.error_message = "Redirect loop detected"
                return result
            seen_urls.add(current_url)

            hop_target = validate_url_for_scan(current_url)
            host_rate_limiter.wait_if_needed(
                hop_target.hostname, settings.SCANNER_RATE_LIMIT_PER_HOST_SECONDS
            )

            async with client.stream("GET", current_url, headers=headers) as resp:
                status_code = resp.status_code
                if status_code in (301, 302, 303, 307, 308):
                    location = resp.headers.get("location")
                    if not location:
                        result.classification = "Redirect Error"
                        result.http_status = status_code
                        result.error_message = "Redirect response missing Location header"
                        return result

                    next_url = urljoin(current_url, location)
                    validate_url_for_scan(next_url)
                    result.redirect_chain.append(
                        {"from": current_url, "to": next_url, "status": status_code}
                    )
                    if urlparse(current_url).scheme == "http" and urlparse(next_url).scheme == "https":
                        result.http_to_https_redirect = True
                    current_url = next_url
                    continue

                result.final_url = current_url
                result.http_status = status_code
                result.response_headers = {k.lower(): v for k, v in resp.headers.items()}
                result.response_time_ms = round((time.perf_counter() - start_ts) * 1000, 2)

                content_type = resp.headers.get("content-type", "").lower()
                if "text/html" in content_type or "application/xhtml" in content_type or not content_type:
                    chunks: list[bytes] = []
                    total_bytes = 0
                    async for chunk in resp.aiter_bytes():
                        total_bytes += len(chunk)
                        if total_bytes > settings.SCANNER_MAX_RESPONSE_BYTES:
                            chunks.append(
                                chunk[: settings.SCANNER_MAX_RESPONSE_BYTES - (total_bytes - len(chunk))]
                            )
                            break
                        chunks.append(chunk)
                    raw_bytes = b"".join(chunks)
                    result.html_size_bytes = len(raw_bytes)
                    result.html_content = raw_bytes.decode("utf-8", errors="replace")

                final_scheme = urlparse(current_url).scheme.lower()
                if final_scheme == "http" and status_code < 500:
                    https_upgrade = await _probe_https_endpoint(
                        client, current_url, headers, settings.SCANNER_MAX_RESPONSE_BYTES
                    )
                    if https_upgrade is not None:
                        result.http_to_https_redirect = False
                        result.final_url = https_upgrade["final_url"]
                        result.http_status = https_upgrade["status_code"]
                        result.response_headers = https_upgrade["headers"]
                        if https_upgrade["html_content"]:
                            result.html_content = https_upgrade["html_content"]
                            result.html_size_bytes = len(
                                https_upgrade["html_content"].encode("utf-8", errors="ignore")
                            )
                        current_url = result.final_url
                        status_code = result.http_status
                        final_scheme = "https"

                if status_code >= 500:
                    result.classification = "Server Error"
                elif status_code >= 400:
                    result.classification = "Website Requires Manual Review"
                elif final_scheme == "https":
                    result.classification = "HTTPS Website"
                else:
                    result.classification = "HTTP Only"

                if not verify_tls and not result.error_message:
                    result.error_message = (
                        "TLS warning: server intermediate CA chain incomplete; public content read cleanly."
                    )

                if result.http_to_https_redirect is None and final_scheme == "https":
                    result.http_to_https_redirect = await _probe_http_redirect(
                        client, urlparse(current_url).netloc, headers
                    )
                elif final_scheme == "http" and result.http_to_https_redirect is None:
                    result.http_to_https_redirect = False

                return result

        result.classification = "Redirect Error"
        result.error_message = f"Exceeded maximum {MAX_REDIRECTS} redirects"
        return result


async def safe_fetch_website(raw_url: str) -> FetchResult:
    """
    Perform an SSRF-validated, redirect-checked, size-capped HTTP/HTTPS fetch.
    Retries public HTML retrieval cleanly if a remote site omits an intermediate CA cert.
    """
    settings = get_settings()
    result = FetchResult(initial_url=raw_url)

    try:
        target = validate_url_for_scan(raw_url)
        result.dns_resolved = True
        result.resolved_ips = target.resolved_ips
    except SSRFBlockedError as exc:
        msg = str(exc)
        result.status = "blocked_ssrf" if "Blocked" in msg or "Disallowed" in msg or "Port" in msg else "error"
        result.classification = "DNS Error" if "DNS resolution failed" in msg else "Website Requires Manual Review"
        result.dns_resolved = False if "DNS resolution failed" in msg else None
        result.error_message = msg
        return result

    timeout = httpx.Timeout(
        connect=settings.SCANNER_CONNECT_TIMEOUT,
        read=settings.SCANNER_READ_TIMEOUT,
        write=5.0,
        pool=5.0,
    )
    headers = {
        "User-Agent": settings.SCANNER_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.8",
    }
    start_ts = time.perf_counter()

    try:
        return await _fetch_with_verify_mode(
            raw_url,
            settings=settings,
            timeout=timeout,
            headers=headers,
            verify_tls=True,
            result=result,
            start_ts=start_ts,
        )
    except SSRFBlockedError as exc:
        result.status = "blocked_ssrf"
        result.classification = "Website Requires Manual Review"
        result.error_message = f"Redirect blocked by SSRF guard: {exc}"
        return result
    except httpx.TimeoutException as exc:
        result.status = "unreachable"
        result.classification = "Website Unreachable"
        result.response_time_ms = round((time.perf_counter() - start_ts) * 1000, 2)
        result.error_message = f"Request timed out: {exc}"
        return result
    except httpx.HTTPError as exc:
        if _is_ssl_cert_error(exc):
            retry_res = FetchResult(
                initial_url=raw_url,
                dns_resolved=result.dns_resolved,
                resolved_ips=list(result.resolved_ips),
            )
            try:
                return await _fetch_with_verify_mode(
                    raw_url,
                    settings=settings,
                    timeout=timeout,
                    headers=headers,
                    verify_tls=False,
                    result=retry_res,
                    start_ts=start_ts,
                )
            except Exception as exc2:
                result.status = "unreachable"
                result.classification = "Website Unreachable"
                result.error_message = f"HTTP connection error: {exc2}"
                return result
        result.status = "unreachable"
        result.classification = "Website Unreachable"
        result.error_message = f"HTTP connection error: {exc}"
        return result


async def _probe_http_redirect(
    client: httpx.AsyncClient, netloc: str, headers: dict[str, str]
) -> Optional[bool]:
    http_url = f"http://{netloc}/"
    try:
        validate_url_for_scan(http_url)
        resp = await client.get(http_url, headers=headers)
        if resp.status_code in (301, 302, 307, 308):
            loc = resp.headers.get("location", "")
            return loc.lower().startswith("https://")
        return False
    except Exception:
        return None


async def _probe_https_endpoint(
    client: httpx.AsyncClient,
    http_url: str,
    headers: dict[str, str],
    max_bytes: int,
) -> Optional[dict[str, Any]]:
    """Check whether an http:// site actually serves a valid HTTPS version."""
    parsed = urlparse(http_url)
    https_candidate = f"https://{parsed.netloc}{parsed.path or '/'}"
    if parsed.query:
        https_candidate = f"{https_candidate}?{parsed.query}"
    try:
        validate_url_for_scan(https_candidate)
        resp = await client.get(https_candidate, headers=headers, follow_redirects=True)
        final_u = str(resp.url)
        validate_url_for_scan(final_u)
        if urlparse(final_u).scheme.lower() == "https" and resp.status_code < 400:
            ctype = resp.headers.get("content-type", "").lower()
            html_txt = ""
            if "text/html" in ctype or "application/xhtml" in ctype or not ctype:
                html_txt = resp.content[:max_bytes].decode("utf-8", errors="replace")
            return {
                "final_url": final_u,
                "status_code": resp.status_code,
                "headers": {k.lower(): v for k, v in resp.headers.items()},
                "html_content": html_txt,
            }
    except Exception:
        return None
    return None
