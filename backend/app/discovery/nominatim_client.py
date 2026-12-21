from typing import Any, Optional

import httpx

from app.core.config import get_settings

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
NOMINATIM_ATTRIBUTION = "© OpenStreetMap contributors (ODbL via Nominatim)"


async def search_nominatim_businesses(
    *,
    continent: Optional[str] = None,
    country: Optional[str] = None,
    state: Optional[str] = None,
    city: Optional[str] = None,
    locality: Optional[str] = None,
    category: str = "",
    keyword: Optional[str] = None,
    limit: int = 15,
) -> dict[str, Any]:
    """
    Free OpenStreetMap Nominatim place search (no API key required).
    Extracts extratags (website, phone, email, description) when mapped in OSM.
    """
    loc_parts = [p.strip() for p in [locality, city, state, country] if p and p.strip()]
    term = (keyword or category or "").strip()
    query = f"{term}, {', '.join(loc_parts)}" if (term and loc_parts) else (term or ", ".join(loc_parts))
    if not query:
        return {
            "records": [],
            "source": "OpenStreetMap Nominatim",
            "attribution": NOMINATIM_ATTRIBUTION,
            "warning": None,
        }

    settings = get_settings()
    endpoint_url = (settings.NOMINATIM_API_URL or NOMINATIM_URL).strip()
    headers = {
        "User-Agent": settings.SCANNER_USER_AGENT,
        "Accept": "application/json",
        "Accept-Language": "en",
    }
    params = {
        "q": query,
        "format": "jsonv2",
        "addressdetails": 1,
        "extratags": 1,
        "limit": min(max(1, limit), 25),
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(endpoint_url, params=params, headers=headers)
            resp.raise_for_status()
            rows = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        return {
            "records": [],
            "source": "OpenStreetMap Nominatim",
            "attribution": NOMINATIM_ATTRIBUTION,
            "warning": f"Nominatim lookup unavailable ({exc.__class__.__name__}).",
        }

    records: list[dict[str, Any]] = []
    for row in rows if isinstance(rows, list) else []:
        name = (row.get("name") or "").strip()
        if not name:
            continue
        # Skip pure administrative boundaries / roads when looking for businesses
        osm_cls = (row.get("class") or "").lower()
        if osm_cls in ("boundary", "highway", "place") and not (row.get("extratags") or {}).get("website"):
            continue

        extratags = row.get("extratags") or {}
        addr = row.get("address") or {}
        osm_type = row.get("osm_type", "node")
        osm_id = row.get("osm_id")
        source_url = f"https://www.openstreetmap.org/{osm_type}/{osm_id}" if osm_id else None

        phone = extratags.get("contact:phone") or extratags.get("phone")
        email = extratags.get("contact:email") or extratags.get("email")
        website = (
            extratags.get("contact:website")
            or extratags.get("website")
            or extratags.get("url")
        )
        bio = extratags.get("description") or extratags.get("note")
        row_city = (
            addr.get("city")
            or addr.get("town")
            or addr.get("village")
            or addr.get("county")
            or city
        )

        records.append(
            {
                "name": name,
                "category": (row.get("type") or category or "Business").replace("_", " ").title(),
                "description": bio,
                "address": row.get("display_name"),
                "locality": addr.get("suburb") or addr.get("neighbourhood") or locality,
                "city": row_city,
                "state": addr.get("state") or state,
                "country": addr.get("country") or country,
                "continent": continent,
                "postal_code": addr.get("postcode"),
                "primary_phone": phone,
                "primary_email": email,
                "website_url": website,
                "source_name": "OpenStreetMap Nominatim",
                "source_record_url": source_url,
                "external_id": f"{osm_type}:{osm_id}" if osm_id else None,
                "raw_payload": {"osm_type": osm_type, "osm_id": osm_id, "extratags": extratags},
            }
        )
        if len(records) >= limit:
            break

    return {
        "records": records,
        "source": "OpenStreetMap Nominatim",
        "attribution": NOMINATIM_ATTRIBUTION,
        "warning": None,
    }
