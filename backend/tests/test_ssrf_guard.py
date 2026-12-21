import socket

import pytest

from app.scanner.ssrf_guard import (
    SSRFBlockedError,
    is_ip_public_and_safe,
    validate_url_for_scan,
)


def _mock_public_dns(hostname, port, type=0):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]


def _mock_private_dns(hostname, port, type=0):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", port))]


def _mock_metadata_dns(hostname, port, type=0):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", port))]


@pytest.mark.parametrize(
    "ip_str,expected",
    [
        ("93.184.216.34", True),
        ("8.8.8.8", True),
        ("127.0.0.1", False),
        ("10.0.0.1", False),
        ("172.16.0.1", False),
        ("192.168.1.10", False),
        ("169.254.169.254", False),
        ("100.64.0.1", False),
        ("0.0.0.0", False),
        ("::1", False),
        ("fe80::1", False),
        ("::ffff:127.0.0.1", False),
        ("64:ff9b::6798:4fc7", True),  # NAT64 wrapping public IPv4 103.152.79.199
        ("64:ff9b::7f00:1", False),    # NAT64 wrapping loopback 127.0.0.1
        ("64:ff9b::a9fe:a9fe", False), # NAT64 wrapping metadata 169.254.169.254
    ],
)
def test_ip_public_classification(ip_str: str, expected: bool) -> None:
    assert is_ip_public_and_safe(ip_str) is expected


@pytest.mark.parametrize(
    "bad_url",
    [
        "file:///etc/passwd",
        "ftp://example.com/resource",
        "gopher://127.0.0.1:6379/_INFO",
        "http://localhost/admin",
        "https://sub.localhost/test",
        "http://127.0.0.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://192.168.1.1/",
        "http://metadata.google.internal/",
        "https://user:pass@example.com/",
        "https://example.com:8443/api",
        "http://example.com:22/",
    ],
)
def test_ssrf_blocks_disallowed_targets(bad_url: str) -> None:
    with pytest.raises(SSRFBlockedError):
        validate_url_for_scan(bad_url, resolver=_mock_public_dns)


def test_ssrf_blocks_dns_resolving_to_private_ip() -> None:
    with pytest.raises(SSRFBlockedError, match="non-public IP"):
        validate_url_for_scan("https://rebind.example.com", resolver=_mock_private_dns)


def test_ssrf_blocks_dns_resolving_to_cloud_metadata() -> None:
    with pytest.raises(SSRFBlockedError, match="non-public IP"):
        validate_url_for_scan("https://meta.example.com", resolver=_mock_metadata_dns)


def test_ssrf_allows_valid_public_https_and_http() -> None:
    target = validate_url_for_scan("https://example.com/contact", resolver=_mock_public_dns)
    assert target.hostname == "example.com"
    assert target.port == 443
    assert target.resolved_ips == ["93.184.216.34"]
