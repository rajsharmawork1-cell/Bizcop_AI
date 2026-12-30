import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

_TMP_DB = Path(tempfile.gettempdir()) / "bizscope_test_social.db"
if _TMP_DB.exists():
    _TMP_DB.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DB.as_posix()}"
os.environ["EXPORT_STORAGE_DIR"] = str(Path(tempfile.gettempdir()) / "bizscope_test_social_exports")

from app.core.config import get_settings  # noqa: E402

get_settings.cache_clear()

from auth_test_helpers import disable_captcha_for_test  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.db.base import Base  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.social.advertising.meta_ads import AdAuditResult  # noqa: E402
from app.social.platform_detector import (  # noqa: E402
    detect_social_platform,
    extract_username_from_url,
    normalize_social_url,
)
from app.social.platforms.base import (  # noqa: E402
    PlatformInspectionResult,
    classify_activity_status,
)
from app.social.scoring_65 import (  # noqa: E402
    MAX_DIGITAL_PRESENCE_SCORE,
    calculate_digital_presence_score_65,
)
from app.social.social_recommendations import generate_social_recommendations  # noqa: E402

_social_engine = create_async_engine(f"sqlite+aiosqlite:///{_TMP_DB.as_posix()}", future=True)
_social_session_local = async_sessionmaker(
    _social_engine, class_=AsyncSession, expire_on_commit=False
)


async def _override_get_db():
    async with _social_session_local() as session:
        yield session


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def setup_social_db():
    app.dependency_overrides[get_db] = _override_get_db
    async with _social_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await disable_captcha_for_test(_social_engine)
    yield
    app.dependency_overrides.clear()
    await _social_engine.dispose()
    if _TMP_DB.exists():
        _TMP_DB.unlink()


def test_platform_detection_and_url_parsing() -> None:
    assert detect_social_platform("https://www.instagram.com/abc_waterproofing/") == "instagram"
    assert detect_social_platform("https://facebook.com/abcwaterproofing") == "facebook"
    assert detect_social_platform("https://www.linkedin.com/company/abc-waterproofing") == "linkedin"
    assert detect_social_platform("https://www.youtube.com/@abcwaterproofing") == "youtube"
    assert detect_social_platform("https://www.tiktok.com/@abc") == "tiktok"
    assert detect_social_platform("https://x.com/abc_co") == "x"
    assert detect_social_platform("https://pinterest.com/abc_co") == "pinterest"
    assert detect_social_platform("https://threads.net/@abc_co") == "other"

    assert extract_username_from_url("https://www.linkedin.com/company/abc-corp", "linkedin") == "abc-corp"
    assert extract_username_from_url("https://www.youtube.com/@abcchannel", "youtube") == "@abcchannel"
    assert normalize_social_url("instagram.com/test") == "https://instagram.com/test"
    assert normalize_social_url("javascript:alert(1)") is None


