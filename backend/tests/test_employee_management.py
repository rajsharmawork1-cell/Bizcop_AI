import tempfile
from io import BytesIO
from pathlib import Path

import pytest
import pytest_asyncio
from auth_test_helpers import disable_captcha_for_test
from httpx import ASGITransport, AsyncClient
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.session import get_db
from app.main import app

_TMP_DB = Path(tempfile.gettempdir()) / "bizscope_test_employee_mgmt.db"


def _make_png_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (64, 64), color=(15, 23, 42)).save(buf, format="PNG")
    return buf.getvalue()


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def staff_client():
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
async def test_employee_and_intern_management_admin_only(staff_client: AsyncClient) -> None:
    client = staff_client

    # 1. Register Root Admin & Organization
    reg = await client.post(
        "/api/auth/register",
        json={
            "email": "admin.hr@agency.example.com",
            "full_name": "HR Admin",
            "password": "StrongPassword123!",
            "organization_name": "HR Org",
        },
    )
    assert reg.status_code == 201
    admin_hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # Create a Manager user to verify non-Admin restriction (403)
    mgr_res = await client.post(
        "/api/admin/users",
        headers=admin_hdr,
        json={
            "email": "mgr.hr@agency.example.com",
            "full_name": "HR Manager",
            "password": "StrongPassword123!",
            "role": "manager",
        },
    )
    assert mgr_res.status_code == 201
    mgr_login = await client.post(
        "/api/auth/login",
        json={"email": "mgr.hr@agency.example.com", "password": "StrongPassword123!"},
    )
    mgr_hdr = {"Authorization": f"Bearer {mgr_login.json()['access_token']}"}

    assert (await client.get("/api/admin/staff", headers=mgr_hdr)).status_code == 403
    assert (
        await client.post(
            "/api/admin/staff",
            headers=mgr_hdr,
            json={
                "profile_category": "employee",
                "full_name": "Blocked Emp",
                "mobile_number": "9999999999",
                "email": "blocked@agency.example.com",
                "department": "Sales",
                "designation": "Executive",
            },
        )
    ).status_code == 403

    # 2. Add two Employees -> auto-generated EMP-0001 and EMP-0002
    emp1 = await client.post(
        "/api/admin/staff",
        headers=admin_hdr,
        json={
            "profile_category": "employee",
            "full_name": "Rohan Kulkarni",
            "mobile_number": "+91 9876543210",
            "email": "rohan.k@agency.example.com",
            "address": "Baner, Pune",
            "department": "Engineering",
            "designation": "Senior Python Developer",
            "date_of_joining": "2025-04-01",
            "monthly_salary": "75000",
        },
    )
    assert emp1.status_code == 201
    e1 = emp1.json()
    assert e1["record_code"] == "EMP-0001"
    assert e1["profile_category"] == "employee"
    assert e1["monthly_salary"] == "75000"

    emp2 = await client.post(
        "/api/admin/staff",
        headers=admin_hdr,
        json={
            "profile_category": "employee",
            "full_name": "Neha Joshi",
            "mobile_number": "+91 9876500000",
            "email": "neha.j@agency.example.com",
            "address": "Kothrud, Pune",
            "department": "SEO",
            "designation": "SEO Strategist",
            "date_of_joining": "2026-01-10",
            "monthly_salary": "45000",
        },
    )
    assert emp2.status_code == 201
    assert emp2.json()["record_code"] == "EMP-0002"

    # 3. Add Intern -> auto-generated INT-0001 with empty salary/stipend field by default
    intern1 = await client.post(
        "/api/admin/staff",
        headers=admin_hdr,
        json={
            "profile_category": "intern",
            "full_name": "Ananya Deshmukh",
            "mobile_number": "+91 9123456789",
            "email": "ananya.d@college.edu",
            "college_university": "COEP Technological University",
            "department": "AI & Data",
            "designation": "AI Research Intern",
            "internship_start_date": "2026-06-01",
            "internship_end_date": "2026-12-01",
            "salary_stipend": "",
        },
    )
    assert intern1.status_code == 201
    i1 = intern1.json()
    assert i1["record_code"] == "INT-0001"
    assert i1["profile_category"] == "intern"
    assert i1["salary_stipend"] == ""

    # 4. Upload Photograph & Documents for Employee & Intern
    photo_up = await client.post(
        f"/api/admin/staff/{e1['id']}/photo",
        headers=admin_hdr,
        files={"file": ("avatar.png", _make_png_bytes(), "image/png")},
    )
    assert photo_up.status_code == 200
    photo_url = photo_up.json()["photo_url"]
    assert photo_url and photo_url.startswith("/api/staff/photos/")
    assert (await client.get(photo_url)).status_code == 200

    doc_up = await client.post(
        f"/api/admin/staff/{i1['id']}/documents",
        headers=admin_hdr,
        files=[
            ("files", ("offer_letter.pdf", b"%PDF-1.4\n%test-pdf-content", "application/pdf")),
            ("files", ("college_noc.txt", b"NOC verified", "text/plain")),
        ],
    )
    assert doc_up.status_code == 200
    docs = doc_up.json()["documents"]
    assert len(docs) == 2

    dl_res = await client.get(docs[0]["download_url"], headers=admin_hdr)
    assert dl_res.status_code == 200

    # 5. Category separation & Search by Name or ID
    emp_list = await client.get("/api/admin/staff", headers=admin_hdr, params={"category": "employee"})
    assert emp_list.status_code == 200
    assert emp_list.json()["counts"]["employee"] == 2
    assert emp_list.json()["counts"]["intern"] == 1
    assert all(r["profile_category"] == "employee" for r in emp_list.json()["items"])

    search_by_id = await client.get(
        "/api/admin/staff",
        headers=admin_hdr,
        params={"category": "intern", "search": "INT-0001"},
    )
    assert len(search_by_id.json()["items"]) == 1
    assert search_by_id.json()["items"][0]["full_name"] == "Ananya Deshmukh"

    search_by_name = await client.get(
        "/api/admin/staff",
        headers=admin_hdr,
        params={"category": "employee", "search": "Rohan"},
    )
    assert len(search_by_name.json()["items"]) == 1
    assert search_by_name.json()["items"][0]["record_code"] == "EMP-0001"

    # 6. Edit, Deactivate, Activate, and Remove
    upd = await client.patch(
        f"/api/admin/staff/{e1['id']}",
        headers=admin_hdr,
        json={"designation": "Lead Architect", "monthly_salary": "95000"},
    )
    assert upd.status_code == 200
    assert upd.json()["designation"] == "Lead Architect"
    assert upd.json()["monthly_salary"] == "95000"

    deact = await client.post(f"/api/admin/staff/{e1['id']}/deactivate", headers=admin_hdr)
    assert deact.status_code == 200
    assert deact.json()["status"] == "DEACTIVATED"

    act = await client.post(f"/api/admin/staff/{e1['id']}/activate", headers=admin_hdr)
    assert act.status_code == 200
    assert act.json()["status"] == "ACTIVE"

    # Non-admin blocked from editing/deleting
    assert (
        await client.patch(
            f"/api/admin/staff/{i1['id']}",
            headers=mgr_hdr,
            json={"designation": "Tampered"},
        )
    ).status_code == 403
    assert (await client.delete(f"/api/admin/staff/{i1['id']}", headers=mgr_hdr)).status_code == 403

    # Admin removes profile & files cleanly
    del_res = await client.delete(f"/api/admin/staff/{i1['id']}", headers=admin_hdr)
    assert del_res.status_code == 200
    after = await client.get("/api/admin/staff", headers=admin_hdr, params={"category": "intern"})
    assert after.json()["counts"]["intern"] == 0
