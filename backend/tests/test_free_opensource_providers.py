import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

_TMP_DB = Path(tempfile.gettempdir()) / "bizscope_test_free_providers.db"
if _TMP_DB.exists():
    _TMP_DB.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DB.as_posix()}"
os.environ["EXPORT_STORAGE_DIR"] = str(Path(tempfile.gettempdir()) / "bizscope_test_free_exports")

from app.core.config import get_settings  # noqa: E402

get_settings.cache_clear()

from auth_test_helpers import disable_captcha_for_test  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.provider_cache import discovery_cache, search_cache, social_cache  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.discovery.provider import OpenStreetMapProvider, get_discovery_provider  # noqa: E402
from app.main import app  # noqa: E402
from app.search.searxng_client import SearXNGClient  # noqa: E402
from app.seo.lighthouse_runner import (  # noqa: E402
    parse_lighthouse_json_report,
    run_lighthouse_audit,
)
from app.social.advertising.meta_ads import inspect_meta_ads  # noqa: E402
from app.social.platform_search import search_social_platforms_for_business  # noqa: E402
from app.social.platforms.youtube import YouTubeInspector, parse_youtube_atom_feed  # noqa: E402

_free_engine = create_async_engine(f"sqlite+aiosqlite:///{_TMP_DB.as_posix()}", future=True)
_free_session_local = async_sessionmaker(_free_engine, class_=AsyncSession, expire_on_commit=False)


async def _override_get_db():
    async with _free_session_local() as session:
        yield session


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def setup_free_providers_db():
    app.dependency_overrides[get_db] = _override_get_db
    async with _free_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await disable_captcha_for_test(_free_engine)
    yield
    app.dependency_overrides.clear()
    await _free_engine.dispose()
    if _TMP_DB.exists():
        _TMP_DB.unlink()


@pytest.mark.asyncio
async def test_osm_provider_caching_fallback_and_attribution(monkeypatch) -> None:
    discovery_cache.clear()
    monkeypatch.setenv("DISCOVERY_PROVIDER", "osm")
    get_settings.cache_clear()

    provider = get_discovery_provider()
    assert isinstance(provider, OpenStreetMapProvider)

    overpass_empty = {
        "records": [],
        "source": "OpenStreetMap Overpass API",
        "attribution": "© OpenStreetMap contributors (ODbL)",
        "warning": None,
    }
    nominatim_hit = {
        "records": [
            {
                "name": "Deccan Waterproofing Co",
                "category": "Waterproofing",
                "address": "FC Road, Pune",
                "city": "Pune",
                "state": "Maharashtra",
                "country": "India",
                "website_url": "https://deccanwaterproofing.example.com",
                "source_name": "OpenStreetMap Nominatim",
                "source_record_url": "https://www.openstreetmap.org/node/12345",
                "external_id": "node:12345",
            }
        ],
        "source": "OpenStreetMap Nominatim",
        "attribution": "© OpenStreetMap contributors (ODbL via Nominatim)",
        "warning": None,
    }

    with (
        patch("app.discovery.provider.search_overpass_businesses", new=AsyncMock(return_value=overpass_empty)) as mock_op,
        patch("app.discovery.provider.search_nominatim_businesses", new=AsyncMock(return_value=nominatim_hit)) as mock_nom,
    ):
        first = await provider.search(city="Pune", category="Waterproofing", limit=10)
        second = await provider.search(city="Pune", category="Waterproofing", limit=10)

    assert len(first["records"]) == 1
    assert first["cached"] is False
    assert first["records"][0]["verification_status"] == "unverified"
    assert first["records"][0]["collected_at"]
    assert "OpenStreetMap" in first["attribution"]
    assert second["cached"] is True
    assert mock_op.await_count == 1
    assert mock_nom.await_count == 1


