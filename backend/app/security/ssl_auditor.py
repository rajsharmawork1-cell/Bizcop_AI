import asyncio
import socket
import ssl
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urlparse

from app.scanner.ssrf_guard import SSRFBlockedError, validate_url_for_scan

SECURITY_HEADERS = [
    "strict-transport-security",
    "content-security-policy",
    "x-frame-options",
    "x-content-type-options",
    "referrer-policy",
    "permissions-policy",
]


def _inspect_tls_sync(hostname: str, port: int = 443, timeout: float = 5.0) -> dict[str, Any]:
    ctx = ssl.create_default_context()
    info: dict[str, Any] = {
        "certificate_valid": False,
        "hostname_match": False,
        "issuer": None,
        "subject": None,
        "expires_at": None,
        "days_until_expiry": None,
        "tls_version": None,
        "verification_error": None,
    }
    try:
        with socket.create_connection((hostname, port), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=hostname) as ssock:
                cert = ssock.getpeercert()
                info["tls_version"] = ssock.version()
                info["certificate_valid"] = True
                info["hostname_match"] = True
                if cert:
                    issuer_tuples = cert.get("issuer", ())
                    subject_tuples = cert.get("subject", ())
                    info["issuer"] = ", ".join(
                        f"{k}={v}" for rdn in issuer_tuples for (k, v) in rdn
                    )
                    info["subject"] = ", ".join(
                        f"{k}={v}" for rdn in subject_tuples for (k, v) in rdn
                    )
                    not_after = cert.get("notAfter")
                    if not_after:
                        exp_dt = datetime.strptime(
                            not_after, "%b %d %H:%M:%S %Y %Z"
                        ).replace(tzinfo=timezone.utc)
                        info["expires_at"] = exp_dt
                        info["days_until_expiry"] = (exp_dt - datetime.now(timezone.utc)).days
    except ssl.SSLCertVerificationError as exc:
        info["verification_error"] = f"Certificate verification failed: {exc.verify_message}"
        info["certificate_valid"] = False
        info["hostname_match"] = "hostname" not in str(exc).lower()
    except Exception as exc:
        info["verification_error"] = f"TLS connection failed: {exc}"
    return info


