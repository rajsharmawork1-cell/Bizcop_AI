import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import bcrypt
import jwt

from app.core.config import get_settings
from app.core.profile_crypto import decode_value, encode_value

_UPPER_RE = re.compile(r"[A-Z]")
_LOWER_RE = re.compile(r"[a-z]")
_DIGIT_RE = re.compile(r"[0-9]")
_SPECIAL_RE = re.compile(r"[^A-Za-z0-9\s]")


def validate_password_strength(password: str, min_length: int = 8) -> None:
    """Enforce strong password complexity rules across registration, creation, and resets."""
    missing: list[str] = []
    if len(password or "") > 128:
        raise ValueError("Password must not exceed 128 characters.")
    if len(password or "") < max(8, min_length):
        missing.append(f"at least {max(8, min_length)} characters")
    if not _UPPER_RE.search(password or ""):
        missing.append("an uppercase letter")
    if not _LOWER_RE.search(password or ""):
        missing.append("a lowercase letter")
    if not _DIGIT_RE.search(password or ""):
        missing.append("a number")
    if not _SPECIAL_RE.search(password or ""):
        missing.append("a special character")
    if missing:
        raise ValueError(f"Password must include {', '.join(missing)}.")


def hash_password(password: str) -> str:
    """Hash with salted bcrypt (12 rounds) and wrap in Fernet authenticated encoding ('enc:...')."""
    salt = bcrypt.gensalt(rounds=12)
    bcrypt_hash = bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")
    return encode_value(bcrypt_hash)


def needs_password_reencode(stored_password_hash: str) -> bool:
    """Return True if stored credential is a legacy raw bcrypt hash not yet wrapped in 'enc:'."""
    return not str(stored_password_hash or "").startswith("enc:")


def verify_password(password: str, stored_password_hash: str) -> bool:
    """Decode Fernet-encoded credential at login and verify against inner salted bcrypt hash."""
    try:
        decoded_hash = decode_value(stored_password_hash)
        if not decoded_hash or decoded_hash == "[Unable to decode]":
            return False
        return bcrypt.checkpw(password.encode("utf-8"), decoded_hash.encode("utf-8"))
    except Exception:
        return False


def create_access_token(
    subject: str,
    organization_id: str,
    role: str,
    expires_delta: Optional[timedelta] = None,
    token_version: int = 1,
    session_id: Optional[str] = None,
) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire = now + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    payload: dict[str, Any] = {
        "sub": subject,
        "org_id": organization_id,
        "role": role,
        "ver": token_version,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    if session_id:
        payload["sid"] = session_id
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_refresh_token(
    subject: str,
    organization_id: str,
    token_version: int = 1,
) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    payload: dict[str, Any] = {
        "sub": subject,
        "org_id": organization_id,
        "ver": token_version,
        "type": "refresh",
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])


def generate_one_time_token() -> str:
    return secrets.token_urlsafe(32)
