import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest
import pytest_asyncio
from auth_test_helpers import disable_captcha_for_test
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.session import get_db
from app.main import _ensure_business_monitoring_columns_sync, app
from app.models.social import (
    SocialAuditHistory,
    SocialProfile,
    WebsiteCrawledPage,
    WebsiteCrawlJob,
)
from app.scanner.ssrf_guard import ValidatedTarget
from app.scanner.website_crawler import (
    _extract_links_and_socials_from_html,
    crawl_website_for_social_profiles,
    is_same_approved_domain,
)
from app.scanner.website_detector import FetchResult
from app.social.advertising.meta_ads import AdAuditResult
from app.social.platform_detector import is_valid_social_profile_url, normalize_social_url
from app.social.platforms.base import PlatformInspectionResult

_TMP_CRAWL_DB = Path(tempfile.gettempdir()) / "bizscope_test_crawler_social.db"


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def crawler_client_and_session():
    if _TMP_CRAWL_DB.exists():
        _TMP_CRAWL_DB.unlink()

    eng = create_async_engine(f"sqlite+aiosqlite:///{_TMP_CRAWL_DB.as_posix()}", future=True)
    session_local = async_sessionmaker(
        bind=eng, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_ensure_business_monitoring_columns_sync)
    await disable_captcha_for_test(eng)

    async def override_get_db():
        async with session_local() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client, session_local
    finally:
        app.dependency_overrides.clear()
        await eng.dispose()
        if _TMP_CRAWL_DB.exists():
            _TMP_CRAWL_DB.unlink()


def test_social_url_filtering_rejects_share_buttons_and_generic_homepages() -> None:
    assert is_valid_social_profile_url("https://facebook.com/") is False
    assert is_valid_social_profile_url("https://instagram.com") is False
    assert is_valid_social_profile_url("https://www.facebook.com/sharer/sharer.php?u=https://a.com") is False
    assert is_valid_social_profile_url("https://twitter.com/intent/tweet?text=hello") is False
    assert is_valid_social_profile_url("https://www.linkedin.com/sharing/share-offsite/?url=https://a.com") is False
    assert is_valid_social_profile_url("https://pinterest.com/pin/create/button/") is False

    assert is_valid_social_profile_url("https://www.instagram.com/apexwaterproofing/?igshid=123") is True
    assert is_valid_social_profile_url("https://www.linkedin.com/company/apex-waterproofing/") is True
    assert (
        normalize_social_url("https://twitter.com/apexwp/?utm_source=web")
        == "https://x.com/apexwp"
    )
    assert (
        normalize_social_url("https://www.instagram.com/apexwp/?utm_medium=footer")
        == "https://www.instagram.com/apexwp"
    )


def test_domain_scope_and_html_extraction() -> None:
    assert is_same_approved_domain("https://blog.apexwp.example/about", "apexwp.example") is True
    assert is_same_approved_domain("https://www.apexwp.example/contact", "apexwp.example") is True
    assert is_same_approved_domain("https://evil.example/about", "apexwp.example") is False

    sample_html = """
    <html>
      <head><title>Apex Home</title></head>
      <body>
        <header><a href="/about">About Us</a></header>
        <nav><a href="https://apexwp.example/services#top">Services</a></nav>
        <a href="https://external-partner.example/blog">Partner</a>
        <a href="https://www.facebook.com/sharer/sharer.php?u=https://apexwp.example">Share</a>
        <a href="https://facebook.com/">FB Home</a>
        <footer>
          <a href="/contact">Contact</a>
          <a href="https://instagram.com/apexwaterproofing?utm_source=site">Instagram</a>
        </footer>
        <script type="application/ld+json">
          {"@type": "Organization", "sameAs": ["https://www.linkedin.com/company/apex-waterproofing"]}
        </script>
      </body>
    </html>
    """
    title, internal, socials = _extract_links_and_socials_from_html(
        "https://apexwp.example/", sample_html, "apexwp.example"
    )
    assert title == "Apex Home"
    internal_urls = {u for u, _ in internal}
    assert "https://apexwp.example/about" in internal_urls
    assert "https://apexwp.example/services" in internal_urls
    assert "https://apexwp.example/contact" in internal_urls
    assert "https://external-partner.example/blog" not in internal_urls

    social_norms = {norm for _, norm in socials}
    assert "https://instagram.com/apexwaterproofing" in social_norms
    assert "https://www.linkedin.com/company/apex-waterproofing" in social_norms
    assert len(social_norms) == 2


