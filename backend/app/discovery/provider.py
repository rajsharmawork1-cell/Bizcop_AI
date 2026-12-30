import hashlib
import json
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Optional

from app.core.config import get_settings
from app.core.provider_cache import discovery_cache, fetch_with_retries, provider_rate_limiter
from app.discovery.google_places_client import (
    GOOGLE_PLACES_ATTRIBUTION,
    search_google_places_businesses,
)
from app.discovery.nominatim_client import NOMINATIM_ATTRIBUTION, search_nominatim_businesses
from app.discovery.overpass_client import OVERPASS_ATTRIBUTION, search_overpass_businesses


def _build_cache_key(prefix: str, payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    return f"{prefix}:{digest}"


def _annotate_records(
    records: list[dict[str, Any]],
    *,
    default_source: str,
    attribution: str,
    verification_status: str = "unverified",
) -> list[dict[str, Any]]:
    collected_at = datetime.now(timezone.utc).isoformat()
    annotated: list[dict[str, Any]] = []
    for rec in records:
        item = dict(rec)
        item.setdefault("source_name", default_source)
        item.setdefault("attribution", attribution)
        item.setdefault("collected_at", collected_at)
        item.setdefault("verification_status", verification_status)
        annotated.append(item)
    return annotated


class BaseDiscoveryProvider(ABC):
    """Pluggable business discovery adapter interface."""

    provider_id: str = "base"
    attribution: str = ""

    @abstractmethod
    async def search(
        self,
        *,
        continent: Optional[str] = None,
        country: Optional[str] = None,
        state: Optional[str] = None,
        city: Optional[str] = None,
        locality: Optional[str] = None,
        category: str = "General Business",
        keyword: Optional[str] = None,
        limit: int = 20,
        exclude_closed: bool = True,
    ) -> dict[str, Any]:
        ...

    @abstractmethod
    async def lookup(
        self,
        *,
        query: str,
        limit: int = 10,
        exclude_closed: bool = True,
    ) -> dict[str, Any]:
        ...


class OpenStreetMapProvider(BaseDiscoveryProvider):
    """
    Free, key-less OpenStreetMap provider combining Overpass API mirrors and Nominatim,
    with TTL caching, per-provider throttling, retries, and ODbL source attribution.
    """

    provider_id = "osm"
    attribution = f"{OVERPASS_ATTRIBUTION} | {NOMINATIM_ATTRIBUTION}"

    async def search(
        self,
        *,
        continent: Optional[str] = None,
        country: Optional[str] = None,
        state: Optional[str] = None,
        city: Optional[str] = None,
        locality: Optional[str] = None,
        category: str = "General Business",
        keyword: Optional[str] = None,
        limit: int = 20,
        exclude_closed: bool = True,
    ) -> dict[str, Any]:
        settings = get_settings()
        cache_key = _build_cache_key(
            "osm_search",
            {
                "overpass_url": settings.OVERPASS_API_URL,
                "nominatim_url": settings.NOMINATIM_API_URL,
                "continent": continent,
                "country": country,
                "state": state,
                "city": city,
                "locality": locality,
                "category": category,
                "keyword": keyword,
                "limit": limit,
            },
        )
        cached = discovery_cache.get(cache_key)
        if cached is not None:
            return {**cached, "cached": True}

        await provider_rate_limiter.wait_if_needed("osm", settings.DISCOVERY_RATE_LIMIT_SECONDS)

        async def _run_overpass() -> dict[str, Any]:
            return await search_overpass_businesses(
                continent=continent,
                country=country,
                state=state,
                city=city,
                locality=locality,
                category=category,
                keyword=keyword,
                limit=limit,
            )

        res = await fetch_with_retries(_run_overpass, retries=1, backoff_seconds=0.5)
        records = list(res.get("records") or [])

        # If Overpass returned empty and keyword/category is specific, supplement via Nominatim
        if not records:
            await provider_rate_limiter.wait_if_needed("nominatim", settings.DISCOVERY_RATE_LIMIT_SECONDS)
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
            if nom_res.get("records"):
                res = nom_res
                records = list(nom_res["records"])

        annotated = _annotate_records(
            records,
            default_source=res.get("source") or "OpenStreetMap",
            attribution=res.get("attribution") or OVERPASS_ATTRIBUTION,
            verification_status="unverified",
        )
        out = {
            "records": annotated,
            "source": res.get("source") or "OpenStreetMap Overpass API",
            "attribution": res.get("attribution") or OVERPASS_ATTRIBUTION,
            "warning": res.get("warning"),
            "configured": True,
            "google_places_enabled": False,
            "cached": False,
        }
        if annotated:
            discovery_cache.set(cache_key, out, float(settings.DISCOVERY_CACHE_TTL_SECONDS))
        return out

    async def lookup(
        self,
        *,
        query: str,
        limit: int = 10,
        exclude_closed: bool = True,
    ) -> dict[str, Any]:
        settings = get_settings()
        cache_key = _build_cache_key(
            "osm_lookup",
            {"nominatim_url": settings.NOMINATIM_API_URL, "query": query.lower().strip(), "limit": limit},
        )
        cached = discovery_cache.get(cache_key)
        if cached is not None:
            return {**cached, "cached": True}

        await provider_rate_limiter.wait_if_needed("nominatim", settings.DISCOVERY_RATE_LIMIT_SECONDS)

        async def _run_lookup() -> dict[str, Any]:
            nom = await search_nominatim_businesses(keyword=query, limit=limit)
            if len(nom.get("records") or []) >= min(limit, 4):
                return nom
            from app.discovery.photon_client import search_photon_osm_businesses

            ph = await search_photon_osm_businesses(keyword=query, limit=limit)
            seen = {r.get("external_id") for r in (nom.get("records") or []) if r.get("external_id")}
            combined = list(nom.get("records") or [])
            for rec in ph.get("records") or []:
                ext = rec.get("external_id")
                if ext and ext in seen:
                    continue
                if ext:
                    seen.add(ext)
                combined.append(rec)
            return {
                "records": combined[:limit],
                "source": ph.get("source") if (ph.get("records") and not nom.get("records")) else nom.get("source"),
                "attribution": nom.get("attribution") or ph.get("attribution"),
                "warning": nom.get("warning") if not combined else None,
            }

        res = await fetch_with_retries(_run_lookup, retries=1, backoff_seconds=0.4)
        annotated = _annotate_records(
            list(res.get("records") or []),
            default_source="OpenStreetMap (Free)",
            attribution=res.get("attribution") or NOMINATIM_ATTRIBUTION,
            verification_status="unverified",
        )
        out = {
            "records": annotated,
            "source": res.get("source") or "OpenStreetMap Nominatim",
            "attribution": res.get("attribution") or NOMINATIM_ATTRIBUTION,
            "warning": res.get("warning"),
            "configured": True,
            "google_places_enabled": False,
            "cached": False,
        }
        if annotated:
            discovery_cache.set(cache_key, out, float(settings.DISCOVERY_CACHE_TTL_SECONDS))
        return out


class OptionalGooglePlacesProvider(BaseDiscoveryProvider):
    """
    Strictly optional legacy adapter: only active if operator explicitly sets
    DISCOVERY_PROVIDER='google_places' or 'hybrid' and provides GOOGLE_PLACES_API_KEY.
    """

    provider_id = "google_places"
    attribution = GOOGLE_PLACES_ATTRIBUTION

    async def search(
        self,
        *,
        continent: Optional[str] = None,
        country: Optional[str] = None,
        state: Optional[str] = None,
        city: Optional[str] = None,
        locality: Optional[str] = None,
        category: str = "General Business",
        keyword: Optional[str] = None,
        limit: int = 20,
        exclude_closed: bool = True,
    ) -> dict[str, Any]:
        res = await search_google_places_businesses(
            continent=continent,
            country=country,
            state=state,
            city=city,
            locality=locality,
            category=category,
            keyword=keyword,
            limit=limit,
            exclude_closed=exclude_closed,
        )
        return {
            **res,
            "records": _annotate_records(
                list(res.get("records") or []),
                default_source="Google Places API",
                attribution=GOOGLE_PLACES_ATTRIBUTION,
                verification_status="verified" if res.get("configured") else "unverified",
            ),
            "google_places_enabled": bool(res.get("configured")),
            "cached": False,
        }

    async def lookup(
        self,
        *,
        query: str,
        limit: int = 10,
        exclude_closed: bool = True,
    ) -> dict[str, Any]:
        return await self.search(
            category="General Business",
            keyword=query,
            limit=limit,
            exclude_closed=exclude_closed,
        )


class HybridDiscoveryProvider(BaseDiscoveryProvider):
    """Uses Google Places API as primary discovery provider when configured, backed by OSM."""

    provider_id = "hybrid"
    attribution = f"{GOOGLE_PLACES_ATTRIBUTION} | {OVERPASS_ATTRIBUTION}"

    def __init__(self) -> None:
        self._osm = OpenStreetMapProvider()
        self._gplaces = OptionalGooglePlacesProvider()

    async def search(self, **kwargs: Any) -> dict[str, Any]:
        settings = get_settings()
        if not settings.GOOGLE_PLACES_API_KEY:
            return await self._osm.search(**kwargs)
        gp_res = await self._gplaces.search(**kwargs)
        records = list(gp_res.get("records") or [])
        sources = [gp_res.get("source") or "Google Places API"]
        attributions = [gp_res.get("attribution") or GOOGLE_PLACES_ATTRIBUTION]
        warnings = [gp_res["warning"]] if gp_res.get("warning") else []

        # Google Places is authoritative for Google Maps-style searches. OSM is only
        # a fallback when Google returns no records, avoiding duplicate slow portal calls.
        if not records:
            osm_res = await self._osm.search(**kwargs)
            osm_records = list(osm_res.get("records") or [])
            if osm_records:
                records.extend(osm_records)
                sources.append(osm_res.get("source") or "OpenStreetMap")
                attributions.append(osm_res.get("attribution") or OVERPASS_ATTRIBUTION)
            elif osm_res.get("warning") and not records:
                warnings.append(osm_res["warning"])

        return {
            "records": records,
            "source": " + ".join(sources),
            "attribution": " | ".join(attributions),
            "warning": " ".join(warnings) if warnings else None,
            "api_status": gp_res.get("api_status"),
            "configured": True,
            "google_places_enabled": bool(gp_res.get("configured")),
            "cached": bool(gp_res.get("cached")),
        }

    async def lookup(self, *, query: str, limit: int = 10, exclude_closed: bool = True) -> dict[str, Any]:
        settings = get_settings()
        if not settings.GOOGLE_PLACES_API_KEY:
            return await self._osm.lookup(query=query, limit=limit, exclude_closed=exclude_closed)
        gp_res = await self._gplaces.lookup(query=query, limit=limit, exclude_closed=exclude_closed)
        records = list(gp_res.get("records") or [])
        warning = gp_res.get("warning")
        if not records:
            osm_res = await self._osm.lookup(query=query, limit=limit, exclude_closed=exclude_closed)
            records.extend(list(osm_res.get("records") or []))
            warning = warning or osm_res.get("warning")
        return {
            "records": records[:limit],
            "source": "Google Places API + OpenStreetMap",
            "attribution": self.attribution,
            "warning": warning,
            "api_status": gp_res.get("api_status"),
            "configured": True,
            "google_places_enabled": bool(gp_res.get("configured")),
            "cached": bool(gp_res.get("cached")),
        }


def get_discovery_provider() -> BaseDiscoveryProvider:
    """Return active discovery adapter prioritizing Google Places API when configured."""
    settings = get_settings()
    mode = (settings.DISCOVERY_PROVIDER or "hybrid").strip().lower()
    if mode == "osm":
        return OpenStreetMapProvider()
    if mode == "google_places":
        return OptionalGooglePlacesProvider()
    if settings.GOOGLE_PLACES_API_KEY:
        return HybridDiscoveryProvider()
    return OpenStreetMapProvider()
