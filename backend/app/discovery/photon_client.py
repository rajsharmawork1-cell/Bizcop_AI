from typing import Any, Optional

import httpx

from app.core.config import get_settings

PHOTON_URL = "https://photon.komoot.io/api/"
PHOTON_ATTRIBUTION = "© OpenStreetMap contributors (ODbL via Komoot Photon)"

_OSM_TYPE_MAP = {"N": "node", "W": "way", "R": "relation"}

_CATEGORY_SYNONYMS: dict[str, list[str]] = {
    "waterproofing": ["waterproofing", "construction", "hardware", "paint", "plumber"],
    "plumbing": ["plumber", "plumbing", "hardware"],
    "roofing": ["roofing", "construction", "hardware"],
    "construction": ["construction", "hardware", "builder", "cement"],
    "software": ["software", "it", "technology", "computer"],
    "it": ["it", "software", "computer", "technology"],
    "real estate": ["real estate", "property", "estate agent"],
    "clinic": ["clinic", "hospital", "doctor", "medical"],
    "salon": ["salon", "beauty", "hair"],
    "automotive": ["car repair", "garage", "motors", "auto"],
    "accounting": ["accountant", "tax", "chartered accountant"],
    "law": ["lawyer", "advocate", "legal"],
}


async def resolve_area_geometry(
    *,
    continent: Optional[str] = None,
    country: Optional[str] = None,
    state: Optional[str] = None,
    city: Optional[str] = None,
    locality: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    """Resolve target location string to Nominatim bounding box [south, north, west, east] & center."""
    parts = [p.strip() for p in [locality, city, state, country] if p and p.strip()]
    if not parts and continent:
        parts = [continent.strip()]
    if not parts:
        return None

    settings = get_settings()
    endpoint_url = (settings.NOMINATIM_API_URL or "https://nominatim.openstreetmap.org/search").strip()
    try:
        async with httpx.AsyncClient(
            timeout=8.0,
            headers={"User-Agent": settings.SCANNER_USER_AGENT, "Accept": "application/json"},
        ) as client:
            resp = await client.get(
                endpoint_url,
                params={"q": ", ".join(parts), "format": "jsonv2", "limit": 1},
            )
            resp.raise_for_status()
            rows = resp.json()
            if isinstance(rows, list) and rows:
                top = rows[0]
                bb = top.get("boundingbox")
                if isinstance(bb, list) and len(bb) == 4:
                    return {
                        "south": bb[0],
                        "north": bb[1],
                        "west": bb[2],
                        "east": bb[3],
                        "lat": top.get("lat"),
                        "lon": top.get("lon"),
                    }
    except Exception:
        return None
    return None


def _expand_category_terms(category: str, keyword: Optional[str]) -> list[str]:
    terms: list[str] = []
    if keyword and keyword.strip():
        terms.append(keyword.strip())
    cat = (category or "").strip()
    if cat and cat.lower() not in ("general business", "all", "business"):
        if cat not in terms:
            terms.append(cat)
        cat_l = cat.lower()
        for key, syns in _CATEGORY_SYNONYMS.items():
            if key in cat_l:
                for s in syns:
                    if s.lower() not in {t.lower() for t in terms}:
                        terms.append(s)
    if not terms:
        terms.extend(["company", "shop", "office"])
    return terms[:4]


async def _batch_lookup_nominatim_extratags(osm_keys: list[str]) -> dict[str, dict[str, Any]]:
    """Fetch website/phone/email extratags for up to 30 OSM elements in one Nominatim lookup call."""
    if not osm_keys:
        return {}
    settings = get_settings()
    search_url = (settings.NOMINATIM_API_URL or "https://nominatim.openstreetmap.org/search").strip()
    lookup_url = search_url[:-7] + "/lookup" if search_url.endswith("/search") else "https://nominatim.openstreetmap.org/lookup"
    try:
        async with httpx.AsyncClient(
            timeout=10.0,
            headers={"User-Agent": settings.SCANNER_USER_AGENT, "Accept": "application/json"},
        ) as client:
            resp = await client.get(
                lookup_url,
                params={
                    "osm_ids": ",".join(osm_keys[:30]),
                    "format": "jsonv2",
                    "extratags": 1,
                    "addressdetails": 1,
                },
            )
            resp.raise_for_status()
            rows = resp.json()
            out: dict[str, dict[str, Any]] = {}
            for row in rows if isinstance(rows, list) else []:
                otype = row.get("osm_type")
                oid = row.get("osm_id")
                if otype and oid:
                    out[f"{otype}:{oid}"] = row
            return out
    except Exception:
        return {}


async def search_photon_osm_businesses(
    *,
    continent: Optional[str] = None,
    country: Optional[str] = None,
    state: Optional[str] = None,
    city: Optional[str] = None,
    locality: Optional[str] = None,
    category: str = "",
    keyword: Optional[str] = None,
    limit: int = 20,
    area_geo: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """
    Fast, free OpenStreetMap POI search using Komoot's Photon API (ODbL, no API key),
    scoped to the resolved city/area bounding box and enriched via Nominatim batch lookup
    for website, phone, and email tags.
    """
    settings = get_settings()
    geo = area_geo or await resolve_area_geometry(
        continent=continent,
        country=country,
        state=state,
        city=city,
        locality=locality,
    )

    terms = _expand_category_terms(category, keyword)
    loc_hint = ", ".join(p for p in [locality, city, state, country] if p and p.strip())
    headers = {"User-Agent": settings.SCANNER_USER_AGENT, "Accept": "application/json"}

    raw_features: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    last_err: Optional[str] = None

    async with httpx.AsyncClient(timeout=10.0, headers=headers) as client:
        for term in terms:
            if len(raw_features) >= limit:
                break
            q_text = term if geo else (f"{term} {loc_hint}".strip() if loc_hint else term)
            params: list[tuple[str, str]] = [
                ("q", q_text),
                ("limit", str(min(25, max(5, limit)))),
                ("osm_tag", "shop"),
                ("osm_tag", "office"),
                ("osm_tag", "craft"),
                ("osm_tag", "amenity"),
                ("osm_tag", "tourism"),
                ("osm_tag", "leisure"),
            ]
            if geo:
                bbox_str = f"{geo['west']},{geo['south']},{geo['east']},{geo['north']}"
                params.append(("bbox", bbox_str))

            try:
                resp = await client.get(PHOTON_URL, params=params)
                resp.raise_for_status()
                data = resp.json()
                for feat in data.get("features") or []:
                    props = feat.get("properties") or {}
                    name = (props.get("name") or "").strip()
                    short_type = props.get("osm_type")
                    oid = props.get("osm_id")
                    osm_type = _OSM_TYPE_MAP.get(str(short_type), "node")
                    if not name or not oid:
                        continue
                    ext_key = f"{osm_type}:{oid}"
                    if ext_key in seen_ids:
                        continue
                    seen_ids.add(ext_key)
                    raw_features.append(feat)
                    if len(raw_features) >= limit:
                        break
            except (httpx.HTTPError, ValueError) as exc:
                last_err = exc.__class__.__name__
                continue

    if not raw_features:
        return {
            "records": [],
            "source": "OpenStreetMap Photon + Nominatim",
            "attribution": PHOTON_ATTRIBUTION,
            "warning": f"Photon lookup failed ({last_err})." if last_err else None,
        }

    # Batch-enrich OSM elements via Nominatim /lookup for website/phone/email
    lookup_ids: list[str] = []
    for feat in raw_features[:limit]:
        props = feat.get("properties") or {}
        st = str(props.get("osm_type") or "N")
        oid = props.get("osm_id")
        if oid and st in _OSM_TYPE_MAP:
            lookup_ids.append(f"{st}{oid}")
    enriched_map = await _batch_lookup_nominatim_extratags(lookup_ids)

    records: list[dict[str, Any]] = []
    loc_filter = (locality or "").strip().lower()
    for feat in raw_features:
        props = feat.get("properties") or {}
        name = (props.get("name") or "").strip()
        short_type = str(props.get("osm_type") or "N")
        osm_type = _OSM_TYPE_MAP.get(short_type, "node")
        oid = props.get("osm_id")
        ext_key = f"{osm_type}:{oid}"
        enriched = enriched_map.get(ext_key, {})
        extratags = enriched.get("extratags") or {}

        addr_parts = [
            props.get("housenumber"),
            props.get("street"),
            props.get("district"),
        ]
        address = ", ".join(str(p).strip() for p in addr_parts if p and str(p).strip())
        if not address:
            address = enriched.get("display_name")

        if loc_filter:
            hay = f"{address or ''} {props.get('district', '')} {name}".lower()
            if loc_filter not in hay:
                continue

        phone = extratags.get("contact:phone") or extratags.get("phone") or extratags.get("mobile")
        email = extratags.get("contact:email") or extratags.get("email")
        website = (
            extratags.get("contact:website")
            or extratags.get("website")
            or extratags.get("url")
        )
        bio = extratags.get("description") or extratags.get("note")

        records.append(
            {
                "name": name,
                "category": (category or props.get("osm_value") or "Business").replace("_", " ").title()
                if category
                else str(props.get("osm_value") or "Business").replace("_", " ").title(),
                "description": bio,
                "address": address,
                "locality": props.get("district") or locality,
                "city": props.get("city") or props.get("county") or city,
                "state": props.get("state") or state,
                "country": props.get("country") or country,
                "continent": continent,
                "postal_code": props.get("postcode"),
                "primary_phone": phone,
                "primary_email": email,
                "website_url": website,
                "source_name": "OpenStreetMap Photon + Nominatim",
                "source_record_url": f"https://www.openstreetmap.org/{osm_type}/{oid}",
                "external_id": ext_key,
                "raw_payload": {"osm_type": osm_type, "osm_id": oid, "properties": props, "extratags": extratags},
            }
        )
        if len(records) >= limit:
            break

    return {
        "records": records,
        "source": "OpenStreetMap Photon + Nominatim",
        "attribution": PHOTON_ATTRIBUTION,
        "warning": None,
    }
