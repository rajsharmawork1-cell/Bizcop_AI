import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

_TMP_DB = Path(tempfile.gettempdir()) / "bizscope_test_official_apis.db"
if _TMP_DB.exists():
    _TMP_DB.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DB.as_posix()}"
os.environ["EXPORT_STORAGE_DIR"] = str(Path(tempfile.gettempdir()) / "bizscope_test_official_exports")

from app.core.api_status import (  # noqa: E402
    API_STATUS_LIMIT_REACHED,
    API_STATUS_OK,
    API_STATUS_PERMISSION_REQUIRED,
    API_STATUS_UNABLE_TO_VERIFY,
)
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
from app.discovery.google_places_client import (  # noqa: E402
    get_google_place_details,
    search_google_places_businesses,
)
from app.main import app  # noqa: E402
from app.search.google_cse_client import GoogleCustomSearchClient  # noqa: E402
from app.seo.pagespeed_client import run_pagespeed_insights_audit  # noqa: E402
from app.social.advertising.meta_ads import inspect_meta_ads  # noqa: E402
from app.social.platform_search import search_social_platforms_for_business  # noqa: E402
from app.social.platforms.youtube import YouTubeInspector  # noqa: E402

_official_engine = create_async_engine(f"sqlite+aiosqlite:///{_TMP_DB.as_posix()}", future=True)
_official_session_local = async_sessionmaker(
    _official_engine, class_=AsyncSession, expire_on_commit=False
)


async def _override_get_db():
    async with _official_session_local() as session:
        yield session


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def setup_official_api_db():
    app.dependency_overrides[get_db] = _override_get_db
    async with _official_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await disable_captcha_for_test(_official_engine)
    yield
    app.dependency_overrides.clear()
    await _official_engine.dispose()
    if _TMP_DB.exists():
        _TMP_DB.unlink()


@pytest.mark.asyncio
async def test_google_places_pagination_details_quota_and_permission(monkeypatch) -> None:
    discovery_cache.clear()
    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "test-places-key")
    get_settings.cache_clear()

    page1 = MagicMock(status_code=200)
    page1.json.return_value = {
        "places": [
            {
                "id": "ChIJ1",
                "displayName": {"text": "Alpha Waterproofing"},
                "formattedAddress": "FC Road, Pune",
                "nationalPhoneNumber": "020 1234 5678",
                "websiteUri": "https://alphawp.example.com",
                "googleMapsUri": "https://maps.google.com/?cid=1",
                "businessStatus": "OPERATIONAL",
                "rating": 4.7,
                "userRatingCount": 42,
            }
        ],
        "nextPageToken": "tok-page-2",
    }
    page2 = MagicMock(status_code=200)
    page2.json.return_value = {
        "places": [
            {
                "id": "ChIJ2",
                "displayName": {"text": "Beta Coatings"},
                "formattedAddress": "Kothrud, Pune",
                "businessStatus": "CLOSED_PERMANENTLY",
            },
            {
                "id": "ChIJ3",
                "displayName": {"text": "Gamma Shield"},
                "formattedAddress": "Baner, Pune",
                "businessStatus": "OPERATIONAL",
            },
        ]
    }
    detail_resp = MagicMock(status_code=200)
    detail_resp.json.return_value = {"id": "ChIJ1", "displayName": {"text": "Alpha Waterproofing"}}

    with patch("httpx.AsyncClient") as mock_cli_cls:
        cli = AsyncMock()
        cli.post = AsyncMock(side_effect=[page1, page2])
        cli.get = AsyncMock(return_value=detail_resp)
        cli.__aenter__ = AsyncMock(return_value=cli)
        cli.__aexit__ = AsyncMock(return_value=False)
        mock_cli_cls.return_value = cli

        res = await search_google_places_businesses(
            country="India",
            state="Maharashtra",
            city="Pune",
            locality=None,
            category="Waterproofing",
            keyword=None,
            limit=25,
            exclude_closed=True,
        )
        # Cached hit does not invoke HTTP again
        res_cached = await search_google_places_businesses(
            country="India",
            state="Maharashtra",
            city="Pune",
            locality=None,
            category="Waterproofing",
            keyword=None,
            limit=25,
            exclude_closed=True,
        )
        det = await get_google_place_details("ChIJ1")

    assert res["api_status"] == API_STATUS_OK
    assert res["filtered_closed_count"] == 1
    assert [r["name"] for r in res["records"]] == ["Alpha Waterproofing", "Gamma Shield"]
    assert res_cached["cached"] is True
    assert det["api_status"] == API_STATUS_OK
    assert cli.post.await_count == 2

    # Quota error vs Permission error distinction
    discovery_cache.clear()
    quota_resp = MagicMock(status_code=429)
    quota_resp.json.return_value = {"error": {"status": "RESOURCE_EXHAUSTED", "message": "Quota exceeded"}}
    perm_resp = MagicMock(status_code=403)
    perm_resp.json.return_value = {"error": {"status": "PERMISSION_DENIED", "message": "API key invalid"}}

    with patch("httpx.AsyncClient") as mock_cli_cls:
        cli = AsyncMock()
        cli.post = AsyncMock(side_effect=[quota_resp, perm_resp])
        cli.__aenter__ = AsyncMock(return_value=cli)
        cli.__aexit__ = AsyncMock(return_value=False)
        mock_cli_cls.return_value = cli

        q_out = await search_google_places_businesses(
            state="MH", city="Mumbai", locality=None, category="IT", keyword=None, limit=5
        )
        p_out = await search_google_places_businesses(
            state="MH", city="Nashik", locality=None, category="IT", keyword=None, limit=5
        )

    assert q_out["api_status"] == API_STATUS_LIMIT_REACHED
    assert p_out["api_status"] == API_STATUS_PERMISSION_REQUIRED


