import os
import tempfile
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from openpyxl import load_workbook
from sqlalchemy import select

# Use isolated temporary SQLite database for API integration tests
_TMP_DB = Path(tempfile.gettempdir()) / "bizscope_test_api.db"
if _TMP_DB.exists():
    _TMP_DB.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DB.as_posix()}"
os.environ["EXPORT_STORAGE_DIR"] = str(
    Path(tempfile.gettempdir()) / f"bizscope_test_exports_{os.getpid()}"
)
os.environ["AI_PROVIDER"] = "disabled"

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
from app.models.contact import ContactInquiry  # noqa: E402

_e2e_engine = create_async_engine(f"sqlite+aiosqlite:///{_TMP_DB.as_posix()}", future=True)
_e2e_session_local = async_sessionmaker(_e2e_engine, class_=AsyncSession, expire_on_commit=False)


async def _override_get_db():
    async with _e2e_session_local() as session:
        yield session


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def setup_db():
    app.dependency_overrides[get_db] = _override_get_db
    test_workbook = Path(os.environ["EXPORT_STORAGE_DIR"]) / "contact_inquiries.xlsx"
    if test_workbook.exists():
        test_workbook.unlink()
    async with _e2e_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await disable_captcha_for_test(_e2e_engine)
    yield
    app.dependency_overrides.clear()
    await _e2e_engine.dispose()
    if _TMP_DB.exists():
        _TMP_DB.unlink()


