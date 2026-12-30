import tempfile
from pathlib import Path

import pytest
import pytest_asyncio
from auth_test_helpers import disable_captcha_for_test
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.profile_crypto import decode_value
from app.core.totp import compute_totp_code
from app.db.base import Base
from app.db.session import get_db
from app.main import _ensure_business_monitoring_columns_sync, app
from app.models.auth import AdminHierarchy, AdministrativeAuditLog, User
from app.services.admin_governance import RootAdminProtectionError

_TMP_GOV_DB = Path(tempfile.gettempdir()) / "bizscope_test_root_governance.db"


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def gov_client_and_sessionmaker():
    if _TMP_GOV_DB.exists():
        _TMP_GOV_DB.unlink()

    gov_engine = create_async_engine(
        f"sqlite+aiosqlite:///{_TMP_GOV_DB.as_posix()}",
        future=True,
    )
    gov_session_local = async_sessionmaker(
        bind=gov_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )

    async with gov_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_ensure_business_monitoring_columns_sync)
    await disable_captcha_for_test(gov_engine)

    async def override_get_db():
        async with gov_session_local() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client, gov_session_local
    finally:
        app.dependency_overrides.clear()
        await gov_engine.dispose()
        if _TMP_GOV_DB.exists():
            _TMP_GOV_DB.unlink()


