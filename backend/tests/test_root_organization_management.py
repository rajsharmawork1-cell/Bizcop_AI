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

_TMP_DB = Path(tempfile.gettempdir()) / "bizscope_test_root_org_mgmt.db"


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def org_mgmt_client():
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
async def test_only_root_admin_can_create_and_manage_organizations(
    org_mgmt_client: AsyncClient,
) -> None:
    client = org_mgmt_client

    # 1. Before any Root Admin exists, public registration status is open
    st_before = await client.get("/api/auth/registration-status")
    assert st_before.status_code == 200
    assert st_before.json()["public_registration_open"] is True
    assert st_before.json()["root_admin_initialized"] is False

    # 2. First registration initializes Root Admin & Primary Org
    reg = await client.post(
        "/api/auth/register",
        json={
            "email": "root.org@agency.example.com",
            "full_name": "Platform Root Admin",
            "password": "StrongPassword123!",
            "organization_name": "Platform HQ",
        },
    )
    assert reg.status_code == 201
    assert reg.json()["user"]["is_root_admin"] is True
    root_org_id = reg.json()["user"]["organization_id"]
    root_hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # 3. Once Root Admin exists, public registration is closed & rejected with 403
    st_after = await client.get("/api/auth/registration-status")
    assert st_after.status_code == 200
    assert st_after.json()["public_registration_open"] is False
    assert st_after.json()["root_admin_initialized"] is True

    public_attempt = await client.post(
        "/api/auth/register",
        json={
            "email": "rogue@outside.example.com",
            "full_name": "Outside User",
            "password": "StrongPassword123!",
            "organization_name": "Rogue Org",
        },
    )
    assert public_attempt.status_code == 403

    # 4. Root Admin provisions a second Organization Account via Organization Management
    create_org2 = await client.post(
        "/api/admin/organizations",
        headers=root_hdr,
        json={
            "organization_name": "Client Agency Pune",
            "admin_full_name": "Agency Admin",
            "admin_email": "admin@clientpune.example.com",
            "admin_password": "StrongPassword123!",
            "plan_name": "pro",
            "monthly_audit_limit": 2000,
            "monthly_discovery_limit": 5000,
            "brand_name": "Client Agency Reports",
        },
    )
    assert create_org2.status_code == 201
    org2_data = create_org2.json()
    org2_id = org2_data["organization"]["id"]
    assert org2_data["organization"]["plan_name"] == "pro"
    assert org2_data["admin_user"]["email"] == "admin@clientpune.example.com"

    # 5. Additional Admin, Manager, and Employee are ALL blocked (403) from Organization Management
    login_org2_admin = await client.post(
        "/api/auth/login",
        json={"email": "admin@clientpune.example.com", "password": "StrongPassword123!"},
    )
    assert login_org2_admin.status_code == 200
    assert login_org2_admin.json()["user"]["is_root_admin"] is False
    admin2_hdr = {"Authorization": f"Bearer {login_org2_admin.json()['access_token']}"}

    mgr_res = await client.post(
        "/api/admin/users",
        headers=admin2_hdr,
        json={
            "email": "mgr@clientpune.example.com",
            "full_name": "Pune Manager",
            "password": "StrongPassword123!",
            "role": "manager",
        },
    )
    assert mgr_res.status_code == 201
    mgr_login = await client.post(
        "/api/auth/login",
        json={"email": "mgr@clientpune.example.com", "password": "StrongPassword123!"},
    )
    mgr_hdr = {"Authorization": f"Bearer {mgr_login.json()['access_token']}"}

    for blocked_hdr in (admin2_hdr, mgr_hdr):
        assert (await client.get("/api/admin/organizations", headers=blocked_hdr)).status_code == 403
        assert (
            await client.post(
                "/api/admin/organizations",
                headers=blocked_hdr,
                json={
                    "organization_name": "Unauthorized Org",
                    "admin_full_name": "Fake Admin",
                    "admin_email": "fake@unauth.example.com",
                    "admin_password": "StrongPassword123!",
                },
            )
        ).status_code == 403
        assert (
            await client.patch(
                f"/api/admin/organizations/{org2_id}",
                headers=blocked_hdr,
                json={"plan_name": "enterprise"},
            )
        ).status_code == 403
        assert (
            await client.delete(f"/api/admin/organizations/{org2_id}", headers=blocked_hdr)
        ).status_code == 403

    # 6. Root Admin lists, updates, protects Primary Root Org, and deletes Secondary Org
    listed = await client.get("/api/admin/organizations", headers=root_hdr)
    assert listed.status_code == 200
    assert len(listed.json()) == 2

    upd = await client.patch(
        f"/api/admin/organizations/{org2_id}",
        headers=root_hdr,
        json={
            "plan_name": "enterprise",
            "subscription_status": "active",
            "monthly_audit_limit": 10000,
        },
    )
    assert upd.status_code == 200
    assert upd.json()["plan_name"] == "enterprise"
    assert upd.json()["monthly_audit_limit"] == 10000

    # Primary Root Admin org cannot be deleted
    del_root_org = await client.delete(f"/api/admin/organizations/{root_org_id}", headers=root_hdr)
    assert del_root_org.status_code == 403

    # Secondary org can be deleted cleanly by Root Admin
    del_org2 = await client.delete(f"/api/admin/organizations/{org2_id}", headers=root_hdr)
    assert del_org2.status_code == 200
    listed_after = await client.get("/api/admin/organizations", headers=root_hdr)
    assert len(listed_after.json()) == 1
