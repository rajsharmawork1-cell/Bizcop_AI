import ipaddress
import socket
import time
from dataclasses import dataclass
from threading import Lock
from typing import Iterable, Optional
from urllib.parse import urlparse

from app.core.config import get_settings


class SSRFBlockedError(ValueError):
    """Raised when a target URL or resolved IP violates SSRF safety rules."""


_BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "metadata.google.internal",
    "metadata",
}

_BLOCKED_SUFFIXES = (
    ".localhost",
    ".local",
    ".internal",
    ".arpa",
    ".home.arpa",
)


@dataclass
class ValidatedTarget:
    url: str
    scheme: str
    hostname: str
    port: int
    resolved_ips: list[str]


class HostRateLimiter:
    """Enforces a polite minimum interval between requests to the same hostname."""

    def __init__(self) -> None:
        self._last_hit: dict[str, float] = {}
        self._lock = Lock()

    def wait_if_needed(self, hostname: str, min_interval_seconds: float) -> None:
        if min_interval_seconds <= 0:
            return
        now = time.monotonic()
        with self._lock:
            prev = self._last_hit.get(hostname)
            if prev is not None:
                elapsed = now - prev
                if elapsed < min_interval_seconds:
                    time.sleep(min_interval_seconds - elapsed)
            self._last_hit[hostname] = time.monotonic()


host_rate_limiter = HostRateLimiter()


_NAT64_WKP = ipaddress.IPv6Network("64:ff9b::/96")


def is_ip_public_and_safe(ip_str: str) -> bool:
    """Return True only if ip_str is a globally routable public IP address."""
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return False

    # IPv4-mapped IPv6 addresses (e.g. ::ffff:127.0.0.1)
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        return is_ip_public_and_safe(str(ip_obj.ipv4_mapped))

    # RFC 6052 NAT64 synthesized IPv6 addresses (64:ff9b::/96): validate the embedded IPv4 address
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj in _NAT64_WKP:
        embedded_v4 = ipaddress.IPv4Address(ip_obj.packed[12:])
        return is_ip_public_and_safe(str(embedded_v4))

    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    ):
        return False

    # Extra explicit CGNAT 100.64.0.0/10 check for IPv4
    if isinstance(ip_obj, ipaddress.IPv4Address):
        cgnat = ipaddress.IPv4Network("100.64.0.0/10")
        if ip_obj in cgnat:
            return False

    return ip_obj.is_global


def resolve_and_validate_hostname(
    hostname: str,
    port: int,
    *,
    resolver=socket.getaddrinfo,
) -> list[str]:
    """Resolve DNS and verify EVERY returned IP is public and safe."""
    try:
        infos = resolver(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise SSRFBlockedError(f"DNS resolution failed for {hostname}: {exc}") from exc

    ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if not sockaddr:
            continue
        ip_str = sockaddr[0]
        # Strip IPv6 zone index if present
        if "%" in ip_str:
            ip_str = ip_str.split("%", 1)[0]
        if not is_ip_public_and_safe(ip_str):
            raise SSRFBlockedError(
                f"Blocked non-public IP address '{ip_str}' resolved for host '{hostname}'."
            )
        if ip_str not in ips:
            ips.append(ip_str)

    if not ips:
        raise SSRFBlockedError(f"No usable IP addresses resolved for host '{hostname}'.")
    return ips


def validate_url_for_scan(
    raw_url: str,
    *,
    allowed_ports: Optional[Iterable[int]] = None,
    resolver=socket.getaddrinfo,
) -> ValidatedTarget:
    """
    Validate scheme, hostname, port, and resolved DNS IP addresses before connecting.
    Must also be called on every redirect target before following a redirect.
    """
    if not raw_url or not isinstance(raw_url, str):
        raise SSRFBlockedError("Empty or invalid URL")

    url = raw_url.strip()
    if any(c.isspace() for c in url):
        raise SSRFBlockedError("URL contains whitespace")

    parsed = urlparse(url)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise SSRFBlockedError(f"Disallowed URL scheme '{scheme}'. Only http/https allowed.")

    if parsed.username or parsed.password:
        raise SSRFBlockedError("URLs containing embedded credentials are not allowed.")

    hostname = (parsed.hostname or "").lower().strip(".")
    if not hostname:
        raise SSRFBlockedError("URL is missing a hostname.")

    if hostname in _BLOCKED_HOSTNAMES or any(hostname.endswith(sfx) for sfx in _BLOCKED_SUFFIXES):
        raise SSRFBlockedError(f"Blocked internal/reserved hostname '{hostname}'.")

    # If hostname is a literal IP address, verify it immediately
    literal_ip = None
    try:
        literal_ip = ipaddress.ip_address(hostname)
    except ValueError:
        literal_ip = None

    if literal_ip is not None and not is_ip_public_and_safe(str(literal_ip)):
        raise SSRFBlockedError(f"Blocked non-public literal IP '{hostname}'.")

    port = parsed.port or (443 if scheme == "https" else 80)
    ports_ok = set(allowed_ports) if allowed_ports is not None else get_settings().allowed_ports_set
    if port not in ports_ok:
        raise SSRFBlockedError(
            f"Port {port} is not in allowed scanner ports {sorted(ports_ok)}."
        )

    resolved_ips = resolve_and_validate_hostname(hostname, port, resolver=resolver)
    return ValidatedTarget(
        url=url,
        scheme=scheme,
        hostname=hostname,
        port=port,
        resolved_ips=resolved_ips,
    )
