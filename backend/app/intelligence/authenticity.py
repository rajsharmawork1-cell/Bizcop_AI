import re
from typing import Optional

_SPAM_NAME_KEYWORDS = (
    "best",
    "top #1",
    "no.1",
    "number 1",
    "near me",
    "cheapest",
    "24x7",
    "call now",
    "free quote",
)


def evaluate_listing_authenticity(
    *,
    name: str,
    address: Optional[str],
    phone: Optional[str],
    website_url: Optional[str],
    google_rating: Optional[float] = None,
    google_review_count: Optional[int] = None,
    business_status: str = "OPERATIONAL",
    website_reachable: Optional[bool] = None,
    has_identity_conflict: bool = False,
) -> tuple[str, list[str]]:
    """
    Evaluate observable signals to flag potentially fake, spammy, or unverified map listings.
    Never claims a business is definitively fraudulent without proof; flags observable anomalies
    so sales teams can filter or verify them before outreach.

    Returns (authenticity_status, list_of_reasons):
      - "suspicious_review": 2+ risk signals or major spam/status warning
      - "verified_signals": strong real-world signals (reachable website or verified reviews + phone)
      - "unverified": neutral / limited signals
    """
    signals: list[str] = []
    lower_name = (name or "").lower()

    if business_status in ("CLOSED_TEMPORARILY", "CLOSED_PERMANENTLY"):
        signals.append(f"Google Business status is {business_status}")

    # Keyword-stuffed / spammy GBP name heuristic (common in fake map pins)
    kw_hits = [kw for kw in _SPAM_NAME_KEYWORDS if kw in lower_name]
    if len(kw_hits) >= 2 or len(name or "") > 75 or (name or "").count("|") >= 2:
        signals.append("Name shows keyword stuffing / promotional spam patterns")

    if not phone and not website_url:
        signals.append("Missing both public phone number and website URL")

    if not address or len(address.strip()) < 10:
        signals.append("Incomplete or missing street address")

    if google_review_count is not None and google_review_count == 0:
        signals.append("0 Google reviews recorded (new or unverified map listing)")

    if google_rating is not None and google_review_count is not None and google_review_count < 3 and google_rating == 5.0:
        signals.append("Very few reviews (<3) with 5.0 rating")

    if website_url and website_reachable is False:
        signals.append("Listed website URL failed reachability check")

    if has_identity_conflict:
        signals.append("Contact/identity details conflict across sources")

    if len(signals) >= 2 or business_status in ("CLOSED_TEMPORARILY", "CLOSED_PERMANENTLY"):
        return "suspicious_review", signals

    if (
        (google_review_count is not None and google_review_count >= 5)
        or (website_reachable is True and bool(phone))
    ):
        return "verified_signals", signals

    return "unverified", signals


def extract_established_year_from_text(text: str) -> Optional[int]:
    """
    Extract an observed founding/established year (e.g. 'Since 2004', 'Est. 1998', 'Established in 2012')
    from verified website HTML text. Returns None if not explicitly stated.
    """
    if not text:
        return None
    pattern = re.compile(
        r"\b(?:since|est\.?|established(?:\s+in)?|founded(?:\s+in)?|serving(?:\s+[a-z\s]{1,25})?\s+since)\s*[:\-]?\s*((?:19|20)\d{2})\b",
        re.IGNORECASE,
    )
    matches = pattern.findall(text[:25000])
    for m in matches:
        try:
            yr = int(m)
            if 1850 <= yr <= 2026:
                return yr
        except ValueError:
            continue
    return None