@pytest.mark.asyncio(loop_scope="module")
async def test_crawler_discovers_subpages_and_blocks_ssrf() -> None:
    # SSRF block on private IP / localhost
    ssrf_out = await crawl_website_for_social_profiles("http://127.0.0.1/admin")
    assert ssrf_out.error_message is not None
    assert ssrf_out.pages_processed == 0

    pages_content = {
        "https://apexwp.example/robots.txt": (200, "User-agent: *\nSitemap: https://apexwp.example/sitemap.xml\n"),
        "https://apexwp.example/sitemap.xml": (
            200,
            '<?xml version="1.0" encoding="UTF-8"?><urlset><url><loc>https://apexwp.example/about</loc></url><url><loc>https://apexwp.example/broken-page</loc></url></urlset>',
        ),
        "https://apexwp.example/about": (
            200,
            "<html><head><title>About Apex</title></head><body><a href='https://www.youtube.com/@apexwaterproofing'>YouTube</a><a href='https://instagram.com/apexwp?utm_source=about'>IG</a></body></html>",
        ),
        "https://apexwp.example/contact": (
            200,
            "<html><head><title>Contact Apex</title></head><body><a href='https://instagram.com/apexwp'>IG Duplicate</a><a href='https://www.facebook.com/apexwaterproofing'>FB</a></body></html>",
        ),
        "https://apexwp.example/broken-page": (404, "Not Found"),
    }

    async def fake_ssrf_get(client, raw_url, **kwargs):
        if raw_url in pages_content:
            code, text = pages_content[raw_url]
            return raw_url, code, text, None if code < 400 else f"HTTP {code}"
        return raw_url, 404, "", "HTTP 404"

    homepage_html = (
        "<html><head><title>Apex Home</title></head>"
        "<body><footer><a href='/contact'>Contact</a></footer></body></html>"
    )

    with (
        patch(
            "app.scanner.website_crawler.validate_url_for_scan",
            return_value=ValidatedTarget(
                url="https://apexwp.example/",
                scheme="https",
                hostname="apexwp.example",
                port=443,
                resolved_ips=["93.184.216.34"],
            ),
        ),
        patch("app.scanner.website_crawler._ssrf_safe_get_text", side_effect=fake_ssrf_get),
    ):
        res = await crawl_website_for_social_profiles(
            "https://apexwp.example/",
            homepage_html=homepage_html,
            homepage_title="Apex Home",
            homepage_status=200,
            max_pages=10,
            max_depth=2,
        )

    assert res.pages_processed == 3  # homepage + /about + /contact
    assert res.failed_pages == 1  # /broken-page
    detected_norms = {(s.platform, s.normalized_url) for s in res.detected_socials}
    assert ("youtube", "https://www.youtube.com/@apexwaterproofing") in detected_norms
    assert ("instagram", "https://instagram.com/apexwp") in detected_norms
    assert ("facebook", "https://www.facebook.com/apexwaterproofing") in detected_norms
    # Duplicate Instagram link must be deduplicated to 1 entry
    assert sum(1 for s in res.detected_socials if s.platform == "instagram") == 1


