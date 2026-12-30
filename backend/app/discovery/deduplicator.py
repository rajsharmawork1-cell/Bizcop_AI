from difflib import SequenceMatcher
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.discovery.normalizer import (
    format_phone_for_country,
    normalize_address,
    normalize_business_name,
    normalize_phone,
    normalize_url_and_domain,
)
from app.intelligence.authenticity import evaluate_listing_authenticity
from app.models.business import (
    Business,
    BusinessContact,
    BusinessSource,
    BusinessWebsite,
)

SHARED_PLATFORM_HOSTS = {
    "google.com",
    "g.page",
    "goo.gl",
    "sites.google.com",
    "business.site",
    "facebook.com",
    "fb.com",
    "instagram.com",
    "linkedin.com",
    "youtube.com",
    "youtu.be",
    "tiktok.com",
    "x.com",
    "twitter.com",
    "pinterest.com",
    "linktr.ee",
    "wa.me",
    "whatsapp.com",
    "justdial.com",
    "indiamart.com",
    "sulekha.com",
    "yelp.com",
    "grexa.site",
    "tiiny.site",
    "github.io",
    "wixsite.com",
    "blogspot.com",
    "wordpress.com",
    "pages.dev",
    "netlify.app",
    "vercel.app",
}


def _is_shared_host(domain: str) -> bool:
    d = domain.lower().strip(".")
    return any(d == host or d.endswith(f".{host}") for host in SHARED_PLATFORM_HOSTS)


def _is_duplicate_candidate(existing: Business, incoming: dict[str, Any]) -> bool:
    """
    Conservative duplicate matching:
    - Exact normalized custom domain match (never on shared hosts like google.com or social sites), OR
    - Exact normalized name + matching normalized phone, OR
    - High name similarity (>= 0.90) + matching city AND (matching phone or matching address prefix).
    Does NOT merge two businesses solely because they share a directory/Google/social domain.
    """
    inc_norm_name = normalize_business_name(incoming.get("name", ""))
    inc_clean_url, inc_domain = normalize_url_and_domain(incoming.get("website_url"))
    ex_clean_url, _ = normalize_url_and_domain(existing.website_url)

    if inc_domain and existing.normalized_domain and inc_domain == existing.normalized_domain:
        if _is_shared_host(inc_domain):
            if (
                inc_clean_url
                and ex_clean_url
                and inc_clean_url.rstrip("/") == ex_clean_url.rstrip("/")
                and inc_norm_name
                and inc_norm_name == existing.normalized_name
            ):
                return True
        else:
            if incoming.get("source_name") == "Manual Entry" and inc_norm_name and existing.normalized_name:
                name_sim = SequenceMatcher(None, inc_norm_name, existing.normalized_name).ratio()
                if (
                    name_sim >= 0.5
                    or inc_norm_name in existing.normalized_name
                    or existing.normalized_name in inc_norm_name
                ):
                    return True
            else:
                return True

    inc_phone = normalize_phone(incoming.get("primary_phone"))
    ex_phone = normalize_phone(existing.primary_phone)

    if inc_norm_name and existing.normalized_name == inc_norm_name:
        inc_city = (incoming.get("city") or "").strip().lower()
        ex_city = (existing.city or "").strip().lower()
        if inc_city and ex_city and inc_city == ex_city:
            inc_addr = normalize_address(incoming.get("address"))
            ex_addr = normalize_address(existing.address)
            if not inc_addr or not ex_addr:
                return True
        if inc_phone and ex_phone and inc_phone == ex_phone:
            return True
        if inc_city and ex_city and inc_city == ex_city:
            if not inc_addr or not ex_addr or inc_addr[:18] == ex_addr[:18]:
                return True

    if inc_norm_name and existing.normalized_name:
        sim = SequenceMatcher(None, inc_norm_name, existing.normalized_name).ratio()
        if sim >= 0.92 and inc_phone and ex_phone and inc_phone == ex_phone:
            return True

    return False


