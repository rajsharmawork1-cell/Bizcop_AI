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

_TMP_DB = Path(tempfile.gettempdir()) / "bizscope_test_admin_users.db"


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def admin_mgmt_client():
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
async def test_complete_admin_only_user_management(admin_mgmt_client: AsyncClient) -> None:
    client = admin_mgmt_client

    # First org registration creates Root Admin; Root then creates an Additional Org Admin
    root_reg = await client.post(
        "/api/auth/register",
        json={
            "email": "rootowner@bizscope.example.com",
            "full_name": "Root Owner",
            "password": "StrongPassword123!",
            "organization_name": "Primary Org",
        },
    )
    assert root_reg.status_code == 201
    root_headers = {"Authorization": f"Bearer {root_reg.json()['access_token']}"}
    root_id = root_reg.json()["user"]["id"]

    add_admin = await client.post(
        "/api/admin/users",
        headers=root_headers,
        json={
            "email": "orgadmin@bizscope.example.com",
            "full_name": "Org Admin",
            "password": "StrongPassword123!",
            "role": "admin",
            "job_title": "Operations Admin",
        },
    )
    assert add_admin.status_code == 201
    admin_login = await client.post(
        "/api/auth/login",
        json={"email": "orgadmin@bizscope.example.com", "password": "StrongPassword123!"},
    )
    assert admin_login.status_code == 200
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

    # 1. Admin creates a Manager and an Employee
    mgr_res = await client.post(
        "/api/admin/users",
        headers=admin_headers,
        json={
            "email": "teammanager@bizscope.example.com",
            "full_name": "Priya Nair",
            "password": "StrongPassword123!",
            "role": "manager",
            "phone": "+91-9822001122",
            "job_title": "Sales Manager",
            "department": "Sales",
        },
    )
    assert mgr_res.status_code == 201
    mgr_id = mgr_res.json()["id"]

    emp_res = await client.post(
        "/api/admin/users",
        headers=admin_headers,
        json={
            "email": "emp1@bizscope.example.com",
            "full_name": "Rohan Kulkarni",
            "password": "StrongPassword123!",
            "role": "employee",
            "phone": "+91-9822003344",
            "job_title": "Junior Analyst",
            "department": "Discovery",
            "reporting_manager_id": mgr_id,
        },
    )
    assert emp_res.status_code == 201
    emp_id = emp_res.json()["id"]

    # Manager CANNOT access Admin user-management mutation endpoints (Admin-only!)
    mgr_login = await client.post(
        "/api/auth/login",
        json={"email": "teammanager@bizscope.example.com", "password": "StrongPassword123!"},
    )
    mgr_headers = {"Authorization": f"Bearer {mgr_login.json()['access_token']}"}
    assert (
        await client.post(
            f"/api/admin/users/{emp_id}/deactivate",
            headers=mgr_headers,
            json={"reason": "Unauthorized"},
        )
    ).status_code == 403

    # 2 & 3. Edit employee information, change designation, assign manager, change role
    upd_res = await client.patch(
        f"/api/admin/users/{emp_id}",
        headers=admin_headers,
        json={
            "full_name": "Rohan S. Kulkarni",
            "phone": "+91-9900112233",
            "job_title": "Senior SEO & Lead Specialist",
            "department": "Digital Growth",
            "location": "Pune, IN",
            "reporting_manager_id": mgr_id,
            "role": "manager",
            "reason": "Annual promotion",
        },
    )
    assert upd_res.status_code == 200
    assert upd_res.json()["full_name"] == "Rohan S. Kulkarni"
    assert upd_res.json()["phone"] == "+91-9900112233"
    assert upd_res.json()["job_title"] == "Senior SEO & Lead Specialist"
    assert upd_res.json()["role"] == "manager"

    # 4. Manage Permissions
    cat_res = await client.get("/api/admin/permissions/catalog", headers=admin_headers)
    assert cat_res.status_code == 200
    assert len(cat_res.json()["catalog"]) >= 6

    perm_res = await client.patch(
        f"/api/admin/users/{emp_id}/permissions",
        headers=admin_headers,
        json={
            "permissions": ["discover_businesses", "run_audits", "export_reports"],
            "reason": "Scoped permissions",
        },
    )
    assert perm_res.status_code == 200
    assert perm_res.json()["has_custom_permissions"] is True
    assert set(perm_res.json()["permissions"]) == {
        "discover_businesses",
        "run_audits",
        "export_reports",
    }

    # Admin still CANNOT touch Root Admin permissions or deactivate Root Admin
    assert (
        await client.patch(
            f"/api/admin/users/{root_id}/permissions",
            headers=admin_headers,
            json={"permissions": ["view_monitoring"]},
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/admin/users/{root_id}/deactivate",
            headers=admin_headers,
            json={"reason": "Should fail"},
        )
    ).status_code == 403

    # 5. Reset password & test login + logout
    rp_res = await client.post(
        f"/api/admin/users/{emp_id}/reset-password",
        headers=admin_headers,
        json={"new_password": "NewStrongPassword99!"},
    )
    assert rp_res.status_code == 200

    emp_login = await client.post(
        "/api/auth/login",
        json={"email": "emp1@bizscope.example.com", "password": "NewStrongPassword99!"},
    )
    assert emp_login.status_code == 200
    emp_headers = {"Authorization": f"Bearer {emp_login.json()['access_token']}"}
    assert (await client.post("/api/auth/logout", headers=emp_headers)).status_code == 200

    # 6. Deactivate & Reactivate account
    deact_res = await client.post(
        f"/api/admin/users/{emp_id}/deactivate",
        headers=admin_headers,
        json={"reason": "Contract paused"},
    )
    assert deact_res.status_code == 200
    assert deact_res.json()["account_status"] == "DEACTIVATED"
    assert deact_res.json()["is_active"] is False

    # Existing token rejected and new login rejected while deactivated
    assert (await client.get("/api/auth/me", headers=emp_headers)).status_code == 401
    assert (
        await client.post(
            "/api/auth/login",
            json={"email": "emp1@bizscope.example.com", "password": "NewStrongPassword99!"},
        )
    ).status_code == 403

    act_res = await client.post(
        f"/api/admin/users/{emp_id}/activate",
        headers=admin_headers,
        json={"reason": "Contract resumed"},
    )
    assert act_res.status_code == 200
    assert act_res.json()["account_status"] == "ACTIVE"
    assert act_res.json()["is_active"] is True

    # 7. Block & Unblock account
    blk_res = await client.post(
        f"/api/admin/users/{emp_id}/block",
        headers=admin_headers,
        json={"reason": "Security lock"},
    )
    assert blk_res.status_code == 200
    assert blk_res.json()["account_status"] == "BLOCKED"
    unblk_res = await client.post(
        f"/api/admin/users/{emp_id}/unblock",
        headers=admin_headers,
        json={"reason": "Cleared"},
    )
    assert unblk_res.status_code == 200
    assert unblk_res.json()["account_status"] == "ACTIVE"

    # 8. Admin views Team Login & Logout History (excluding Root Admin!)
    login_hist_res = await client.get("/api/admin/team-login-history", headers=admin_headers)
    assert login_hist_res.status_code == 200
    login_rows = login_hist_res.json()
    assert any(r["action"] == "user.login" and r["user_id"] == emp_id for r in login_rows)
    assert any(r["action"] == "user.logout" and r["user_id"] == emp_id for r in login_rows)
    assert not any(r["user_id"] == root_id for r in login_rows)

    # 9. Admin tracks Job Role, Designation, Permission & Account Status Changes (excluding Root Admin!)
    role_chg_res = await client.get("/api/admin/role-changes", headers=admin_headers)
    assert role_chg_res.status_code == 200
    chg_actions = {r["action_type"] for r in role_chg_res.json()}
    assert "ROLE_CHANGED" in chg_actions
    assert "DESIGNATION_CHANGED" in chg_actions
    assert "PERMISSIONS_UPDATED" in chg_actions
    assert "USER_DEACTIVATED" in chg_actions
    assert "USER_ACTIVATED" in chg_actions
    assert "USER_BLOCKED" in chg_actions
    assert "USER_UNBLOCKED" in chg_actions
