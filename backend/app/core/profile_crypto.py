"""Authenticated encryption/encoding for user profile details at rest in SQL."""

import base64
import hashlib
import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

_ENC_PREFIX = "enc:"


def _get_fernet() -> Fernet:
    secret = get_settings().SECRET_KEY.encode("utf-8")
    digest = hashlib.sha256(secret).digest()
    key = base64.urlsafe_b64encode(digest)
    return Fernet(key)


def encode_value(value: str) -> str:
    """Encrypt/encode a string value for database storage."""
    raw = (value or "").strip()
    if not raw:
        return ""
    if raw.startswith(_ENC_PREFIX):
        return raw
    token = _get_fernet().encrypt(raw.encode("utf-8")).decode("utf-8")
    return f"{_ENC_PREFIX}{token}"


def decode_value(stored: str | None) -> str:
    """Decode an encoded DB value back into human-readable plaintext."""
    if not stored:
        return ""
    if not stored.startswith(_ENC_PREFIX):
        return stored
    token = stored[len(_ENC_PREFIX) :]
    try:
        return _get_fernet().decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return "[Unable to decode]"


def encode_profile_dict(profile: dict[str, Any]) -> str:
    """Serialize and encrypt full profile details dict for DB storage."""
    cleaned = {
        "full_name": str(profile.get("full_name") or "").strip(),
        "phone": str(profile.get("phone") or "").strip(),
        "job_title": str(profile.get("job_title") or "").strip(),
        "department": str(profile.get("department") or "").strip(),
        "location": str(profile.get("location") or "").strip(),
        "bio": str(profile.get("bio") or "").strip(),
    }
    payload_json = json.dumps(cleaned, ensure_ascii=False)
    token = _get_fernet().encrypt(payload_json.encode("utf-8")).decode("utf-8")
    return f"{_ENC_PREFIX}{token}"


def decode_profile_dict(stored: str | None, fallback_full_name: str | None = None) -> dict[str, str]:
    """Decrypt DB profile payload back into decoded fields for API/UI."""
    base = {
        "full_name": decode_value(fallback_full_name),
        "phone": "",
        "job_title": "",
        "department": "",
        "location": "",
        "bio": "",
    }
    if not stored:
        return base
    token = stored[len(_ENC_PREFIX) :] if stored.startswith(_ENC_PREFIX) else stored
    try:
        raw_json = _get_fernet().decrypt(token.encode("utf-8")).decode("utf-8")
        data = json.loads(raw_json)
        if isinstance(data, dict):
            for k in base:
                if data.get(k):
                    base[k] = str(data[k])
    except (InvalidToken, ValueError, TypeError):
        pass
    return base