@pytest.mark.asyncio(loop_scope="module")
async def test_full_api_workflow_and_tenant_isolation(setup_db) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Health check
        h = await client.get("/api/health")
        assert h.status_code == 200
        assert h.json()["database"] == "connected"

        # 2. Register Org A
        reg_a = await client.post(
            "/api/auth/register",
            json={
                "email": "alice@orga.example.com",
                "full_name": "Alice A",
                "password": "StrongPassword123!",
                "organization_name": "Org Alpha",
            },
        )
        assert reg_a.status_code == 201
        token_a = reg_a.json()["access_token"]
        headers_a = {"Authorization": f"Bearer {token_a}"}

        contact = await client.post(
            "/api/contact",
            json={
                "name": "=1+1",
                "email": "customer@example.com",
                "phone": "",
                "organization": "Example Studio",
                "topic": "Product question",
                "message": "=HYPERLINK(\"https://example.com\")",
                "privacy_notice_acknowledged": True,
            },
        )
        assert contact.status_code == 201
        inbox = await client.get("/api/contact/inquiries", headers=headers_a)
        assert inbox.status_code == 200
        assert inbox.json()["spreadsheet_synced"] is True
        assert len(inbox.json()["items"]) == 1
        assert inbox.json()["items"][0]["email"] == "customer@example.com"

        chat_question = await client.post(
            "/api/contact/chat-messages",
            json={"question": "=Can I use the platform?"},
        )
        assert chat_question.status_code == 201
        assert chat_question.json()["spreadsheet_synced"] is True
        assert (
            await client.post("/api/contact/chat-messages", json={"question": "   "})
        ).status_code == 422
        inbox = await client.get("/api/contact/inquiries", headers=headers_a)
        assert inbox.status_code == 200
        assert inbox.json()["chat_messages"][0]["question"] == "=Can I use the platform?"

        workbook_path = Path(os.environ["EXPORT_STORAGE_DIR"]) / "contact_inquiries.xlsx"
        workbook = load_workbook(workbook_path, data_only=False)
        worksheet = workbook["Contact Messages"]
        assert worksheet.max_row == 2
        assert worksheet["C2"].value == "'=1+1"
        assert worksheet["H2"].data_type == "s"
        chat_worksheet = workbook["Chatbot Questions"]
        assert chat_worksheet.max_row == 2
        assert chat_worksheet["C2"].value == "'=Can I use the platform?"
        workbook.close()
        workbook_download = await client.get(
            "/api/contact/inquiries/export", headers=headers_a
        )
        assert workbook_download.status_code == 200
        assert workbook_download.content.startswith(b"PK")

        # 3. Public registration of a second org must be blocked; Root Admin provisions Org B
        blocked_reg = await client.post(
            "/api/auth/register",
            json={
                "email": "bob@orgb.example.com",
                "full_name": "Bob B",
                "password": "StrongPassword123!",
                "organization_name": "Org Beta",
            },
        )
        assert blocked_reg.status_code == 403

        create_b = await client.post(
            "/api/admin/organizations",
            headers=headers_a,
            json={
                "organization_name": "Org Beta",
                "admin_full_name": "Bob B",
                "admin_email": "bob@orgb.example.com",
                "admin_password": "StrongPassword123!",
                "plan_name": "growth",
            },
        )
        assert create_b.status_code == 201
        login_b = await client.post(
            "/api/auth/login",
            json={"email": "bob@orgb.example.com", "password": "StrongPassword123!"},
        )
        assert login_b.status_code == 200
        token_b = login_b.json()["access_token"]
        headers_b = {"Authorization": f"Bearer {token_b}"}
        assert (await client.get("/api/contact/inquiries", headers=headers_b)).status_code == 403

        # 4. Create a business without website in Org A (plus test blank optional fields & optional social_links)
        biz_res = await client.post(
            "/api/businesses",
            headers=headers_a,
            json={
                "name": "Pune Waterproofing Pros",
                "category": "Waterproofing Services",
                "city": "Pune",
                "country": "India",
                "primary_phone": "",
                "website_url": "",
                "social_links": {
                    "instagram": "https://instagram.com/punewp",
                    "facebook": "",
                },
            },
        )
        assert biz_res.status_code == 201
        biz_id = biz_res.json()["id"]
        assert "google.com/maps" in (biz_res.json().get("google_maps_url") or "")
        assert biz_res.json()["social_averages"]["profiles_count"] == 1
        assert biz_res.json()["social_averages"]["instagram_url"] == "https://instagram.com/punewp"

        # 4b. Quick Google-Maps-style business lookup & select-and-audit
        lookup_res = await client.get("/api/discovery/lookup?q=Waterproofing", headers=headers_a)
        assert lookup_res.status_code == 200
        assert any(i["business_id"] == biz_id and i["already_saved"] for i in lookup_res.json()["items"])

        sel_res = await client.post(
            "/api/discovery/select",
            headers=headers_a,
            json={"business_id": biz_id, "name": "Pune Waterproofing Pros", "run_audit": True},
        )
        assert sel_res.status_code == 200
        assert sel_res.json()["id"] == biz_id
        assert sel_res.json()["website_classification"] == "No Website"

        # 5. Tenant isolation check: Org B must NOT see Org A's business
        forbidden_get = await client.get(f"/api/businesses/{biz_id}", headers=headers_b)
        assert forbidden_get.status_code == 404

        # 6. Run audit on business (No Website path)
        audit_res = await client.post(f"/api/audits/{biz_id}/run", headers=headers_a)
        assert audit_res.status_code == 200
        assert audit_res.json()["classification"] == "No Website"

        # Verify audited_only filter & monitoring stage + date/time persistence
        audited_list = await client.get("/api/businesses?audited_only=true", headers=headers_a)
        assert audited_list.status_code == 200
        assert any(i["id"] == biz_id and i["last_audited_at"] is not None for i in audited_list.json()["items"])

        mon_patch = await client.patch(
            f"/api/businesses/{biz_id}",
            headers=headers_a,
            json={"monitoring_stage": "working"},
        )
        assert mon_patch.status_code == 200
        assert mon_patch.json()["is_monitored"] is True
        assert mon_patch.json()["monitoring_stage"] == "working"
        assert mon_patch.json()["monitored_at"] is not None

        mon_list = await client.get("/api/businesses?monitored_only=true", headers=headers_a)
        assert mon_list.status_code == 200
        assert any(i["id"] == biz_id for i in mon_list.json()["items"])

        # 7. Generate deterministic AI report & client outreach email draft
        ai_res = await client.post(f"/api/ai/{biz_id}/generate", headers=headers_a)
        assert ai_res.status_code == 200
        assert ai_res.json()["provider"] == "deterministic_rules"
        assert "Pune Waterproofing Pros" in ai_res.json()["business_overview"]

        draft_res = await client.get(f"/api/ai/{biz_id}/email-draft", headers=headers_a)
        assert draft_res.status_code == 200
        assert "Waterproofing Services" in draft_res.json()["body"]
        assert "advertising" in draft_res.json()["body"].lower()

        send_res = await client.post(
            f"/api/ai/{biz_id}/send-email",
            headers=headers_a,
            json={
                "to_email": "owner@example.com",
                "subject": draft_res.json()["subject"],
                "body": draft_res.json()["body"],
                "attach_report": True,
            },
        )
        assert send_res.status_code == 200
        assert send_res.json()["attachment_export_id"] is not None

        # 8. Dashboard summary & exports
        dash = await client.get("/api/dashboard/summary", headers=headers_a)
        assert dash.status_code == 200
        assert dash.json()["kpis"]["total_businesses"] == 1
        assert dash.json()["kpis"]["without_website"] == 1

        xlsx = await client.post("/api/reports/export/excel", headers=headers_a, json={})
        assert xlsx.status_code == 200

        pdf = await client.post("/api/reports/export/pdf", headers=headers_a, json={"business_id": biz_id})
        assert pdf.status_code == 200
        assert pdf.content.startswith(b"%PDF-")

        # 9. RBAC Profiles: Admin creates Manager, Employee, and Viewer inside Org Alpha
        roles_res = await client.get("/api/auth/roles")
        assert roles_res.status_code == 200
        assert "manager" in roles_res.json()
        assert "employee" in roles_res.json()
        assert "viewer" in roles_res.json()

        for role_name in ("manager", "employee", "viewer"):
            created_u = await client.post(
                "/api/admin/users",
                headers=headers_a,
                json={
                    "email": f"{role_name}@orga.example.com",
                    "full_name": f"Test {role_name.title()}",
                    "password": "StrongPassword123!",
                    "role": role_name,
                },
            )
            assert created_u.status_code == 201
            assert created_u.json()["role"] == role_name

        # Login as Manager -> can view team users & activity logs, cannot change scoring weights
        mgr_login = await client.post(
            "/api/auth/login",
            json={"email": "manager@orga.example.com", "password": "StrongPassword123!"},
        )
        assert mgr_login.status_code == 200
        mgr_headers = {"Authorization": f"Bearer {mgr_login.json()['access_token']}"}
        assert (await client.get("/api/admin/users", headers=mgr_headers)).status_code == 200
        assert (await client.put("/api/settings/scoring", headers=mgr_headers, json={"weights": {}})).status_code == 403

        # Login as Viewer -> read-only: can view businesses, blocked (403) from creating/auditing
        vw_login = await client.post(
            "/api/auth/login",
            json={"email": "viewer@orga.example.com", "password": "StrongPassword123!"},
        )
        assert vw_login.status_code == 200
        vw_headers = {"Authorization": f"Bearer {vw_login.json()['access_token']}"}
        assert (await client.get("/api/businesses", headers=vw_headers)).status_code == 200
        assert (
            await client.post(
                "/api/businesses",
                headers=vw_headers,
                json={"name": "Blocked Viewer Biz", "category": "Test"},
            )
        ).status_code == 403
        assert (await client.post(f"/api/audits/{biz_id}/run", headers=vw_headers)).status_code == 403

        # 10. Admin Quota Usage, White-Label Branding, Lead Assignment, Password Reset & Demo Cleanup
        usage_res = await client.get("/api/admin/usage", headers=headers_a)
        assert usage_res.status_code == 200
        assert usage_res.json()["used"]["website_audit"] >= 1

        brand_res = await client.put(
            "/api/admin/branding",
            headers=headers_a,
            json={
                "brand_name": "Summit Agency Pune",
                "brand_email": "hello@summitpune.example.com",
                "brand_phone": "+91-20-5550199",
                "brand_footer": "Prepared by Summit Agency Pune",
            },
        )
        assert brand_res.status_code == 200
        assert brand_res.json()["brand_name"] == "Summit Agency Pune"

        emp_login = await client.post(
            "/api/auth/login",
            json={"email": "employee@orga.example.com", "password": "StrongPassword123!"},
        )
        assert emp_login.status_code == 200
        emp_id = emp_login.json()["user"]["id"]
        emp_headers = {"Authorization": f"Bearer {emp_login.json()['access_token']}"}

        # Employee cannot reassign leads (Manager/Admin only)
        assert (
            await client.patch(
                f"/api/businesses/{biz_id}",
                headers=emp_headers,
                json={"assigned_to_user_id": emp_id},
            )
        ).status_code == 403

        # Manager assigns lead to Employee, then Employee filters ?assigned_to_user_id=me
        assign_res = await client.patch(
            f"/api/businesses/{biz_id}",
            headers=mgr_headers,
            json={"assigned_to_user_id": emp_id},
        )
        assert assign_res.status_code == 200
        assert assign_res.json()["assigned_to_user_id"] == emp_id

        my_leads = await client.get("/api/businesses?assigned_to_user_id=me", headers=emp_headers)
        assert my_leads.status_code == 200
        assert my_leads.json()["total"] == 1

        # Admin resets Employee password & verifies login with new password
        rst = await client.post(
            f"/api/admin/users/{emp_id}/reset-password",
            headers=headers_a,
            json={"new_password": "ResetPassword999!"},
        )
        assert rst.status_code == 200
        assert (
            await client.post(
                "/api/auth/login",
                json={"email": "employee@orga.example.com", "password": "ResetPassword999!"},
            )
        ).status_code == 200

        # Demo cleanup endpoint works cleanly
        clr = await client.delete("/api/admin/demo-data", headers=headers_a)
        assert clr.status_code == 200
        assert clr.json()["deleted_count"] == 0

        # 11. Encoded Profile Details in DB -> Decoded on Website API
        prof_res = await client.patch(
            "/api/auth/me",
            headers=headers_a,
            json={
                "full_name": "Alice Encoded",
                "phone": "+91-9998887776",
                "job_title": "Founder & Director",
                "department": "Executive",
                "location": "Pune, Maharashtra",
                "bio": "Building digital intelligence workflows.",
            },
        )
        assert prof_res.status_code == 200
        prof_json = prof_res.json()
        assert prof_json["full_name"] == "Alice Encoded"
        assert prof_json["phone"] == "+91-9998887776"
        assert prof_json["job_title"] == "Founder & Director"
        assert prof_json["is_profile_encoded_in_db"] is True

        # Verify raw SQL row stores encrypted/encoded tokens rather than plaintext
        import sqlite3

        conn = sqlite3.connect(_TMP_DB)
        raw_name, raw_payload = conn.execute(
            "SELECT full_name, encoded_profile_data FROM users WHERE email = ?",
            ("alice@orga.example.com",),
        ).fetchone()
        conn.close()
        assert raw_name.startswith("enc:")
        assert "Alice Encoded" not in raw_name
        assert raw_payload.startswith("enc:")
        assert "9998887776" not in raw_payload

        # Verify GET /api/auth/me returns decoded name & details
        me_res = await client.get("/api/auth/me", headers=headers_a)
        assert me_res.status_code == 200
        assert me_res.json()["full_name"] == "Alice Encoded"
        assert me_res.json()["location"] == "Pune, Maharashtra"

        # 12. Bulk-delete reports and delete business (with tenant isolation)
        hist = await client.get("/api/reports/history", headers=headers_a)
        assert hist.status_code == 200
        exp_ids = [h["id"] for h in hist.json()]
        if exp_ids:
            del_rep = await client.post(
                "/api/reports/bulk-delete",
                headers=headers_a,
                json={"export_ids": exp_ids[:1]},
            )
            assert del_rep.status_code == 200
            assert del_rep.json()["deleted_count"] == 1

        # Org B cannot delete Org A's business
        forbidden_del = await client.delete(f"/api/businesses/{biz_id}", headers=headers_b)
        assert forbidden_del.status_code == 404

        del_biz = await client.post(
            "/api/businesses/bulk-delete",
            headers=headers_a,
            json={"business_ids": [biz_id]},
        )
        assert del_biz.status_code == 200
        assert del_biz.json()["deleted_count"] == 1


@pytest.mark.asyncio(loop_scope="module")
async def test_public_contact_form_stores_only_valid_acknowledged_inquiries(setup_db) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        payload = {
            "name": "  Asha Rao  ",
            "email": "ASHA@example.com",
            "phone": "  ",
            "organization": "  Studio One  ",
            "topic": "Product question",
            "message": "I would like to know more about website audits.",
            "privacy_notice_acknowledged": True,
        }
        response = await client.post("/api/contact", json=payload)
        assert response.status_code == 201
        assert "received" in response.json()["message"].lower()

        invalid = await client.post(
            "/api/contact",
            json={**payload, "email": "not-an-email", "privacy_notice_acknowledged": False},
        )
        assert invalid.status_code == 422

    async with _e2e_session_local() as session:
        inquiry = (
            await session.execute(
                select(ContactInquiry).where(ContactInquiry.email == "asha@example.com")
            )
        ).scalar_one()
        assert inquiry.name == "Asha Rao"
        assert inquiry.phone is None
        assert inquiry.organization == "Studio One"
