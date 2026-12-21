from typing import Any, Optional

from app.discovery.normalizer import (
    normalize_address,
    normalize_business_name,
    normalize_phone,
    normalize_url_and_domain,
)
from app.models.business import Business, BusinessSource


def compare_business_identity(
    business: Business,
    sources: list[BusinessSource],
    website_extracted_emails: Optional[list[str]] = None,
    website_extracted_phones: Optional[list[str]] = None,
) -> dict[str, Any]:
    """
    Compare business attributes across permitted sources and website extraction.
    Always shows source name and timestamp for each value; never auto-overwrites verified data.
    """
    fields = ["name", "address", "phone", "email", "website", "category"]
    comparisons: dict[str, list[dict[str, Any]]] = {f: [] for f in fields}

    for src in sources:
        ts = src.fetched_at.isoformat() if src.fetched_at else None
        if src.observed_name:
            comparisons["name"].append(
                {"value": src.observed_name, "source": src.source_name, "timestamp": ts, "verified": src.is_verified_source}
            )
        if src.observed_address:
            comparisons["address"].append(
                {"value": src.observed_address, "source": src.source_name, "timestamp": ts, "verified": src.is_verified_source}
            )
        if src.observed_phone:
            comparisons["phone"].append(
                {"value": src.observed_phone, "source": src.source_name, "timestamp": ts, "verified": src.is_verified_source}
            )
        if src.observed_email:
            comparisons["email"].append(
                {"value": src.observed_email, "source": src.source_name, "timestamp": ts, "verified": src.is_verified_source}
            )
        if src.observed_website:
            comparisons["website"].append(
                {"value": src.observed_website, "source": src.source_name, "timestamp": ts, "verified": src.is_verified_source}
            )
        if src.observed_category:
            comparisons["category"].append(
                {"value": src.observed_category, "source": src.source_name, "timestamp": ts, "verified": src.is_verified_source}
            )

    for em in website_extracted_emails or []:
        comparisons["email"].append(
            {"value": em, "source": "Website HTML Extraction", "timestamp": None, "verified": False}
        )
    for ph in website_extracted_phones or []:
        comparisons["phone"].append(
            {"value": ph, "source": "Website HTML Extraction", "timestamp": None, "verified": False}
        )

    conflicts: list[dict[str, Any]] = []

    distinct_names = {normalize_business_name(x["value"]) for x in comparisons["name"] if x["value"]}
    if len(distinct_names) > 1:
        conflicts.append(
            {
                "field": "name",
                "issue": "Inconsistent business names across sources",
                "values": comparisons["name"],
            }
        )

    distinct_phones = {normalize_phone(x["value"]) for x in comparisons["phone"] if normalize_phone(x["value"])}
    if len(distinct_phones) > 1:
        conflicts.append(
            {
                "field": "phone",
                "issue": "Different telephone numbers reported across sources",
                "values": comparisons["phone"],
            }
        )

    distinct_emails = {x["value"].strip().lower() for x in comparisons["email"] if x["value"]}
    if len(distinct_emails) > 1:
        conflicts.append(
            {
                "field": "email",
                "issue": "Multiple or conflicting email addresses observed",
                "values": comparisons["email"],
            }
        )

    distinct_domains = {
        normalize_url_and_domain(x["value"])[1]
        for x in comparisons["website"]
        if normalize_url_and_domain(x["value"])[1]
    }
    if len(distinct_domains) > 1:
        conflicts.append(
            {
                "field": "website",
                "issue": "Conflicting website domains observed across sources",
                "values": comparisons["website"],
            }
        )

    distinct_addrs = {normalize_address(x["value"])[:25] for x in comparisons["address"] if normalize_address(x["value"])}
    if len(distinct_addrs) > 1:
        conflicts.append(
            {
                "field": "address",
                "issue": "Conflicting address records across sources",
                "values": comparisons["address"],
            }
        )

    missing_fields: list[str] = []
    if not business.primary_phone and not comparisons["phone"]:
        missing_fields.append("phone")
    if not business.primary_email and not comparisons["email"]:
        missing_fields.append("email")
    if not business.website_url and not comparisons["website"]:
        missing_fields.append("website")
    if not business.address and not comparisons["address"]:
        missing_fields.append("address")

    return {
        "business_id": business.id,
        "verification_status": business.verification_status,
        "comparisons": comparisons,
        "conflicts": conflicts,
        "missing_fields": missing_fields,
        "has_conflicts": len(conflicts) > 0,
    }
