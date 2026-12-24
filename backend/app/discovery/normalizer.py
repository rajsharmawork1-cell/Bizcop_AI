import re
from typing import Optional
from urllib.parse import urlparse

_LEGAL_SUFFIXES = {
    "pvt",
    "ltd",
    "private",
    "limited",
    "llp",
    "inc",
    "corp",
    "co",
    "llc",
    "services",
    "service",
    "solutions",
    "enterprises",
}


def normalize_business_name(name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\s]", " ", (name or "").lower())
    tokens = [t for t in cleaned.split() if t and t not in _LEGAL_SUFFIXES]
    if not tokens:
        tokens = [t for t in cleaned.split() if t]
    return " ".join(tokens)


def normalize_phone(phone: Optional[str]) -> str:
    if not phone:
        return ""
    digits = re.sub(r"\D", "", phone)
    if len(digits) > 10:
        return digits[-10:]
    return digits


def format_phone_for_country(phone: Optional[str], country: Optional[str]) -> str:
    """Add the selected country's dialing prefix and preserve a flag-ready international number."""
    if not phone:
        return ""
    raw = phone.strip()
    digits = re.sub(r"\D", "", raw)
    country_key = (country or "").strip().lower()
    country_codes = {
        "india": ("+91", "91"),
        "united kingdom": ("+44", "44"),
        "uk": ("+44", "44"),
        "great britain": ("+44", "44"),
        "united states": ("+1", "1"),
        "usa": ("+1", "1"),
        "us": ("+1", "1"),
    }
    if not digits:
        return raw
    prefix, code = country_codes.get(country_key, ("", ""))
    if raw.startswith("+"):
        return raw
    if code and digits.startswith(code):
        return f"{prefix} {digits[len(code):]}"
    if prefix:
        if country_key in ("india", "ind"):
            return f"{prefix} {digits[-10:]}"
        if country_key in ("united kingdom", "uk", "great britain"):
            return f"{prefix} {digits[-10:]}"
        if country_key in ("united states", "usa", "us"):
            return f"{prefix} {digits[-10:]}"
    return raw


def normalize_url_and_domain(url: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    if not url:
        return None, None
    raw = url.strip()
    if not raw:
        return None, None
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", raw):
        raw = f"https://{raw}"
    try:
        parsed = urlparse(raw)
        host = (parsed.hostname or "").lower().strip(".")
        if host.startswith("www."):
            host = host[4:]
        if not host or "." not in host:
            return None, None
        scheme = parsed.scheme.lower()
        if scheme not in ("http", "https"):
            return None, None
        clean_url = f"{scheme}://{parsed.netloc}{parsed.path or ''}"
        if parsed.query:
            clean_url = f"{clean_url}?{parsed.query}"
        return clean_url, host
    except Exception:
        return None, None


def normalize_address(address: Optional[str]) -> str:
    if not address:
        return ""
    return re.sub(r"[^a-z0-9\s]", " ", address.lower()).strip()