@pytest.mark.asyncio(loop_scope="module")
async def test_root_admin_hierarchy_and_14_security_requirements(
    gov_client_and_sessionmaker,
) -> None:
    client, session_factory = gov_client_and_sessionmaker

    # Initial registration establishes the single protected ROOT_ADMIN
    reg_root = await client.post(
        "/api/auth/register",
        json={
            "email": "root@bizscope.example.com",
            "full_name": "Root Owner",
            "password": "StrongPassword123!",
            "organization_name": "BizScope Governance HQ",
        },
    )
    assert reg_root.status_code == 201
    root_user = reg_root.json()["user"]
    assert root_user["is_root_admin"] is True
    assert root_user["admin_level"] == "ROOT_ADMIN"
    root_id = root_user["id"]
    root_headers = {"Authorization": f"Bearer {reg_root.json()['access_token']}"}

    # Test 1: Root Admin can create Additional Admins
    create_admin_1 = await client.post(
        "/api/admin/users",
        headers=root_headers,
        json={
            "full_name": "Additional Admin One",
            "email": "admin1@bizscope.example.com",
            "password": "StrongPassword123!",
            "role": "admin",
            "job_title": "Operations Admin",
            "department": "Governance",
        },
    )
    assert create_admin_1.status_code == 201
    admin1_id = create_admin_1.json()["id"]
    assert create_admin_1.json()["admin_level"] == "ADMIN"

    create_admin_2 = await client.post(
        "/api/admin/users",
        headers=root_headers,
        json={
            "full_name": "Additional Admin Two",
            "email": "admin2@bizscope.example.com",
            "password": "StrongPassword123!",
            "role": "admin",
        },
    )
    assert create_admin_2.status_code == 201
    admin2_id = create_admin_2.json()["id"]

    # Create a manager and employee via Root Admin as well
    create_mgr = await client.post(
        "/api/admin/users",
        headers=root_headers,
        json={
            "full_name": "Sales Manager",
            "email": "mgr@bizscope.example.com",
            "password": "StrongPassword123!",
            "role": "manager",
        },
    )
    assert create_mgr.status_code == 201
    mgr_id = create_mgr.json()["id"]

    create_emp = await client.post(
        "/api/admin/users",
        headers=root_headers,
        json={
            "full_name": "Field Employee",
            "email": "emp@bizscope.example.com",
            "password": "StrongPassword123!",
            "role": "employee",
            "reporting_manager_id": mgr_id,
        },
    )
    assert create_emp.status_code == 201
    emp_id = create_emp.json()["id"]

    # Log in Additional Admin 1
    login_admin1 = await client.post(
        "/api/auth/login",
        json={"email": "admin1@bizscope.example.com", "password": "StrongPassword123!"},
    )
    assert login_admin1.status_code == 200
    assert login_admin1.json()["user"]["is_root_admin"] is False
    assert login_admin1.json()["user"]["admin_level"] == "ADMIN"
    admin1_headers = {"Authorization": f"Bearer {login_admin1.json()['access_token']}"}

    # Test 2: Additional Admin CANNOT create another Admin
    forbidden_create_admin = await client.post(
        "/api/admin/users",
        headers=admin1_headers,
        json={
            "full_name": "Rogue Admin",
            "email": "rogue@bizscope.example.com",
            "password": "StrongPassword123!",
            "role": "admin",
        },
    )
    assert forbidden_create_admin.status_code == 403

    # Additional Admin CAN create employees/managers and promote employee -> manager
    emp2_by_admin = await client.post(
        "/api/admin/users",
        headers=admin1_headers,
        json={
            "full_name": "Analyst Two",
            "email": "emp2@bizscope.example.com",
            "password": "StrongPassword123!",
            "role": "employee",
            "reporting_manager_id": mgr_id,
        },
    )
    assert emp2_by_admin.status_code == 201
    promote_emp2 = await client.patch(
        f"/api/admin/users/{emp2_by_admin.json()['id']}/role",
        headers=admin1_headers,
        json={"role": "manager", "job_title": "Lead Auditor"},
    )
    assert promote_emp2.status_code == 200
    assert promote_emp2.json()["role"] == "manager"

    # Cannot promote employee to admin as Additional Admin
    assert (
        await client.patch(
            f"/api/admin/users/{emp_id}/role",
            headers=admin1_headers,
            json={"role": "admin"},
        )
    ).status_code == 403

    # Test 3: Additional Admin CANNOT block the Root Admin
    assert (
        await client.post(
            f"/api/admin/users/{root_id}/block",
            headers=admin1_headers,
            json={"reason": "Attempted takeover"},
        )
    ).status_code == 403

    # Test 4 & 13: Additional Admin CANNOT delete Root Admin, nor can Root Admin delete themselves
    assert (
        await client.delete(f"/api/admin/users/{root_id}", headers=admin1_headers)
    ).status_code == 403
    assert (
        await client.delete(f"/api/admin/users/{root_id}", headers=root_headers)
    ).status_code == 403

    # Test 5: Additional Admin CANNOT change Root Admin permissions or platform security settings
    assert (
        await client.patch(
            f"/api/admin/users/{root_id}/role",
            headers=admin1_headers,
            json={"role": "employee", "is_active": False},
        )
    ).status_code == 403
    assert (
        await client.put(
            "/api/admin/security-settings",
            headers=admin1_headers,
            json={"password_min_length": 12},
        )
    ).status_code == 403

    # Test 6: Additional Admin CANNOT block or delete another Admin
    assert (
        await client.post(
            f"/api/admin/users/{admin2_id}/block",
            headers=admin1_headers,
            json={"reason": "Unauthorized block"},
        )
    ).status_code == 403
    assert (
        await client.delete(f"/api/admin/users/{admin2_id}", headers=admin1_headers)
    ).status_code == 403

    # Verify Root Admin MFA setup + login enforcement
    mfa_setup = await client.post("/api/admin/root/mfa/setup", headers=root_headers)
    assert mfa_setup.status_code == 200
    secret = mfa_setup.json()["secret"]
    bad_mfa = await client.post(
        "/api/admin/root/mfa/verify", headers=root_headers, json={"code": "000000"}
    )
    assert bad_mfa.status_code == 400
    good_code = compute_totp_code(secret)
    assert (
        await client.post(
            "/api/admin/root/mfa/verify", headers=root_headers, json={"code": good_code}
        )
    ).status_code == 200

    # Root login fails without MFA code once enabled, succeeds with TOTP code
    assert (
        await client.post(
            "/api/auth/login",
            json={"email": "root@bizscope.example.com", "password": "StrongPassword123!"},
        )
    ).status_code == 401
    assert (
        await client.post(
            "/api/auth/login",
            json={
                "email": "root@bizscope.example.com",
                "password": "StrongPassword123!",
                "mfa_code": compute_totp_code(secret),
            },
        )
    ).status_code == 200

    # Test 7: Root Admin CAN block an Additional Admin
    # Also Test 9 & 10: Blocking revokes active sessions and blocked user cannot access protected APIs
    login_admin2 = await client.post(
        "/api/auth/login",
        json={"email": "admin2@bizscope.example.com", "password": "StrongPassword123!"},
    )
    assert login_admin2.status_code == 200
    admin2_headers = {"Authorization": f"Bearer {login_admin2.json()['access_token']}"}
    assert (await client.get("/api/auth/me", headers=admin2_headers)).status_code == 200

    block_admin2 = await client.post(
        f"/api/admin/users/{admin2_id}/block",
        headers=root_headers,
        json={"reason": "Security investigation"},
    )
    assert block_admin2.status_code == 200
    assert block_admin2.json()["account_status"] == "BLOCKED"

    # Existing JWT session for admin2 is immediately revoked!
    assert (await client.get("/api/auth/me", headers=admin2_headers)).status_code == 401
    assert (await client.get("/api/businesses", headers=admin2_headers)).status_code == 401
    # New login for blocked user is rejected!
    blocked_login = await client.post(
        "/api/auth/login",
        json={"email": "admin2@bizscope.example.com", "password": "StrongPassword123!"},
    )
    assert blocked_login.status_code == 403

    # Test 8: Root Admin CAN block employees and managers, and unblock preserves records
    login_emp = await client.post(
        "/api/auth/login",
        json={"email": "emp@bizscope.example.com", "password": "StrongPassword123!"},
    )
    emp_headers = {"Authorization": f"Bearer {login_emp.json()['access_token']}"}
    assert (await client.get("/api/auth/me", headers=emp_headers)).status_code == 200

    assert (
        await client.post(
            f"/api/admin/users/{emp_id}/block",
            headers=root_headers,
            json={"reason": "Leave of absence"},
        )
    ).status_code == 200
    assert (await client.get("/api/auth/me", headers=emp_headers)).status_code == 401
    assert (
        await client.post(
            f"/api/admin/users/{mgr_id}/block",
            headers=root_headers,
            json={"reason": "Audit freeze"},
        )
    ).status_code == 200

    assert (
        await client.post(
            f"/api/admin/users/{emp_id}/unblock",
            headers=root_headers,
            json={"reason": "Returned to duty"},
        )
    ).status_code == 200

    # Test 11 & 12: All administrative actions are recorded; Ordinary Admins cannot view, modify, or delete audit history
    assert (await client.get("/api/admin/audit-history", headers=admin1_headers)).status_code == 403
    assert (await client.get("/api/admin/login-history", headers=admin1_headers)).status_code == 403
    assert (
        await client.delete("/api/admin/audit-history", headers=admin1_headers)
    ).status_code == 403
    assert (
        await client.patch("/api/admin/audit-history", headers=admin1_headers)
    ).status_code == 403
    assert (
        await client.delete("/api/admin/audit-history", headers=root_headers)
    ).status_code == 403

    audit_resp = await client.get("/api/admin/audit-history", headers=root_headers)
    assert audit_resp.status_code == 200
    events = audit_resp.json()["audit_events"]
    action_types = {e["action_type"] for e in events}
    assert "ROOT_ADMIN_INITIALIZED" in action_types
    assert "ADMIN_CREATED" in action_types
    assert "USER_BLOCKED" in action_types
    assert "USER_UNBLOCKED" in action_types
    assert "ROLE_CHANGED" in action_types
    assert "ROOT_MFA_ENABLED" in action_types

    status_history = audit_resp.json()["account_status_history"]
    assert any(s["new_status"] == "BLOCKED" for s in status_history)
    assert any(s["new_status"] == "ACTIVE" for s in status_history)

    login_hist = await client.get("/api/admin/login-history", headers=root_headers)
    assert login_hist.status_code == 200
    assert len(login_hist.json()) >= 3

    # Test 14: Database-level AND ORM-level enforcement against audit log tampering & Root Admin deletion
    async with session_factory() as db:
        first_log = (
            await db.execute(text("SELECT id FROM administrative_audit_logs LIMIT 1"))
        ).first()
        assert first_log is not None
        log_id = first_log[0]

        # SQLite trigger prevents raw SQL UPDATE / DELETE on administrative_audit_logs
        with pytest.raises(IntegrityError):
            await db.execute(
                text("UPDATE administrative_audit_logs SET reason = 'tampered' WHERE id = :lid"),
                {"lid": log_id},
            )
            await db.commit()
        await db.rollback()

        with pytest.raises(IntegrityError):
            await db.execute(
                text("DELETE FROM administrative_audit_logs WHERE id = :lid"),
                {"lid": log_id},
            )
            await db.commit()
        await db.rollback()

        # SQLite trigger prevents raw SQL DELETE on Root Admin row in users & admin_hierarchy
        with pytest.raises(IntegrityError):
            await db.execute(delete(User).where(User.id == root_id))
            await db.commit()
        await db.rollback()

        with pytest.raises(IntegrityError):
            await db.execute(
                delete(AdminHierarchy).where(AdminHierarchy.user_id == root_id)
            )
            await db.commit()
        await db.rollback()

        # SQLAlchemy ORM before_flush listener blocks programmatic mutation of audit log & Root Admin deletion
        root_row = (await db.execute(text("SELECT id, mfa_secret_encrypted FROM users WHERE id = :uid"), {"uid": root_id})).first()
        assert root_row is not None
        assert root_row[1] is not None
        assert decode_value(root_row[1]) == secret

        from sqlalchemy import select as sa_select

        log_obj = (
            await db.execute(
                sa_select(AdministrativeAuditLog).where(AdministrativeAuditLog.id == log_id)
            )
        ).scalar_one()
        log_obj.reason = "ORM tamper attempt"
        with pytest.raises(RootAdminProtectionError):
            await db.flush()
        await db.rollback()

        root_obj = (await db.execute(sa_select(User).where(User.id == root_id))).scalar_one()
        await db.delete(root_obj)
        with pytest.raises(RootAdminProtectionError):
            await db.flush()
        await db.rollback()

        # Confirm update query fails silently/protected too
        with pytest.raises(IntegrityError):
            await db.execute(
                update(AdministrativeAuditLog)
                .where(AdministrativeAuditLog.id == log_id)
                .values(reason="SQLAlchemy update attempt")
            )
            await db.commit()
        await db.rollback()

    # Verify Root Admin can also delete an Additional Admin according to retention policy
    del_admin2 = await client.delete(f"/api/admin/users/{admin2_id}", headers=root_headers)
    assert del_admin2.status_code == 200
    assert del_admin2.json()["deleted"] is True

    # Verify only Root Admin can authorize Root Admin ownership transfer
    assert (
        await client.post(
            "/api/admin/root/transfer",
            headers=admin1_headers,
            json={"target_user_id": admin1_id, "password": "StrongPassword123!"},
        )
    ).status_code == 403
    transfer_resp = await client.post(
        "/api/admin/root/transfer",
        headers=root_headers,
        json={
            "target_user_id": admin1_id,
            "password": "StrongPassword123!",
            "mfa_code": compute_totp_code(secret),
            "reason": "Scheduled ownership handover",
        },
    )
    assert transfer_resp.status_code == 200
    assert transfer_resp.json()["new_root_admin_id"] == admin1_id

    # Re-login as former admin1 -> now ROOT_ADMIN; former root -> now ADMIN
    relogin_new_root = await client.post(
        "/api/auth/login",
        json={"email": "admin1@bizscope.example.com", "password": "StrongPassword123!"},
    )
    assert relogin_new_root.status_code == 200
    assert relogin_new_root.json()["user"]["is_root_admin"] is True
