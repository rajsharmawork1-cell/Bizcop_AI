import tempfile
from pathlib import Path

import pytest
import pytest_asyncio
from auth_test_helpers import disable_captcha_for_test
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.rate_limit import auth_rate_limiter
from app.db.base import Base
from app.db.session import get_db
from app.main import app

_TMP_DB = Path(tempfile.gettempdir()) / "bizscope_test_security_center.db"


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def sec_client():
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

    auth_rate_limiter._buckets.clear()
    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    auth_rate_limiter._buckets.clear()
    app.dependency_overrides.clear()
    await test_engine.dispose()
    if _TMP_DB.exists():
        _TMP_DB.unlink()


@pytest.mark.asyncio(loop_scope="module")
async def test_security_analysis_and_monitoring_center(sec_client: AsyncClient) -> None:
    client = sec_client

    # 1. Register Root Admin
    reg = await client.post(
        "/api/auth/register",
        json={
            "email": "root.secmon@agency.example.com",
            "full_name": "Root SecMon",
            "password": "StrongPassword123!",
            "organization_name": "SecMon Org",
        },
    )
    assert reg.status_code == 201
    root_hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # Create Manager & Employee
    await client.post(
        "/api/admin/users",
        headers=root_hdr,
        json={
            "email": "emp.secmon@agency.example.com",
            "full_name": "SecMon Employee",
            "password": "StrongPassword123!",
            "role": "employee",
        },
    )
    await client.post(
        "/api/admin/users",
        headers=root_hdr,
        json={
            "email": "mgr.secmon@agency.example.com",
            "full_name": "SecMon Manager",
            "password": "StrongPassword123!",
            "role": "manager",
        },
    )

    emp_login = await client.post(
        "/api/auth/login",
        json={"email": "emp.secmon@agency.example.com", "password": "StrongPassword123!"},
    )
    assert emp_login.status_code == 200
    emp_token = emp_login.json()["access_token"]
    emp_hdr = {"Authorization": f"Bearer {emp_token}"}

    mgr_login = await client.post(
        "/api/auth/login",
        json={"email": "mgr.secmon@agency.example.com", "password": "StrongPassword123!"},
    )
    mgr_hdr = {"Authorization": f"Bearer {mgr_login.json()['access_token']}"}

    # 2. RBAC: Employee & Manager cannot access Admin Security Analysis
    assert (await client.get("/api/admin/security/overview", headers=emp_hdr)).status_code == 403
    assert (await client.get("/api/admin/security/overview", headers=mgr_hdr)).status_code == 403

    # 3. Trigger 3 failed logins -> creates SecurityEvent & High SecurityAlert
    for _ in range(3):
        fail_res = await client.post(
            "/api/auth/login",
            json={"email": "emp.secmon@agency.example.com", "password": "WrongPassword1!"},
        )
        assert fail_res.status_code == 401

    lh = await client.get("/api/admin/security/login-history", headers=root_hdr)
    assert lh.status_code == 200
    assert any(r["status"] == "FAILED" for r in lh.json())

    alerts_res = await client.get("/api/admin/security/alerts", headers=root_hdr)
    assert alerts_res.status_code == 200
    assert len(alerts_res.json()) >= 1
    alert_id = alerts_res.json()[0]["id"]

    # Acknowledge & resolve alert
    ack = await client.patch(
        f"/api/admin/security/alerts/{alert_id}",
        headers=root_hdr,
        json={"status": "RESOLVED", "investigation_notes": "Verified brute-force test"},
    )
    assert ack.status_code == 200
    assert ack.json()["status"] == "RESOLVED"

    # 4. Active Sessions & Backend Revocation
    sess_res = await client.get("/api/admin/security/sessions", headers=root_hdr)
    assert sess_res.status_code == 200
    emp_sessions = [s for s in sess_res.json() if s["user_name"] == "SecMon Employee"]
    assert len(emp_sessions) >= 1
    rev = await client.post(
        f"/api/admin/security/sessions/{emp_sessions[0]['id']}/revoke",
        headers=root_hdr,
    )
    assert rev.status_code == 200
    assert (await client.get("/api/auth/me", headers=emp_hdr)).status_code == 401

    # 5. Encrypted Backup & Vulnerability Scan & API Health
    bk = await client.post("/api/admin/security/database-backups/run", headers=root_hdr)
    assert bk.status_code == 200
    assert bk.json()["status"] == "SUCCESS"
    assert bk.json()["encrypted"] is True
    assert bk.json()["restoration_tested"] is True

    scan = await client.post("/api/admin/security/vulnerabilities/scan", headers=root_hdr)
    assert scan.status_code == 200
    assert scan.json()["status"] == "COMPLETED"

    api_h = await client.get("/api/admin/security/api-health", headers=root_hdr)
    assert api_h.status_code == 200
    assert len(api_h.json()["integrations"]) >= 5

    ov = await client.get("/api/admin/security/overview", headers=root_hdr)
    assert ov.status_code == 200
    assert 0 <= ov.json()["security_health"]["overall_score"] <= 100

    # 6. Emergency Lockdown (Root Admin only)
    lock_res = await client.post(
        "/api/admin/security/lockdown/activate",
        headers=root_hdr,
        json={"reason": "Suspected credential stuffing"},
    )
    assert lock_res.status_code == 200
    assert lock_res.json()["emergency_lockdown"] is True

    # Ordinary employee cannot log in during lockdown, Root Admin still has access
    blocked_login = await client.post(
        "/api/auth/login",
        json={"email": "emp.secmon@agency.example.com", "password": "StrongPassword123!"},
    )
    assert blocked_login.status_code == 403
    assert (await client.get("/api/auth/me", headers=root_hdr)).status_code == 200

    unlock_res = await client.post("/api/admin/security/lockdown/deactivate", headers=root_hdr)
    assert unlock_res.status_code == 200
    assert unlock_res.json()["emergency_lockdown"] is False
