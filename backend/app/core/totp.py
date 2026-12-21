"""Minimal RFC 6238 TOTP (Time-based One-Time Password) helper using Python stdlib."""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote


def generate_totp_secret() -> str:
    raw = secrets.token_bytes(20)
    return base64.b32encode(raw).decode("ascii").rstrip("=")


def build_otpauth_uri(secret: str, account_email: str, issuer: str = "BizScope AI") -> str:
    label = quote(f"{issuer}:{account_email}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}&digits=6&period=30"


def compute_totp_code(secret: str, for_time: int | None = None, step: int = 30) -> str:
    padded = secret.strip().upper()
    padded += "=" * ((8 - len(padded) % 8) % 8)
    key = base64.b32decode(padded, casefold=True)
    ts = int(for_time if for_time is not None else time.time())
    counter = ts // step
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % 1_000_000
    return f"{code_int:06d}"


def verify_totp_code(secret: str, code: str, window: int = 1) -> bool:
    clean = (code or "").strip().replace(" ", "")
    if not (clean.isdigit() and len(clean) == 6):
        return False
    now = int(time.time())
    for delta in range(-window, window + 1):
        candidate = compute_totp_code(secret, for_time=now + delta * 30)
        if hmac.compare_digest(candidate, clean):
            return True
    return False