def test_activity_classification_and_65_point_scoring() -> None:
    now = datetime.now(timezone.utc)
    assert classify_activity_status(latest_post_date=now - timedelta(days=5), posts_30d=4, posts_90d=12) == "Active"
    assert classify_activity_status(latest_post_date=now - timedelta(days=50), posts_30d=0, posts_90d=2) == "Irregular"
    assert classify_activity_status(latest_post_date=now - timedelta(days=140), posts_30d=0, posts_90d=0) == "Inactive"
    assert classify_activity_status(latest_post_date=None, posts_30d=None, posts_90d=None) == "Not Verified"

    profiles = [
        PlatformInspectionResult(
            platform="instagram",
            profile_url="https://instagram.com/abc",
            source="Test",
            evidence_url="https://instagram.com/abc",
            verification_status="verified",
            status_label="Active",
            profile_name="ABC Waterproofing",
            profile_completeness_pct=100.0,
            identity_match=True,
            posts_30d=8,
            posts_90d=26,
            latest_post_date=now - timedelta(days=2),
            posting_frequency_per_week=2.1,
            activity_status="Active",
            followers_count=1500,
            confidence=0.9,
            coverage=0.9,
        ),
        PlatformInspectionResult(
            platform="facebook",
            profile_url="https://facebook.com/abc",
            source="Test",
            evidence_url="https://facebook.com/abc",
            verification_status="verified",
            status_label="Active",
            profile_completeness_pct=100.0,
            identity_match=True,
            activity_status="Active",
            confidence=0.8,
            coverage=0.8,
        ),
        PlatformInspectionResult(
            platform="youtube",
            profile_url="https://youtube.com/@abc",
            source="Test",
            evidence_url="https://youtube.com/@abc",
            verification_status="verified",
            status_label="Active",
            profile_completeness_pct=100.0,
            identity_match=True,
            activity_status="Active",
            confidence=0.85,
            coverage=0.8,
        ),
        PlatformInspectionResult(
            platform="linkedin",
            profile_url="https://linkedin.com/company/abc",
            source="Test",
            evidence_url="https://linkedin.com/company/abc",
            verification_status="verified",
            status_label="Active",
            profile_completeness_pct=100.0,
            identity_match=True,
            activity_status="Active",
            confidence=0.85,
            coverage=0.8,
        ),
    ]
    ads = [
        AdAuditResult(
            platform="meta_ads",
            source="Meta Ad Library API",
            evidence_url="https://facebook.com/ads/library",
            verification_status="verified",
            ad_status="Active ads found",
            identity_match=True,
            ads_count=2,
            confidence=0.9,
            coverage=0.9,
        )
    ]

    score = calculate_digital_presence_score_65(profile_results=profiles, ad_results=ads)
    assert score["maximum_score"] == MAX_DIGITAL_PRESENCE_SCORE == 65
    assert score["raw_score"] == 65.0
    assert score["display_score"] == 65  # Capped <= 65% out of 100%

    recs = generate_social_recommendations(
        business_name="ABC Waterproofing",
        profile_results=[
            PlatformInspectionResult(
                platform="instagram",
                profile_url="https://instagram.com/abc",
                source="Test",
                evidence_url="https://instagram.com/abc",
                verification_status="verified",
                status_label="Inactive",
                activity_status="Inactive",
                profile_completeness_pct=40.0,
                identity_match=False,
            )
        ],
        ad_results=[
            AdAuditResult(
                platform="meta_ads",
                source="Meta Ad Library API",
                evidence_url="https://facebook.com/ads/library",
                verification_status="verified",
                ad_status="No ads found in checked sources",
            )
        ],
    )
    codes = {r["code"] for r in recs}
    assert "INSTAGRAM_INACTIVE" in codes
    assert "NO_LINKEDIN_SUPPLIED" in codes
    assert "INSTAGRAM_IDENTITY_MISMATCH" in codes
    assert "META_ADS_NO_ADS" in codes


@pytest.mark.asyncio(loop_scope="module")
async def test_social_api_end_to_end(setup_social_db) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/auth/register",
            json={
                "email": "social@agency.example.com",
                "full_name": "Social Tester",
                "password": "StrongPassword123!",
                "organization_name": "Social Test Org",
            },
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        biz = await client.post(
            "/api/businesses",
            headers=headers,
            json={"name": "Pune Social Demo Biz", "category": "Waterproofing"},
        )
        assert biz.status_code == 201
        biz_id = biz.json()["id"]

        # Save social profile URLs (and verify SSRF blocks localhost URL)
        save_res = await client.post(
            f"/api/social/{biz_id}/profiles",
            headers=headers,
            json={
                "instagram": "https://www.instagram.com/example_wp/",
                "other": "http://127.0.0.1/private",
            },
        )
        assert save_res.status_code == 201
        assert len(save_res.json()["added"]) == 1
        assert save_res.json()["added"][0]["platform"] == "instagram"
        assert len(save_res.json()["invalid"]) == 1

        # Run social audit (mocked offline environment gracefully marks unable to verify/access without inventing)
        run_res = await client.post(f"/api/social/{biz_id}/run", headers=headers, json={})
        assert run_res.status_code == 200
        assert run_res.json()["maximum_score"] == 65
        assert 0 <= run_res.json()["display_score"] <= 65

        # Retrieve full social & ads dossier
        detail = await client.get(f"/api/social/{biz_id}", headers=headers)
        assert detail.status_code == 200
        assert detail.json()["score"]["maximum_score"] == 65
        assert detail.json()["platform_status_summary"]["facebook"] == "Not Provided"
        assert len(detail.json()["advertising_audits"]) == 5

        # Export Social PDF
        pdf = await client.post(f"/api/social/{biz_id}/export/pdf", headers=headers)
        assert pdf.status_code == 200
        assert pdf.content.startswith(b"%PDF-")

        # Delete retention data
        del_res = await client.delete(f"/api/social/{biz_id}/data", headers=headers)
        assert del_res.status_code == 200
        detail_after = await client.get(f"/api/social/{biz_id}", headers=headers)
        assert detail_after.json()["score"] is None
        assert detail_after.json()["profiles"] == []