async def audit_ssl_and_headers(
    final_url: Optional[str],
    response_headers: dict[str, str],
    http_to_https_redirect: Optional[bool],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """
    Inspect TLS certificate status and security headers for an SSRF-validated URL.
    Returns (ssl_audit_data, findings_list).
    """
    findings: list[dict[str, Any]] = []
    headers_lower = {k.lower(): v for k, v in (response_headers or {}).items()}
    header_presence = {h: (headers_lower.get(h) is not None) for h in SECURITY_HEADERS}
    header_values = {h: headers_lower.get(h) for h in SECURITY_HEADERS if headers_lower.get(h)}

    if not final_url:
        return {
            "has_https": False,
            "certificate_valid": False,
            "hostname_match": False,
            "http_to_https_redirect": http_to_https_redirect,
            "security_headers": {"present": header_presence, "values": header_values},
            "verification_error": "No reachable URL to inspect TLS",
        }, findings

    parsed = urlparse(final_url)
    has_https = parsed.scheme.lower() == "https"
    hostname = parsed.hostname or ""
    port = parsed.port or (443 if has_https else 80)

    if not has_https:
        findings.append(
            {
                "category": "security",
                "code": "NO_HTTPS",
                "title": "Website operates over unencrypted HTTP",
                "severity": "High",
                "description": "The website served content over HTTP instead of HTTPS, leaving visitor traffic unencrypted.",
                "evidence": f"Final URL scheme is HTTP ({final_url})",
                "recommendation": "Install a valid TLS/SSL certificate and enforce HTTPS across all pages.",
                "source_url": final_url,
            }
        )
        return {
            "has_https": False,
            "certificate_valid": False,
            "hostname_match": False,
            "http_to_https_redirect": False,
            "security_headers": {"present": header_presence, "values": header_values},
            "verification_error": "Website does not use HTTPS",
        }, findings

    try:
        validate_url_for_scan(final_url)
    except SSRFBlockedError as exc:
        return {
            "has_https": True,
            "certificate_valid": False,
            "hostname_match": False,
            "http_to_https_redirect": http_to_https_redirect,
            "security_headers": {"present": header_presence, "values": header_values},
            "verification_error": str(exc),
        }, findings

    tls_info = await asyncio.to_thread(_inspect_tls_sync, hostname, port)

    if not tls_info["certificate_valid"]:
        findings.append(
            {
                "category": "security",
                "code": "INVALID_TLS_CERT",
                "title": "Invalid or untrusted TLS/SSL certificate",
                "severity": "Critical",
                "description": "TLS certificate validation failed during handshake.",
                "evidence": tls_info.get("verification_error") or f"TLS verification failed for {hostname}",
                "recommendation": "Renew or replace the TLS certificate with a valid certificate matching the domain name and full intermediate chain.",
                "source_url": final_url,
            }
        )
    else:
        days_left = tls_info.get("days_until_expiry")
        if days_left is not None and days_left <= 0:
            findings.append(
                {
                    "category": "security",
                    "code": "EXPIRED_TLS_CERT",
                    "title": "TLS/SSL certificate has expired",
                    "severity": "Critical",
                    "description": "The site's TLS certificate expiration date has passed.",
                    "evidence": f"Expired {abs(days_left)} days ago ({tls_info.get('expires_at')})",
                    "recommendation": "Renew the TLS certificate immediately and configure automated renewal.",
                    "source_url": final_url,
                }
            )
        elif days_left is not None and days_left <= 21:
            findings.append(
                {
                    "category": "security",
                    "code": "EXPIRING_TLS_CERT",
                    "title": "TLS/SSL certificate expiring soon",
                    "severity": "Medium",
                    "description": "The TLS certificate will expire within 21 days.",
                    "evidence": f"Certificate expires in {days_left} days ({tls_info.get('expires_at')})",
                    "recommendation": "Schedule certificate renewal or verify ACME/Certbot auto-renewal.",
                    "source_url": final_url,
                }
            )

    if http_to_https_redirect is False:
        findings.append(
            {
                "category": "security",
                "code": "NO_HTTP_TO_HTTPS_REDIRECT",
                "title": "HTTP does not redirect to HTTPS",
                "severity": "Medium",
                "description": "Requests over plain HTTP did not automatically redirect to HTTPS.",
                "evidence": f"GET http://{parsed.netloc}/ did not return a 301/302/307/308 redirect to https://",
                "recommendation": "Configure a permanent 301 redirect from HTTP (port 80) to HTTPS (port 443).",
                "source_url": f"http://{parsed.netloc}/",
            }
        )

    missing_headers = [h for h, ok in header_presence.items() if not ok]
    if len(missing_headers) >= 4:
        findings.append(
            {
                "category": "security",
                "code": "MISSING_SECURITY_HEADERS",
                "title": "Common HTTP security headers are missing",
                "severity": "Low",
                "description": "Several standard browser security headers were not observed in the HTTP response.",
                "evidence": f"Missing headers on {final_url}: {', '.join(missing_headers)}",
                "recommendation": "Add Strict-Transport-Security, X-Content-Type-Options, X-Frame-Options, Referrer-Policy, and a Content-Security-Policy where compatible.",
                "source_url": final_url,
            }
        )

    # Note: Even when certificate is valid, never claim complete security.
    return {
        "has_https": True,
        "certificate_valid": tls_info["certificate_valid"],
        "issuer": tls_info["issuer"],
        "subject": tls_info["subject"],
        "expires_at": tls_info["expires_at"],
        "days_until_expiry": tls_info["days_until_expiry"],
        "hostname_match": tls_info["hostname_match"],
        "http_to_https_redirect": http_to_https_redirect,
        "tls_version": tls_info["tls_version"],
        "security_headers": {"present": header_presence, "values": header_values},
        "verification_error": tls_info["verification_error"],
    }, findings