@pytest.mark.asyncio
async def test_youtube_data_api_primary_stats_and_playlist_activity(monkeypatch) -> None:
    social_cache.clear()
    monkeypatch.setenv("YOUTUBE_API_KEY", "test-yt-key")
    get_settings.cache_clear()

    now = datetime.now(timezone.utc)
    recent_iso = (now - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ch_resp = MagicMock(status_code=200)
    ch_resp.json.return_value = {
        "items": [
            {
                "id": "UC_OFFICIAL_123456789012",
                "snippet": {
                    "title": "Apex Waterproofing Official",
                    "description": "Official channel",
                    "thumbnails": {"default": {"url": "https://img.example.com/a.jpg"}},
                },
                "statistics": {"subscriberCount": "4200", "viewCount": "85000", "videoCount": "64"},
                "contentDetails": {"relatedPlaylists": {"uploads": "UU_UPLOADS_123"}},
            }
        ]
    }
    pl_resp = MagicMock(status_code=200)
    pl_resp.json.return_value = {
        "items": [
            {"snippet": {"title": "Leak Seal Demo", "publishedAt": recent_iso}, "contentDetails": {"videoPublishedAt": recent_iso}},
            {"snippet": {"title": "Epoxy Coating", "publishedAt": recent_iso}, "contentDetails": {"videoPublishedAt": recent_iso}},
        ]
    }

    with (
        patch(
            "app.social.platforms.base.BasePlatformInspector.inspect",
            new=AsyncMock(
                return_value=MagicMock(
                    platform="youtube",
                    profile_url="https://www.youtube.com/@apexwaterproofing",
                    username="@apexwaterproofing",
                    evidence_url="https://www.youtube.com/@apexwaterproofing",
                    profile_name="Apex",
                    has_profile_picture=True,
                    bio_description="",
                    website_link="https://apex.example.com",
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
        patch("httpx.AsyncClient") as mock_cli_cls,
    ):
        cli = AsyncMock()
        cli.get = AsyncMock(side_effect=[ch_resp, pl_resp])
        cli.__aenter__ = AsyncMock(return_value=cli)
        cli.__aexit__ = AsyncMock(return_value=False)
        mock_cli_cls.return_value = cli

        res = await YouTubeInspector().inspect(
            profile_url="https://www.youtube.com/@apexwaterproofing",
            username="@apexwaterproofing",
            business_name="Apex Waterproofing",
            business_website="https://apex.example.com",
        )

    assert res.source == "YouTube Data API v3"
    assert res.collected_metrics["api_status"] == API_STATUS_OK
    assert res.followers_count == 4200
    assert res.recent_views == 85000
    assert res.collected_metrics["video_count"] == 64
    assert res.posts_30d == 2
    assert res.activity_status == "Active"


@pytest.mark.asyncio
async def test_google_cse_meta_ads_and_pagespeed_status_handling(monkeypatch) -> None:
    search_cache.clear()
    social_cache.clear()
    monkeypatch.setenv("GOOGLE_CSE_API_KEY", "test-cse-key")
    monkeypatch.setenv("GOOGLE_CSE_CX", "test-cx-id")
    monkeypatch.setenv("META_AD_LIBRARY_ACCESS_TOKEN", "test-meta-token")
    monkeypatch.setenv("PAGESPEED_API_KEY", "test-psi-key")
    get_settings.cache_clear()

    # 1. Google CSE website & social discovery
    cse_resp = MagicMock(status_code=200)
    cse_resp.json.return_value = {
        "items": [
            {
                "title": "Horizon Builders (@horizonbuilders) • Instagram",
                "link": "https://www.instagram.com/horizonbuilders/",
                "snippet": "Official Horizon Builders Pune",
            },
            {
                "title": "Horizon Builders Official",
                "link": "https://horizonbuilders.example.com",
                "snippet": "Turnkey construction",
            },
        ]
    }
    with patch("httpx.AsyncClient") as mock_cli_cls:
        cli = AsyncMock()
        cli.get = AsyncMock(return_value=cse_resp)
        cli.__aenter__ = AsyncMock(return_value=cli)
        cli.__aexit__ = AsyncMock(return_value=False)
        mock_cli_cls.return_value = cli

        cse_client = GoogleCustomSearchClient()
        web_res = await cse_client.search_official_website(business_name="Horizon Builders", city="Pune")
        social_out = await search_social_platforms_for_business(
            business_name="Horizon Builders",
            city="Pune",
            probe_handles=False,
        )

    assert web_res["api_status"] == API_STATUS_OK
    assert web_res["website_candidates"][0]["url"] == "https://horizonbuilders.example.com"
    assert social_out["api_statuses"]["google_cse"]["status"] == API_STATUS_OK
    assert social_out["candidates"][0]["source"] == "Google Custom Search API"

    # 2. Meta Ad Library distinct Permission Required vs API Limit Reached
    meta_perm = MagicMock(status_code=403)
    meta_perm.json.return_value = {"error": {"code": 190, "message": "Invalid OAuth token"}}
    meta_limit = MagicMock(status_code=429)
    meta_limit.json.return_value = {"error": {"code": 4, "message": "Application request limit reached"}}

    with patch("httpx.AsyncClient") as mock_cli_cls:
        cli = AsyncMock()
        cli.get = AsyncMock(side_effect=[meta_perm, meta_limit])
        cli.__aenter__ = AsyncMock(return_value=cli)
        cli.__aexit__ = AsyncMock(return_value=False)
        mock_cli_cls.return_value = cli

        r_perm = await inspect_meta_ads(business_name="Alpha Biz", country="India")
        r_lim = await inspect_meta_ads(business_name="Beta Biz", country="India")

    assert r_perm.ad_status == API_STATUS_PERMISSION_REQUIRED
    assert r_lim.ad_status == API_STATUS_LIMIT_REACHED

    # 3. Google PageSpeed Insights API v5 parsing & status
    psi_resp = MagicMock(status_code=200)
    psi_resp.json.return_value = {
        "id": "https://example.com/",
        "lighthouseResult": {
            "lighthouseVersion": "12.1.0",
            "categories": {
                "performance": {"score": 0.92},
                "accessibility": {"score": 0.95},
                "seo": {"score": 0.89},
                "best-practices": {"score": 1.0},
            },
            "audits": {
                "first-contentful-paint": {"numericValue": 950.0},
                "largest-contentful-paint": {"numericValue": 1820.5},
                "cumulative-layout-shift": {"numericValue": 0.015},
                "total-blocking-time": {"numericValue": 45.0},
            },
        },
    }
    with patch("httpx.AsyncClient") as mock_cli_cls:
        cli = AsyncMock()
        cli.get = AsyncMock(return_value=psi_resp)
        cli.__aenter__ = AsyncMock(return_value=cli)
        cli.__aexit__ = AsyncMock(return_value=False)
        mock_cli_cls.return_value = cli

        psi_out = await run_pagespeed_insights_audit("https://example.com", strategy="desktop")

    assert psi_out["api_status"] == API_STATUS_OK
    assert psi_out["source"] == "Google PageSpeed Insights API (desktop)"
    assert psi_out["performance_score"] == 92.0
    assert psi_out["accessibility_score"] == 95.0
    assert psi_out["best_practices_score"] == 100.0
    assert psi_out["largest_contentful_paint_ms"] == 1820.5


@pytest.mark.asyncio(loop_scope="module")
async def test_admin_api_connections_never_expose_secrets(
    setup_official_api_db,
    monkeypatch,
) -> None:
    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "SECRET-KEY-SHOULD-NEVER-LEAK")
    monkeypatch.setenv("YOUTUBE_API_KEY", "")
    monkeypatch.setenv("GOOGLE_CSE_API_KEY", "")
    monkeypatch.setenv("GOOGLE_CSE_CX", "")
    monkeypatch.setenv("META_AD_LIBRARY_ACCESS_TOKEN", "")
    monkeypatch.setenv("PAGESPEED_API_KEY", "")
    get_settings.cache_clear()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/auth/register",
            json={
                "email": "apicheck@agency.example.com",
                "full_name": "API Admin",
                "password": "StrongPassword123!",
                "organization_name": "API Check Org",
            },
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        list_res = await client.get("/api/admin/api-connections", headers=headers)
        assert list_res.status_code == 200
        raw_text = list_res.text
        assert "SECRET-KEY-SHOULD-NEVER-LEAK" not in raw_text
        by_id = {x["id"]: x for x in list_res.json()}
        assert by_id["google_places"]["configured"] is True
        assert by_id["youtube_data"]["configured"] is False
        assert by_id["youtube_data"]["status"] == API_STATUS_UNABLE_TO_VERIFY

        mock_gp = MagicMock(status_code=200)
        mock_gp.json.return_value = {"places": [{"id": "ChIJx", "displayName": {"text": "Cafe"}}]}
        with patch("httpx.AsyncClient") as mock_cli_cls:
            cli = AsyncMock()
            cli.post = AsyncMock(return_value=mock_gp)
            cli.__aenter__ = AsyncMock(return_value=cli)
            cli.__aexit__ = AsyncMock(return_value=False)
            mock_cli_cls.return_value = cli

            test_res = await client.post("/api/admin/api-connections/test", headers=headers)
        assert test_res.status_code == 200
        assert "SECRET-KEY-SHOULD-NEVER-LEAK" not in test_res.text
        t_by_id = {x["id"]: x for x in test_res.json()}
        assert t_by_id["google_places"]["status"] == API_STATUS_OK
        assert t_by_id["youtube_data"]["status"] == API_STATUS_UNABLE_TO_VERIFY