async def upsert_discovered_business(
    db: AsyncSession,
    *,
    organization_id: str,
    record: dict[str, Any],
    is_demo_data: bool = False,
) -> tuple[Business, bool]:
    """
    Insert a discovered/imported business or attach a new BusinessSource to an existing match.
    Never overwrites verified fields with unverified data.
    Returns (business, created_new).
    """
    record = dict(record)
    record["primary_phone"] = format_phone_for_country(
        record.get("primary_phone"),
        record.get("country"),
    ) or None
    name = (record.get("name") or "").strip()
    norm_name = normalize_business_name(name)
    clean_url, norm_domain = normalize_url_and_domain(record.get("website_url"))

    # Query potential matches in same organization
    candidates_res = await db.execute(
        select(Business).where(Business.organization_id == organization_id)
    )
    candidates = candidates_res.scalars().all()

    matched: Optional[Business] = None
    for cand in candidates:
        if _is_duplicate_candidate(cand, record):
            matched = cand
            break

    source_name = record.get("source_name") or "Unknown Source"

    if matched is not None:
        # Attach provenance record; preserve verified fields
        src = BusinessSource(
            business_id=matched.id,
            source_name=source_name,
            source_record_url=record.get("source_record_url"),
            external_id=record.get("external_id"),
            observed_name=name,
            observed_address=record.get("address"),
            observed_phone=record.get("primary_phone"),
            observed_email=record.get("primary_email"),
            observed_website=clean_url or record.get("website_url"),
            observed_category=record.get("category"),
            is_verified_source=False,
            raw_payload=record.get("raw_payload"),
        )
        db.add(src)

        if matched.verification_status != "verified":
            if not matched.primary_phone and record.get("primary_phone"):
                matched.primary_phone = record["primary_phone"]
            if not matched.primary_email and record.get("primary_email"):
                matched.primary_email = record["primary_email"]
            if not matched.address and record.get("address"):
                matched.address = record["address"]
            if not matched.website_url and clean_url:
                matched.website_url = clean_url
                matched.normalized_domain = norm_domain

        if record.get("primary_phone"):
            db.add(
                BusinessContact(
                    business_id=matched.id,
                    contact_type="phone",
                    value=record["primary_phone"],
                    source_name=source_name,
                    source_url=record.get("source_record_url"),
                    is_verified=False,
                )
            )
        if record.get("primary_email"):
            db.add(
                BusinessContact(
                    business_id=matched.id,
                    contact_type="email",
                    value=record["primary_email"],
                    source_name=source_name,
                    source_url=record.get("source_record_url"),
                    is_verified=False,
                )
            )
        await db.flush()
        return matched, False

    auth_status, auth_signals = evaluate_listing_authenticity(
        name=name,
        address=record.get("address"),
        phone=record.get("primary_phone"),
        website_url=clean_url,
        google_rating=record.get("google_rating"),
        google_review_count=record.get("google_review_count"),
        business_status=record.get("business_status") or "OPERATIONAL",
    )

    est_year = record.get("established_year")
    business = Business(
        organization_id=organization_id,
        name=name,
        normalized_name=norm_name or name.lower(),
        category=record.get("category") or "General Business",
        description=record.get("description"),
        address=record.get("address"),
        locality=record.get("locality"),
        city=record.get("city"),
        state=record.get("state"),
        country=record.get("country"),
        continent=record.get("continent"),
        postal_code=record.get("postal_code"),
        primary_phone=record.get("primary_phone"),
        primary_email=record.get("primary_email"),
        website_url=clean_url,
        normalized_domain=norm_domain,
        verification_status="unverified",
        followup_status="new",
        business_status=record.get("business_status") or "OPERATIONAL",
        established_year=int(est_year) if est_year else None,
        established_source=source_name if est_year else None,
        google_rating=record.get("google_rating"),
        google_review_count=record.get("google_review_count"),
        authenticity_status=auth_status,
        authenticity_signals=auth_signals,
        is_demo_data=is_demo_data,
    )
    db.add(business)
    await db.flush()

    db.add(
        BusinessSource(
            business_id=business.id,
            source_name=source_name,
            source_record_url=record.get("source_record_url"),
            external_id=record.get("external_id"),
            observed_name=name,
            observed_address=record.get("address"),
            observed_phone=record.get("primary_phone"),
            observed_email=record.get("primary_email"),
            observed_website=clean_url or record.get("website_url"),
            observed_category=record.get("category"),
            is_verified_source=False,
            raw_payload=record.get("raw_payload"),
        )
    )

    if business.primary_phone:
        db.add(
            BusinessContact(
                business_id=business.id,
                contact_type="phone",
                value=business.primary_phone,
                source_name=source_name,
                source_url=record.get("source_record_url"),
                is_verified=False,
            )
        )
    if business.primary_email:
        db.add(
            BusinessContact(
                business_id=business.id,
                contact_type="email",
                value=business.primary_email,
                source_name=source_name,
                source_url=record.get("source_record_url"),
                is_verified=False,
            )
        )

    db.add(
        BusinessWebsite(
            business_id=business.id,
            url=clean_url,
            normalized_domain=norm_domain,
            classification="Pending Audit" if clean_url else "No Website",
            is_reachable=False,
        )
    )
    await db.flush()
    return business, True
