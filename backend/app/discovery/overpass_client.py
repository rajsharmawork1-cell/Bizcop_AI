from typing import Any, Optional

import httpx

from app.core.config import get_settings

OVERPASS_ATTRIBUTION = "© OpenStreetMap contributors (ODbL)"

_OVERPASS_MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]

CATEGORY_TAG_MAP: dict[str, list[tuple[str, str]]] = {
    "waterproofing": [("craft", "waterproofing"), ("shop", "hardware"), ("office", "construction_company")],
    "plumbing": [("craft", "plumber"), ("shop", "hardware")],
    "restaurant": [("amenity", "restaurant"), ("amenity", "cafe")],
    "cafe": [("amenity", "cafe"), ("amenity", "restaurant")],
    "hotel": [("tourism", "hotel"), ("tourism", "guest_house")],
    "clinic": [("amenity", "clinic"), ("amenity", "doctors"), ("amenity", "hospital")],
    "hospital": [("amenity", "hospital"), ("amenity", "clinic")],
    "dentist": [("amenity", "dentist")],
    "dental": [("amenity", "dentist"), ("healthcare", "dentist"), ("healthcare", "clinic")],
    "pharmacy": [("amenity", "pharmacy")],
    "gym": [("leisure", "fitness_centre"), ("leisure", "sports_centre")],
    "salon": [("shop", "hairdresser"), ("shop", "beauty")],
    "school": [("amenity", "school"), ("amenity", "college")],
    "bank": [("amenity", "bank")],
    "real estate": [("office", "estate_agent")],
    "law": [("office", "lawyer")],
    "accounting": [("office", "accountant")],
    "it": [("office", "it"), ("office", "company")],
    "software": [("office", "it"), ("office", "company")],
    "construction": [("craft", "*"), ("office", "construction_company")],
    "automotive": [("shop", "car_repair"), ("shop", "car")],
}


def _build_overpass_query(
    city: str,
    category: str,
    keyword: Optional[str] = None,
    limit: int = 25,
    bbox: Optional[dict[str, Any]] = None,
) -> str:
    city_escaped = city.replace('"', "").strip().title()
    cat_lower = category.lower().strip()
    kw = (keyword or "").replace('"', "").strip()

    if bbox:
        area_clause = f"({bbox['south']},{bbox['west']},{bbox['north']},{bbox['east']})"
        area_prefix = ""
    else:
        area_clause = "(area.searchArea)"
        area_prefix = f'area["name"="{city_escaped}"]["boundary"="administrative"]->.searchArea;\n'

    filters: list[str] = []
    matched_tags: list[tuple[str, str]] = []
    for key, tags in CATEGORY_TAG_MAP.items():
        if key in cat_lower:
            matched_tags.extend(tags)

    for k, v in matched_tags[:4]:
        if v == "*":
            filters.append(f'nwr["{k}"]["name"]{area_clause};')
        else:
            filters.append(f'nwr["{k}"="{v}"]["name"]{area_clause};')

    search_term = kw or cat_lower.split()[0]
    safe_term = "".join(c for c in search_term if c.isalnum() or c in " -_")
    if safe_term and (kw or not matched_tags):
        filters.append(f'nwr["name"~"{safe_term}",i]{area_clause};')

    if not filters:
        filters.append(f'nwr["office"]["name"]{area_clause};')
        filters.append(f'nwr["shop"]["name"]{area_clause};')

    filter_block = "\n  ".join(filters)
    return f"""
[out:json][timeout:10];
{area_prefix}(
  {filter_block}
);
out center {limit};
""".strip()


