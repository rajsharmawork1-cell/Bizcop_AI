import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import patch

import bcrypt
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.captcha import create_captcha_challenge
from app.core.security import (
    hash_password,
    needs_password_reencode,
    validate_password_strength,
    verify_password,
)
from app.db.base import Base
from app.db.session import get_db
from app.main import app

_TMP_DB = Path(tempfile.gettempdir()) / "bizscope_test_pwd_captcha.db"


def _create_test_captcha_payload() -> dict[str, str]:
    captured_codes: list[str] = []

    def _capture_render(code: str) -> str:
        captured_codes.append(code)
        return "data:image/svg+xml;base64,PHN2Zy8+"

    with patch("app.core.captcha._render_svg_data_url", side_effect=_capture_render):
        challenge = create_captcha_challenge()
    return {
        "captcha_id": challenge["captcha_id"],
        "captcha_answer": captured_codes[0],
    }


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def pwd_captcha_client():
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


def test_encoded_password_roundtrip_and_legacy_migration() -> None:
    encoded = hash_password("StrongPassword123!")
    assert encoded.startswith("enc:")
    assert "StrongPassword123!" not in encoded
    assert "$2b$" not in encoded  # inner bcrypt hash is Fernet-encrypted in DB
    assert not needs_password_reencode(encoded)
    assert verify_password("StrongPassword123!", encoded) is True
    assert verify_password("WrongPassword123!", encoded) is False


def test_long_passwords_are_supported_without_truncation_bypass() -> None:
    password = "LongSecurePassword123!With23Chars"
    assert len(password) >= 23
    validate_password_strength(password)
    encoded = hash_password(password)
    assert verify_password(password, encoded)
    assert not verify_password(password[:-1], encoded)

    # Legacy un-encoded bcrypt hash remains verifiable and triggers re-encoding
    legacy = bcrypt.hashpw(b"LegacyPass123!", bcrypt.gensalt(rounds=4)).decode("utf-8")
    assert needs_password_reencode(legacy) is True
    assert verify_password("LegacyPass123!", legacy) is True


@pytest.mark.asyncio(loop_scope="module")
async def test_password_strength_change_and_captcha_enforcement(
    pwd_captcha_client: AsyncClient,
) -> None:
    client = pwd_captcha_client

    missing_captcha_reg = await client.post(
        "/api/auth/register",
        json={
            "email": "root.sec@agency.example.com",
            "full_name": "Root Security",
            "password": "StrongPassword123!",
            "organization_name": "Secure Org",
        },
    )
    assert missing_captcha_reg.status_code == 400

    # 1. Weak password rejected when a valid CAPTCHA is supplied
    weak_reg = await client.post(
        "/api/auth/register",
        json={
            "email": "root.sec@agency.example.com",
            "full_name": "Root Security",
            "password": "weakpassword",
            "organization_name": "Secure Org",
            **_create_test_captcha_payload(),
        },
    )
    assert weak_reg.status_code == 400

    # 2. Valid strong password and CAPTCHA succeed and store enc: hash in SQLite
    reg = await client.post(
        "/api/auth/register",
        json={
            "email": "root.sec@agency.example.com",
            "full_name": "Root Security",
            "password": "StrongPassword123!",
            "organization_name": "Secure Org",
            **_create_test_captcha_payload(),
        },
    )
    assert reg.status_code == 201
    root_hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    conn = sqlite3.connect(_TMP_DB)
    raw_pwd_hash = conn.execute(
        "SELECT password_hash FROM users WHERE email = ?",
        ("root.sec@agency.example.com",),
    ).fetchone()[0]
    conn.close()
    assert raw_pwd_hash.startswith("enc:")
    assert "StrongPassword123!" not in raw_pwd_hash

    # 3. Change password enforces current password check, complexity, and works on login
    bad_cur = await client.post(
        "/api/auth/change-password",
        headers=root_hdr,
        json={"current_password": "WrongPassword1!", "new_password": "NewStrongPassword99!"},
    )
    assert bad_cur.status_code == 400

    weak_new = await client.post(
        "/api/auth/change-password",
        headers=root_hdr,
        json={"current_password": "StrongPassword123!", "new_password": "onlylowercase"},
    )
    assert weak_new.status_code == 400

    ok_chg = await client.post(
        "/api/auth/change-password",
        headers=root_hdr,
        json={"current_password": "StrongPassword123!", "new_password": "NewStrongPassword99!"},
    )
    assert ok_chg.status_code == 200

    # 4. CAPTCHA is required by default
    default_cap = await client.get("/api/auth/captcha")
    assert default_cap.status_code == 200
    assert default_cap.json()["required"] is True
    assert default_cap.json()["image_data_url"].startswith("data:image/svg+xml;base64,")

    toggle = await client.put(
        "/api/admin/security-settings",
        headers=root_hdr,
        json={"require_login_captcha": True, "reason": "Enable CAPTCHA protection"},
    )
    assert toggle.status_code == 200
    assert toggle.json()["require_login_captcha"] is True

    # 5. Missing or wrong CAPTCHA is rejected when required
    no_cap_login = await client.post(
        "/api/auth/login",
        json={"email": "root.sec@agency.example.com", "password": "NewStrongPassword99!"},
    )
    assert no_cap_login.status_code == 400

    cap_on = await client.get("/api/auth/captcha")
    assert cap_on.status_code == 200
    assert cap_on.json()["required"] is True

    wrong_cap = await client.post(
        "/api/auth/login",
        json={
            "email": "root.sec@agency.example.com",
            "password": "NewStrongPassword99!",
            "captcha_id": cap_on.json()["captcha_id"],
            "captcha_answer": "WRONG0",
        },
    )
    assert wrong_cap.status_code == 400

    # 6. Valid single-use CAPTCHA succeeds, and replay with same captcha_id fails
    captured_codes: list[str] = []

    def _capture_render(code: str) -> str:
        captured_codes.append(code)
        return "data:image/svg+xml;base64,PHN2Zy8+"

    with patch("app.core.captcha._render_svg_data_url", side_effect=_capture_render):
        challenge = create_captcha_challenge()

    ok_login = await client.post(
        "/api/auth/login",
        json={
            "email": "root.sec@agency.example.com",
            "password": "NewStrongPassword99!",
            "captcha_id": challenge["captcha_id"],
            "captcha_answer": captured_codes[0].lower(),
        },
    )
    assert ok_login.status_code == 200

    # Replay must fail (single-use)
    replay_login = await client.post(
        "/api/auth/login",
        json={
            "email": "root.sec@agency.example.com",
            "password": "NewStrongPassword99!",
            "captcha_id": challenge["captcha_id"],
            "captcha_answer": captured_codes[0],
        },
    )
    assert replay_login.status_code == 400
