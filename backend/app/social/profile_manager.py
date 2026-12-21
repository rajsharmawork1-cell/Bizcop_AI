from typing import Any, Optional

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.social import SocialProfile
from app.scanner.ssrf_guard import SSRFBlockedError, validate_url_for_scan
from app.social.platform_detector import (
    detect_social_platform,
    extract_username_from_url,
    normalize_social_url,
)


async def upsert_social_profiles_for_business(
    db: AsyncSession,
    *,
    business_id: str,
    organization_id: str,
    raw_inputs: list[tuple[str, str]],
    source: str = "Manual Entry",
    source_page_url: Optional[str] = None,
    is_verified_match: bool = False,
    replace_existing: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Normalize, SSRF-validate, deduplicate, and persist non-empty social profile URLs for a business."""
    if replace_existing:
        await db.execute(
            delete(SocialProfile).where(
                SocialProfile.business_id == business_id,
                SocialProfile.organization_id == organization_id,
            )
        )

    existing_rows = (
        await db.execute(
            select(SocialProfile).where(SocialProfile.business_id == business_id)
        )
    ).scalars().all()
    existing_urls: set[str] = set()
    for row in existing_rows:
        existing_urls.add(row.profile_url)
        if row.normalized_url:
            existing_urls.add(row.normalized_url)
        else:
            n_exist = normalize_social_url(row.profile_url)
            if n_exist:
                existing_urls.add(n_exist)

    added: list[dict[str, Any]] = []
    invalid: list[dict[str, str]] = []

    for hinted_plat, raw_url in raw_inputs:
        norm_url = normalize_social_url(raw_url)
        if not norm_url:
            invalid.append({"url": raw_url, "reason": "Invalid URL format"})
            continue

        try:
            validate_url_for_scan(norm_url)
        except SSRFBlockedError as exc:
            invalid.append({"url": raw_url, "reason": str(exc)})
            continue

        detected_plat = detect_social_platform(norm_url)
        platform = (
            detected_plat
            if (hinted_plat == "auto" or detected_plat != "other")
            else hinted_plat
        )
        username = extract_username_from_url(norm_url, platform)

        if norm_url in existing_urls and not replace_existing:
            continue
        existing_urls.add(norm_url)

        prof = SocialProfile(
            business_id=business_id,
            organization_id=organization_id,
            platform=platform,
            profile_url=norm_url,
            normalized_url=norm_url,
            username=username,
            source_page_url=source_page_url,
            verification_status="Verified" if is_verified_match else "Pending",
            identity_match_status="Matched" if is_verified_match else "Pending",
            is_verified_match=is_verified_match,
            status="Not Verified",
            source=source,
        )
        db.add(prof)
        await db.flush()
        added.append(
            {
                "id": prof.id,
                "platform": prof.platform,
                "profile_url": prof.profile_url,
                "username": prof.username,
                "source_page_url": prof.source_page_url,
            }
        )

    return added, invalid
