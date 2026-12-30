import tempfile
from io import BytesIO
from pathlib import Path

import pytest
import pytest_asyncio
from auth_test_helpers import disable_captcha_for_test
from httpx import ASGITransport, AsyncClient
from PIL import Image
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.session import get_db
from app.main import app

_TMP_DB = Path(tempfile.gettempdir()) / "bizscope_test_profile_images.db"


def _make_png_bytes(color: tuple[int, int, int] = (37, 99, 235), size: tuple[int, int] = (64, 64)) -> bytes:
    buf = BytesIO()
    img = Image.new("RGB", size, color=color)
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def profile_img_client():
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
        await conn.execute(
            text("ALTER TABLE users ADD COLUMN IF NOT EXISTS profile_image_path VARCHAR(500)")
        ) if conn.dialect.name != "sqlite" else None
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
async def test_profile_image_hierarchy_and_validation(profile_img_client: AsyncClient) -> None:
    client = profile_img_client

    # 1. Register Root Admin & Organization
    reg = await client.post(
        "/api/auth/register",
        json={
            "email": "root.photo@agency.example.com",
            "full_name": "Root Photo Admin",
            "password": "StrongPassword123!",
            "organization_name": "Photo Studio Org",
        },
    )
    assert reg.status_code == 201
    root_token = reg.json()["access_token"]
    root_id = reg.json()["user"]["id"]
    root_hdr = {"Authorization": f"Bearer {root_token}"}
    assert reg.json()["user"]["can_change_profile_image"] is True
    assert reg.json()["user"]["profile_image_url"] is None

    # 2. Root Admin creates Additional Admin, two Managers (mgr1, mgr2), a Team Lead Employee, and subordinate Employee
    adm_res = await client.post(
        "/api/admin/users",
        headers=root_hdr,
        json={
            "email": "extra.admin.photo@agency.example.com",
            "full_name": "Extra Admin",
            "password": "StrongPassword123!",
            "role": "admin",
        },
    )
    assert adm_res.status_code == 201
    admin2_id = adm_res.json()["id"]

    mgr1_res = await client.post(
        "/api/admin/users",
        headers=root_hdr,
        json={
            "email": "mgr1.photo@agency.example.com",
            "full_name": "Manager One",
            "password": "StrongPassword123!",
            "role": "manager",
        },
    )
    assert mgr1_res.status_code == 201
    mgr1_id = mgr1_res.json()["id"]

    mgr2_res = await client.post(
        "/api/admin/users",
        headers=root_hdr,
        json={
            "email": "mgr2.photo@agency.example.com",
            "full_name": "Manager Two",
            "password": "StrongPassword123!",
            "role": "manager",
        },
    )
    assert mgr2_res.status_code == 201
    mgr2_id = mgr2_res.json()["id"]

    lead_res = await client.post(
        "/api/admin/users",
        headers=root_hdr,
        json={
            "email": "lead.photo@agency.example.com",
            "full_name": "Senior Lead Employee",
            "password": "StrongPassword123!",
            "role": "employee",
            "reporting_manager_id": mgr1_id,
        },
    )
    assert lead_res.status_code == 201
    lead_id = lead_res.json()["id"]

    emp_res = await client.post(
        "/api/admin/users",
        headers=root_hdr,
        json={
            "email": "emp.photo@agency.example.com",
            "full_name": "Junior Employee",
            "password": "StrongPassword123!",
            "role": "employee",
            "reporting_manager_id": lead_id,
        },
    )
    assert emp_res.status_code == 201
    emp_id = emp_res.json()["id"]

    async def login_headers(email: str) -> dict[str, str]:
        r = await client.post(
            "/api/auth/login",
            json={"email": email, "password": "StrongPassword123!"},
        )
        assert r.status_code == 200
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    admin2_hdr = await login_headers("extra.admin.photo@agency.example.com")
    mgr1_hdr = await login_headers("mgr1.photo@agency.example.com")
    mgr2_hdr = await login_headers("mgr2.photo@agency.example.com")
    lead_hdr = await login_headers("lead.photo@agency.example.com")
    emp_hdr = await login_headers("emp.photo@agency.example.com")

    png_bytes = _make_png_bytes()

    # 3. Employee cannot upload their own profile image, nor anyone else's
    r_emp_self = await client.post(
        f"/api/users/{emp_id}/profile-image",
        headers=emp_hdr,
        files={"file": ("self.png", png_bytes, "image/png")},
    )
    assert r_emp_self.status_code == 403

    r_emp_lead = await client.post(
        f"/api/users/{lead_id}/profile-image",
        headers=emp_hdr,
        files={"file": ("lead.png", png_bytes, "image/png")},
    )
    assert r_emp_lead.status_code == 403

    # 4. Senior Lead Employee (direct reporting_manager_id of emp_id) CAN update emp_id's image
    r_lead_emp = await client.post(
        f"/api/users/{emp_id}/profile-image",
        headers=lead_hdr,
        files={"file": ("emp_avatar.png", png_bytes, "image/png")},
    )
    assert r_lead_emp.status_code == 200
    emp_img_url = r_lead_emp.json()["profile_image_url"]
    assert emp_img_url and emp_img_url.startswith("/api/profile-images/")

    # /api/users/team-profiles lists emp_id for lead_hdr with can_change_profile_image=True
    tp_lead = await client.get("/api/users/team-profiles", headers=lead_hdr)
    assert tp_lead.status_code == 200
    assert any(row["id"] == emp_id and row["can_change_profile_image"] is True for row in tp_lead.json())

    # Employee's /auth/me reflects the updated profile_image_url & read-only photo permission
    me_emp = await client.get("/api/auth/me", headers=emp_hdr)
    assert me_emp.status_code == 200
    assert me_emp.json()["profile_image_url"] == emp_img_url
    assert me_emp.json()["can_change_profile_image"] is False

    # Public image endpoint serves sanitized PNG with nosniff
    img_res = await client.get(emp_img_url)
    assert img_res.status_code == 200
    assert img_res.headers["content-type"].startswith("image/png")
    assert img_res.headers.get("x-content-type-options") == "nosniff"

    # 5. Indirect higher-level Manager (mgr1 -> lead -> emp) CAN update emp's image
    r_mgr1_emp = await client.post(
        f"/api/users/{emp_id}/profile-image",
        headers=mgr1_hdr,
        files={"file": ("emp_mgr1.png", _make_png_bytes((16, 185, 129)), "image/png")},
    )
    assert r_mgr1_emp.status_code == 200
    new_emp_img_url = r_mgr1_emp.json()["profile_image_url"]
    assert new_emp_img_url != emp_img_url

    # Unrelated Manager (mgr2) CANNOT change emp's image (emp reports to lead -> mgr1)
    r_mgr2_emp = await client.post(
        f"/api/users/{emp_id}/profile-image",
        headers=mgr2_hdr,
        files={"file": ("emp_mgr2.png", png_bytes, "image/png")},
    )
    assert r_mgr2_emp.status_code == 403

    # Manager cannot change their own, another Manager's, or Admin/Root Admin profile image
    assert (
        await client.post(
            f"/api/users/{mgr1_id}/profile-image",
            headers=mgr1_hdr,
            files={"file": ("self.png", png_bytes, "image/png")},
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/users/{mgr2_id}/profile-image",
            headers=mgr1_hdr,
            files={"file": ("peer_mgr.png", png_bytes, "image/png")},
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/users/{admin2_id}/profile-image",
            headers=mgr1_hdr,
            files={"file": ("adm.png", png_bytes, "image/png")},
        )
    ).status_code == 403

    # 6. Additional Admin can change mgr1 & self, CANNOT change Root Admin
    assert (
        await client.post(
            f"/api/users/{mgr1_id}/profile-image",
            headers=admin2_hdr,
            files={"file": ("mgr1.png", png_bytes, "image/png")},
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/users/{admin2_id}/profile-image",
            headers=admin2_hdr,
            files={"file": ("adm_self.png", png_bytes, "image/png")},
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/users/{root_id}/profile-image",
            headers=admin2_hdr,
            files={"file": ("root_override.png", png_bytes, "image/png")},
        )
    ).status_code == 403

    # 7. Root Admin can change anyone's image (including self & Additional Admin)
    assert (
        await client.post(
            f"/api/users/{root_id}/profile-image",
            headers=root_hdr,
            files={"file": ("root_self.png", png_bytes, "image/png")},
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/users/{admin2_id}/profile-image",
            headers=root_hdr,
            files={"file": ("adm_by_root.png", png_bytes, "image/png")},
        )
    ).status_code == 200

    # 8. Reject SVG / XSS payloads & non-image payloads
    bad_svg = b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"
    assert (
        await client.post(
            f"/api/users/{emp_id}/profile-image",
            headers=root_hdr,
            files={"file": ("evil.svg", bad_svg, "image/svg+xml")},
        )
    ).status_code == 400
    assert (
        await client.post(
            f"/api/users/{emp_id}/profile-image",
            headers=root_hdr,
            files={"file": ("fake.png", b"not-a-real-png", "image/png")},
        )
    ).status_code == 400

    # 9. Admin or Reporting Manager can delete subordinate's profile image
    del_res = await client.delete(f"/api/users/{emp_id}/profile-image", headers=mgr1_hdr)
    assert del_res.status_code == 200
    assert del_res.json()["profile_image_url"] is None
    assert (await client.get(new_emp_img_url)).status_code == 404