async def search_overpass_businesses(
    *,
    continent: Optional[str] = None,
    country: Optional[str] = None,
    state: Optional[str],
    city: Optional[str],
    locality: Optional[str],
    category: str,
    keyword: Optional[str],
    limit: int = 25,
) -> dict[str, Any]:
    """
    Query the public OpenStreetMap Overpass API for businesses matching location and category.
    Uses Accept: */* to avoid nginx 406 rejections.
    """
    area_target = (city or locality or state or country or "").strip()
    if not area_target:
        return {
            "records": [],
            "source": "OpenStreetMap Overpass API",
            "attribution": OVERPASS_ATTRIBUTION,
            "warning": None,
        }
    settings = get_settings()
    from app.discovery.photon_client import resolve_area_geometry, search_photon_osm_businesses

    area_geo = await resolve_area_geometry(
        continent=continent,
        country=country,
        state=state,
        city=city,
        locality=locality,
    )
    query = _build_overpass_query(
        city=area_target,
        category=category,
        keyword=keyword,
        limit=limit,
        bbox=area_geo,
    )
    headers = {
        "User-Agent": settings.SCANNER_USER_AGENT,
        "Accept": "*/*",
    }

    endpoints = [settings.OVERPASS_API_URL] + [
        u for u in _OVERPASS_MIRRORS if u != settings.OVERPASS_API_URL
    ]

    data: Optional[dict[str, Any]] = None
    last_error = "Unknown error"

    async with httpx.AsyncClient(timeout=8.0) as client:
        for endpoint in endpoints:
            try:
                resp = await client.post(endpoint, data={"data": query}, headers=headers)
                resp.raise_for_status()
                parsed = resp.json()
                if isinstance(parsed, dict) and "elements" in parsed:
                    data = parsed
                    break
                last_error = "Non-JSON response from Overpass mirror"
            except (httpx.HTTPError, ValueError) as exc:
                last_error = f"{exc.__class__.__name__}"
                continue

    if data is None or len(data.get("elements") or []) == 0:
        photon_res = await search_photon_osm_businesses(
            continent=continent,
            country=country,
            state=state,
            city=city,
            locality=locality,
            category=category,
            keyword=keyword,
            limit=limit,
            area_geo=area_geo,
        )
        if photon_res["records"]:
            return photon_res

        from app.discovery.nominatim_client import search_nominatim_businesses

        nom_res = await search_nominatim_businesses(
            continent=continent,
            country=country,
            state=state,
            city=city,
            locality=locality,
            category=category,
            keyword=keyword,
            limit=limit,
        )
        if nom_res["records"]:
            return nom_res
        return {
            "records": [],
            "source": "OpenStreetMap Overpass API",
            "attribution": OVERPASS_ATTRIBUTION,
            "warning": f"OpenStreetMap Overpass mirrors are currently busy ({last_error}). Try a broader keyword or CSV/Excel import.",
        }

    records: list[dict[str, Any]] = []
    loc_filter = (locality or "").lower().strip()

    for elem in data.get("elements", []):
        tags = elem.get("tags") or {}
        name = (tags.get("name") or "").strip()
        if not name:
            continue

        addr_parts = [
            tags.get("addr:housenumber"),
            tags.get("addr:street"),
            tags.get("addr:suburb") or tags.get("addr:neighbourhood"),
        ]
        address = ", ".join(p.strip() for p in addr_parts if p and p.strip())
        if loc_filter:
            haystack = f"{address} {tags.get('addr:suburb', '')} {name}".lower()
            if loc_filter not in haystack:
                continue

        osm_type = elem.get("type", "node")
        osm_id = elem.get("id")
        source_url = f"https://www.openstreetmap.org/{osm_type}/{osm_id}" if osm_id else None

        phone = tags.get("contact:phone") or tags.get("phone")
        email = tags.get("contact:email") or tags.get("email")
        website = tags.get("contact:website") or tags.get("website") or tags.get("url")
        bio = tags.get("description") or tags.get("note")

        records.append(
            {
                "name": name,
                "category": category,
                "description": bio,
                "address": address or tags.get("addr:full"),
                "locality": tags.get("addr:suburb") or locality,
                "city": tags.get("addr:city") or city,
                "state": tags.get("addr:state") or state,
                "country": tags.get("addr:country") or country,
                "continent": continent,
                "postal_code": tags.get("addr:postcode"),
                "primary_phone": phone,
                "primary_email": email,
                "website_url": website,
                "source_name": "OpenStreetMap Overpass API",
                "source_record_url": source_url,
                "external_id": f"{osm_type}:{osm_id}" if osm_id else None,
                "raw_payload": {"osm_type": osm_type, "osm_id": osm_id, "tags": tags},
            }
        )
        if len(records) >= limit:
            break

    return {
        "records": records,
        "source": "OpenStreetMap Overpass API",
        "attribution": OVERPASS_ATTRIBUTION,
        "warning": None,
    }