@pytest.mark.asyncio(loop_scope="module")
async def test_audit_button_end_to_end_crawl_discovery_and_manual_correction(
    crawler_client_and_session,
) -> None:
    client, session_factory = crawler_client_and_session

    reg = await client.post(
        "/api/auth/register",
        json={
            "email": "auditor@crawltest.example.com",
            "full_name": "Crawl Auditor",
            "password": "StrongPassword123!",
            "organization_name": "Crawl Test Org",
        },
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # 1. Business with website (auto-discovers pages & social links when audited)
    biz_res = await client.post(
        "/api/businesses",
        headers=headers,
        json={
            "name": "Apex Waterproofing Services",
            "category": "Waterproofing",
            "city": "Pune",
            "country": "India",
            "website_url": "https://apexwp.example",
        },
    )
    assert biz_res.status_code == 201
    biz_id = biz_res.json()["id"]

    # 2. Business without website (marks crawl Unable to Complete gracefully)
    no_site_res = await client.post(
        "/api/businesses",
        headers=headers,
        json={
            "name": "Offline Plumber",
            "category": "Plumbing",
            "city": "Pune",
            "country": "India",
            "website_url": "",
        },
    )
    assert no_site_res.status_code == 201
    no_site_id = no_site_res.json()["id"]

    homepage_html = (
        "<html><head><title>Apex Home</title>"
        "<meta name='description' content='Apex Waterproofing in Pune'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'></head>"
        "<body><h1>Apex Waterproofing</h1><footer><a href='/contact'>Contact Us</a></footer></body></html>"
    )
    contact_html = (
        "<html><head><title>Contact Apex</title></head><body>"
        "<a href='https://www.instagram.com/apexwp_pune/'>IG</a>"
        "<a href='https://www.linkedin.com/company/apexwp-pune'>LinkedIn</a>"
        "<a href='https://facebook.com/sharer/sharer.php?u=https://apexwp.example'>Share</a>"
        "</body></html>"
    )

    fake_fetch = FetchResult(
        initial_url="https://apexwp.example",
        final_url="https://apexwp.example/",
        classification="HTTPS Website",
        status="completed",
        dns_resolved=True,
        resolved_ips=["93.184.216.34"],
        http_status=200,
        response_time_ms=110.0,
        robots_allowed=True,
        html_content=homepage_html,
        html_size_bytes=len(homepage_html.encode()),
        response_headers={"strict-transport-security": "max-age=31536000"},
        http_to_https_redirect=True,
    )

    async def fake_ssrf_get(client, raw_url, **kwargs):
        if raw_url.endswith("/contact"):
            return raw_url, 200, contact_html, None
        return raw_url, 404, "", "HTTP 404"

    class _FakeInspector:
        async def inspect(self, *, profile_url, username, business_name, business_website, **kwargs):
            # Unknown activity on Instagram -> must stay "Not Verified", NOT "Inactive"!
            return PlatformInspectionResult(
                platform="instagram" if "instagram" in profile_url else "linkedin",
                profile_url=profile_url,
                source="Public Profile Metadata",
                evidence_url=profile_url,
                verification_status="verified",
                status_label="Not Verified",
                profile_name="Apex Waterproofing",
                username=username,
                identity_match=True,
                activity_status="Not Verified",
                confidence=0.6,
                coverage=0.4,
            )

    with (
        patch("app.services.audit_runner.safe_fetch_website", return_value=fake_fetch),
        patch(
            "app.services.audit_runner.audit_ssl_and_headers",
            return_value=(
                {
                    "has_https": True,
                    "certificate_valid": True,
                    "hostname_match": True,
                    "http_to_https_redirect": True,
                    "security_headers": {},
                },
                [],
            ),
        ),
        patch(
            "app.scanner.website_crawler.validate_url_for_scan",
            return_value=ValidatedTarget(
                url="https://apexwp.example/",
                scheme="https",
                hostname="apexwp.example",
                port=443,
                resolved_ips=["93.184.216.34"],
            ),
        ),
        patch("app.scanner.website_crawler._ssrf_safe_get_text", side_effect=fake_ssrf_get),
        patch(
            "app.social.profile_manager.validate_url_for_scan",
            return_value=ValidatedTarget(
                url="https://instagram.com/apexwp_corrected",
                scheme="https",
                hostname="instagram.com",
                port=443,
                resolved_ips=["93.184.216.34"],
            ),
        ),
        patch("app.api.social.validate_url_for_scan"),
        patch("app.social.social_runner.get_platform_inspector", return_value=_FakeInspector()),
        patch(
            "app.social.social_runner.inspect_google_ads",
            return_value=AdAuditResult(
                platform="google_ads",
                source="Google Ads Transparency Center",
                evidence_url=None,
                verification_status="unverified",
                ad_status="No ads found in checked sources",
            ),
        ),
        patch(
            "app.social.social_runner.inspect_meta_ads",
            return_value=AdAuditResult(
                platform="meta_ads",
                source="Meta Ad Library",
                evidence_url=None,
                verification_status="unverified",
                ad_status="No ads found in checked sources",
            ),
        ),
    ):
        # Run integrated Audit twice -> preserves previous history and prevents duplicate profiles
        r1 = await client.post(f"/api/audits/{biz_id}/run", headers=headers)
        assert r1.status_code == 200
        assert r1.json()["crawl_status"] == "Completed"
        assert r1.json()["pages_processed"] == 2
        assert r1.json()["social_profiles_detected"] == 2

        r2 = await client.post(f"/api/audits/{biz_id}/run", headers=headers)
        assert r2.status_code == 200

        # Run Audit on business without website -> marks crawl Unable to Complete gracefully
        r_nosite = await client.post(f"/api/audits/{no_site_id}/run", headers=headers)
        assert r_nosite.status_code == 200
        assert r_nosite.json()["crawl_status"] == "Unable to Complete"

        # Check Social Media & Ads Audit endpoint returns discovery summary, crawled pages, history & profiles
        social_res = await client.get(f"/api/social/{biz_id}", headers=headers)
        assert social_res.status_code == 200
        s_data = social_res.json()
        assert s_data["crawl_summary"]["crawl_status"] == "Completed"
        assert s_data["crawl_summary"]["total_social_profiles_detected"] == 2
        assert len(s_data["crawled_pages"]) >= 2
        assert len(s_data["audit_history"]) == 2
        assert "score_diagnostics" in s_data
        assert len(s_data["score_diagnostics"]["reasons_for_lower_score"]) > 0
        assert "last_activity" in s_data["score_diagnostics"]
        assert len(s_data["score_diagnostics"]["unanalyzed_items"]) > 0
        assert s_data["score_diagnostics"]["potential_score_if_verified"] is not None
        assert len(s_data["score_diagnostics"]["client_pitch_summary"]) >= 2
        assert s_data["suggested_industry_preset"] == "b2b_services"
        assert "distributed_platform_scores" in s_data
        assert len(s_data["distributed_platform_scores"]) >= 7
        assert any(
            d["platform"] == "instagram" and d["raw_score"] > 0
            for d in s_data["distributed_platform_scores"]
        )
        # Unknown activity must NOT be marked Inactive
        for prof in s_data["profiles"]:
            assert prof["status_label"] != "Inactive"
            assert prof["source_page_url"] is not None

        # Test manual URL correction & ownership verification audit trail
        first_prof_id = s_data["profiles"][0]["profile_id"]
        patch_res = await client.patch(
            f"/api/social/{biz_id}/profiles/{first_prof_id}",
            headers=headers,
            json={
                "profile_url": "https://www.instagram.com/apexwp_verified/",
                "is_verified_match": True,
                "audit_notes": "Confirmed official handle with client.",
            },
        )
        assert patch_res.status_code == 200
        assert patch_res.json()["profile_url"] == "https://www.instagram.com/apexwp_verified"
        assert patch_res.json()["corrected_by_user_id"] is not None
        assert patch_res.json()["audit_notes"] == "Confirmed official handle with client."

        # Check No-Website business crawl summary & cross-platform missing social search
        nosite_social = await client.get(f"/api/social/{no_site_id}", headers=headers)
        assert nosite_social.status_code == 200
        assert nosite_social.json()["crawl_summary"]["crawl_status"] == "Unable to Complete"
        assert len(nosite_social.json()["platform_search_links"]) == 7

        with (
            patch(
                "app.social.platform_search._search_youtube_api",
                return_value=([], {"provider": "youtube_api", "status": "No Results", "error": None}),
            ),
            patch(
                "app.social.platform_search._search_google_cse",
                return_value=([], {"provider": "google_cse", "status": "No Results", "warning": None}),
            ),
            patch(
                "app.social.platform_search._probe_public_handle_candidates",
                return_value=[
                    {
                        "platform": "instagram",
                        "profile_url": "https://www.instagram.com/offlineplumberpune/",
                        "display_name": "Offline Plumber Pune",
                        "bio_snippet": "Plumbing services in Pune",
                        "identity_match": True,
                        "source": "Public Handle Verification",
                        "status": "Matched",
                    }
                ],
            ),
        ):
            search_res = await client.post(
                f"/api/social/{no_site_id}/search-platforms",
                headers=headers,
                json={"auto_save_matched": True, "probe_handles": True},
            )
        assert search_res.status_code == 200
        s_payload = search_res.json()
        assert len(s_payload["platform_search_links"]) == 7
        assert len(s_payload["candidates"]) == 1
        assert len(s_payload["auto_saved"]) == 1
        assert s_payload["auto_saved"][0]["platform"] == "instagram"

    # Verify normalized DB records directly
    async with session_factory() as db:
        jobs = (
            await db.execute(select(WebsiteCrawlJob).where(WebsiteCrawlJob.business_id == biz_id))
        ).scalars().all()
        assert len(jobs) == 2

        pages = (
            await db.execute(
                select(WebsiteCrawledPage).where(WebsiteCrawledPage.business_id == biz_id)
            )
        ).scalars().all()
        assert any(p.contains_social_links for p in pages)

        profs = (
            await db.execute(select(SocialProfile).where(SocialProfile.business_id == biz_id))
        ).scalars().all()
        assert len(profs) == 2  # deduplicated across 2 full runs

        hist = (
            await db.execute(
                select(SocialAuditHistory).where(SocialAuditHistory.business_id == biz_id)
            )
        ).scalars().all()
        assert len(hist) == 2
