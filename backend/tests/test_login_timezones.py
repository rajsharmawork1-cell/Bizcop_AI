import tempfile
from pathlib import Path

import pytest
import pytest_asyncio
from auth_test_helpers import disable_captcha_for_test
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.session import get_db
from app.main import app

_TMP_DB = Path(tempfile.gettempdir()) / "bizscope_test_login_timezones.db"


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def tz_client():
    if _TMP_DB.exists():
        _TMP_DB.unlink()

    test_engine = create_async_engine(f"sqlite+aiosqlite:///{_TMP_DB.as_posix()}", future=True)
    session_local = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await disable_captcha_for_test(test_engine)

    async def override_get_db():
        async with session_local() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()
    await test_engine.dispose()
    if _TMP_DB.exists():
        _TMP_DB.unlink()


@pytest.mark.asyncio(loop_scope="module")
async def test_team_login_history_saved_in_ist_and_tracks_client_timezone(
    tz_client: AsyncClient,
) -> None:
    client = tz_client

    reg = await client.post(
        "/api/auth/register",
        headers={"X-Client-Timezone": "Asia/Kolkata"},
        json={
            "email": "root.tz@agency.example.com",
            "full_name": "Root TZ Admin",
            "password": "StrongPassword123!",
            "organization_name": "TZ Agency",
        },
    )
    assert reg.status_code == 201
    assert reg.json()["user"]["last_login_at"].endswith("+05:30")
    root_hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    emp_res = await client.post(
        "/api/admin/users",
        headers=root_hdr,
        json={
            "email": "remote.emp@agency.example.com",
            "full_name": "Remote Employee",
            "password": "StrongPassword123!",
            "role": "employee",
        },
    )
    assert emp_res.status_code == 201

    # Employee logs in from New York timezone
    ny_login = await client.post(
        "/api/auth/login",
        headers={"X-Client-Timezone": "America/New_York"},
        json={
            "email": "remote.emp@agency.example.com",
            "password": "StrongPassword123!",
        },
    )
    assert ny_login.status_code == 200
    assert ny_login.json()["user"]["last_login_at"].endswith("+05:30")
    emp_hdr = {
        "Authorization": f"Bearer {ny_login.json()['access_token']}",
        "X-Client-Timezone": "Europe/London",
    }

    # Employee logs out from London timezone
    lon_logout = await client.post("/api/auth/logout", headers=emp_hdr)
    assert lon_logout.status_code == 200

    # Invalid timezone falls back gracefully to Asia/Kolkata
    bad_tz_login = await client.post(
        "/api/auth/login",
        headers={"X-Client-Timezone": "Mars/Olympus_Mons"},
        json={
            "email": "remote.emp@agency.example.com",
            "password": "StrongPassword123!",
        },
    )
    assert bad_tz_login.status_code == 200

    team_hist = await client.get("/api/admin/team-login-history", headers=root_hdr)
    assert team_hist.status_code == 200
    rows = team_hist.json()
    assert len(rows) >= 4

    for row in rows:
        assert row["saved_timezone"] == "Asia/Kolkata"
        assert row["created_at"].endswith("+05:30")
        assert row["ist_time"] and "IST" in row["ist_time"]
        assert row["login_timezone"]
        assert row["login_local_time"]

    ny_rows = [r for r in rows if r["login_timezone"] == "America/New_York" and r["action"] == "user.login"]
    lon_rows = [r for r in rows if r["login_timezone"] == "Europe/London" and r["action"] == "user.logout"]
    fallback_rows = [
        r for r in rows if r["user_email"] == "remote.emp@agency.example.com" and r["login_timezone"] == "Asia/Kolkata"
    ]
    assert len(ny_rows) == 1
    assert len(lon_rows) == 1
    assert len(fallback_rows) == 1

    sys_hist = await client.get("/api/admin/login-history", headers=root_hdr)
    assert sys_hist.status_code == 200
    assert all(r["saved_timezone"] == "Asia/Kolkata" and r["created_at"].endswith("+05:30") for r in sys_hist.json())