@pytest.mark.asyncio
async def test_youtube_public_rss_feed_no_api_key_and_no_fabricated_metrics(monkeypatch) -> None:
    social_cache.clear()
    monkeypatch.setenv("YOUTUBE_API_KEY", "")
    get_settings.cache_clear()
    now = datetime.now(timezone.utc)
    pub_recent_1 = (now - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    pub_recent_2 = (now - timedelta(days=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
    pub_older = (now - timedelta(days=45)).strftime("%Y-%m-%dT%H:%M:%SZ")

    rss_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns="http://www.w3.org/2005/Atom">
      <title>Acme Roofing Official</title>
      <author><name>Acme Roofing</name></author>
      <entry>
        <title>Terrace Waterproofing Demo</title>
        <published>{pub_recent_1}</published>
      </entry>
      <entry>
        <title>Basement Seepage Inspection</title>
        <published>{pub_recent_2}</published>
      </entry>
      <entry>
        <title>Monsoon Leak Repair Guide</title>
        <published>{pub_older}</published>
      </entry>
    </feed>"""

    parsed = parse_youtube_atom_feed(rss_xml)
    assert parsed["channel_name"] == "Acme Roofing"
    assert parsed["entries_checked"] == 3
    assert parsed["posts_30d"] == 2
    assert parsed["posts_90d"] == 3
    assert parsed["activity_status"] == "Active"

    inspector = YouTubeInspector()
    with (
        patch(
            "app.social.platforms.base.BasePlatformInspector.inspect",
            new=AsyncMock(
                return_value=MagicMock(
                    platform="youtube",
                    profile_url="https://www.youtube.com/channel/UC1234567890123456789012",
                    username="UC1234567890123456789012",
                    evidence_url="https://www.youtube.com/channel/UC1234567890123456789012",
                    profile_name="Acme Roofing",
                    has_profile_picture=True,
                    bio_description="Commercial waterproofing",
                    website_link="https://acmeroofing.example.com",
                    website_link_works=True,
                    contact_info=None,
                    followers_count=None,
                    recent_likes=None,
                    recent_comments=None,
                    recent_views=None,
                    latest_post_date=None,
                    posts_30d=None,
                    posts_90d=None,
                    posting_frequency_per_week=None,
                    activity_status="Not Verified",
                    status_label="Not Verified",
                    verification_status="unverified",
                    http_status=200,
                    confidence=0.4,
                    coverage=0.4,
                    collected_metrics={},
                    source="YouTube",
                )
            ),
        ),
        patch("httpx.AsyncClient") as mock_client_cls,
    ):
        mock_resp = MagicMock(status_code=200, text=rss_xml)
        mock_client = AsyncMock()
        mock_client.get = AsyncMock(return_value=mock_resp)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_client

        result = await inspector.inspect(
            profile_url="https://www.youtube.com/channel/UC1234567890123456789012",
            username=None,
            business_name="Acme Roofing",
            business_website="https://acmeroofing.example.com",
        )

    assert result.source == "YouTube Public Atom RSS Feed"
    assert result.verification_status == "verified"
    assert result.posts_30d == 2
    assert result.posts_90d == 3
    assert result.followers_count is None
    assert result.recent_views is None


@pytest.mark.asyncio
async def test_searxng_client_caching_fallback_and_social_search() -> None:
    search_cache.clear()
    unconf = SearXNGClient(base_url="")
    unconf_res = await unconf.search("Acme Roofing Pune")
    assert unconf_res["status"] == "unconfigured"
    assert unconf_res["verification_status"] == "unavailable"

    client = SearXNGClient(base_url="http://searxng.local:8080")
    fake_payload = {
        "results": [
            {
                "title": "Acme Waterproofing (@acmewaterproofing) • Instagram photos and videos",
                "url": "https://www.instagram.com/acmewaterproofing/",
                "content": "Official waterproofing contractor in Pune.",
                "engine": "duckduckgo",
            },
            {
                "title": "Instagram Login",
                "url": "https://www.instagram.com/accounts/login/",
                "content": "Sign in",
                "engine": "google",
            },
        ]
    }
    with patch("httpx.AsyncClient") as mock_http:
        mock_resp = MagicMock(status_code=200)
        mock_resp.raise_for_status = MagicMock()
        mock_resp.json = MagicMock(return_value=fake_payload)
        mock_cli = AsyncMock()
        mock_cli.get = AsyncMock(return_value=mock_resp)
        mock_cli.__aenter__ = AsyncMock(return_value=mock_cli)
        mock_cli.__aexit__ = AsyncMock(return_value=False)
        mock_http.return_value = mock_cli

        r1 = await client.search("Acme Waterproofing site:instagram.com")
        r2 = await client.search("Acme Waterproofing site:instagram.com")

        assert r1["status"] == "ok"
        assert r1["cached"] is False
        assert r2["cached"] is True

        with patch("app.social.platform_search.SearXNGClient", return_value=client):
            social_out = await search_social_platforms_for_business(
                business_name="Acme Waterproofing",
                city="Pune",
                probe_handles=False,
            )

    assert len(social_out["candidates"]) == 1
    assert social_out["candidates"][0]["platform"] == "instagram"
    assert social_out["candidates"][0]["identity_match"] is True
    assert social_out["candidates"][0]["source"].startswith("SearXNG")

    # Simulate timeout failure gracefully
    failing = SearXNGClient(base_url="http://searxng.down:8080")
    with patch("httpx.AsyncClient") as mock_fail_http:
        mock_cli = AsyncMock()
        mock_cli.get = AsyncMock(side_effect=httpx.ReadTimeout("timeout"))
        mock_cli.__aenter__ = AsyncMock(return_value=mock_cli)
        mock_cli.__aexit__ = AsyncMock(return_value=False)
        mock_fail_http.return_value = mock_cli

        fail_out = await failing.search("Down Test")
    assert fail_out["status"] == "unavailable"
    assert fail_out["results"] == []


@pytest.mark.asyncio(loop_scope="module")
async def test_meta_ad_library_manual_evidence_and_lighthouse_history(
    setup_free_providers_db,
) -> None:
    meta_default = await inspect_meta_ads(business_name="KinetiQ Solutions", country="India")
    assert meta_default.verification_status == "unverified"
    assert meta_default.ad_status == "Unable to verify"
    assert "facebook.com/ads/library" in meta_default.evidence_url

    blocked = await run_lighthouse_audit("http://127.0.0.1:8000", force=True)
    assert blocked["verification_status"] == "failed"
    assert "SSRF" in (blocked["error_detail"] or "")

    sample_lh = {
        "lighthouseVersion": "12.0.0",
        "finalDisplayedUrl": "https://example.com/",
        "categories": {
            "performance": {"score": 0.88},
            "accessibility": {"score": 0.94},
            "seo": {"score": 0.91},
            "best-practices": {"score": 0.96},
        },
        "audits": {
            "first-contentful-paint": {"numericValue": 1120.4},
            "largest-contentful-paint": {"numericValue": 2150.2},
            "cumulative-layout-shift": {"numericValue": 0.0412},
            "total-blocking-time": {"numericValue": 85.0},
        },
    }
    parsed = parse_lighthouse_json_report(sample_lh, target_url="https://example.com")
    assert parsed["verification_status"] == "verified"
    assert parsed["performance_score"] == 88.0
    assert parsed["accessibility_score"] == 94.0
    assert parsed["seo_score"] == 91.0
    assert parsed["best_practices_score"] == 96.0
    assert parsed["largest_contentful_paint_ms"] == 2150.2

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/auth/register",
            json={
                "email": "freeproviders@agency.example.com",
                "full_name": "Free Provider Tester",
                "password": "StrongPassword123!",
                "organization_name": "Free Provider Org",
            },
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        create_resp = await client.post(
            "/api/businesses",
            headers=headers,
            json={
                "name": "KinetiQ Roofing",
                "category": "Roofing",
                "city": "Pune",
                "country": "India",
                "website_url": "https://example.com",
            },
        )
        assert create_resp.status_code == 201
        biz_id = create_resp.json()["id"]

        # 1. Manual Meta Ad Library evidence verification
        ev_resp = await client.post(
            f"/api/social/{biz_id}/advertising/manual-evidence",
            headers=headers,
            json={
                "platform": "meta_ads",
                "ad_status": "Active ads found",
                "advertiser_name": "KinetiQ Roofing Official",
                "ads_count": 3,
                "evidence_url": "https://www.facebook.com/ads/library/?q=KinetiQ",
                "creative_summary": "3 active Instagram/Facebook lead ads checked manually.",
            },
        )
        assert ev_resp.status_code == 200
        ev_data = ev_resp.json()
        assert ev_data["verification_status"] == "verified"
        assert ev_data["ad_status"] == "Active ads found"
        assert ev_data["source"] == "Manual Meta Ad Library Verification"

        detail_resp = await client.get(f"/api/social/{biz_id}", headers=headers)
        assert detail_resp.status_code == 200
        meta_ads = [a for a in detail_resp.json()["advertising_audits"] if a["platform"] == "meta_ads"]
        assert len(meta_ads) == 1
        assert meta_ads[0]["ad_status"] == "Active ads found"
        assert meta_ads[0]["ads_count"] == 3

        # 2. Local Lighthouse historical storage via API
        with patch("app.api.audits.run_lighthouse_audit", new=AsyncMock(return_value=parsed)):
            run_resp = await client.post(f"/api/audits/{biz_id}/lighthouse", headers=headers)
        assert run_resp.status_code == 200
        assert run_resp.json()["performance_score"] == 88.0

        hist_resp = await client.get(f"/api/audits/{biz_id}/performance", headers=headers)
        assert hist_resp.status_code == 200
        reports = hist_resp.json()["reports"]
        assert len(reports) == 1
        assert reports[0]["performance_score"] == 88.0
        assert reports[0]["accessibility_score"] == 94.0

        biz_detail_resp = await client.get(f"/api/businesses/{biz_id}", headers=headers)
        assert biz_detail_resp.status_code == 200
        assert len(biz_detail_resp.json()["performance_reports"]) == 1
