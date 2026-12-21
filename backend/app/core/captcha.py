"""Built-in single-use visual SVG CAPTCHA challenge generator and verifier."""

import base64
import hashlib
import hmac
import secrets
import time
from typing import Optional

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_CAPTCHA_TTL_SECONDS = 300
_MAX_ACTIVE_CHALLENGES = 2000

# Maps captcha_id -> (expires_at_monotonic, sha256_digest_of_id_and_answer)
_CHALLENGES: dict[str, tuple[float, str]] = {}


def _prune_expired(now: float) -> None:
    expired = [cid for cid, (exp, _) in _CHALLENGES.items() if exp <= now]
    for cid in expired:
        _CHALLENGES.pop(cid, None)
    if len(_CHALLENGES) > _MAX_ACTIVE_CHALLENGES:
        oldest = sorted(_CHALLENGES.items(), key=lambda item: item[1][0])[
            : len(_CHALLENGES) - _MAX_ACTIVE_CHALLENGES
        ]
        for cid, _ in oldest:
            _CHALLENGES.pop(cid, None)


def _hash_answer(captcha_id: str, answer: str) -> str:
    norm = re_clean_answer(answer)
    return hashlib.sha256(f"{captcha_id}:{norm}".encode("utf-8")).hexdigest()


def re_clean_answer(answer: Optional[str]) -> str:
    return "".join((answer or "").strip().upper().split())


def _render_svg_data_url(code: str) -> str:
    width, height = 186, 54
    palette = ("#0f172a", "#1d4ed8", "#0f766e", "#4338ca", "#b45309")

    # Background noise lines
    noise_lines: list[str] = []
    for idx in range(5):
        x1 = secrets.randbelow(25)
        y1 = 8 + secrets.randbelow(height - 16)
        cx = 60 + secrets.randbelow(70)
        cy = 5 + secrets.randbelow(height - 10)
        x2 = width - secrets.randbelow(25)
        y2 = 8 + secrets.randbelow(height - 16)
        stroke = ("#cbd5e1", "#94a3b8", "#bfdbfe", "#c7d2fe")[idx % 4]
        noise_lines.append(
            f'<path d="M {x1} {y1} Q {cx} {cy} {x2} {y2}" '
            f'stroke="{stroke}" stroke-width="1.4" fill="none" opacity="0.85"/>'
        )

    # Scatter dots
    dots: list[str] = []
    for _ in range(18):
        dx = 6 + secrets.randbelow(width - 12)
        dy = 6 + secrets.randbelow(height - 12)
        r = 1 + (secrets.randbelow(2) * 0.6)
        dots.append(f'<circle cx="{dx}" cy="{dy}" r="{r}" fill="#94a3b8" opacity="0.65"/>')

    # Distorted rotated glyphs
    glyphs: list[str] = []
    for i, ch in enumerate(code):
        x = 20 + i * 26 + secrets.randbelow(5)
        y = 33 + secrets.randbelow(9) - 3
        rot = secrets.randbelow(33) - 16
        color = palette[secrets.randbelow(len(palette))]
        font_size = 24 + secrets.randbelow(4)
        glyphs.append(
            f'<text x="{x}" y="{y}" fill="{color}" font-family="monospace, sans-serif" '
            f'font-size="{font_size}" font-weight="700" '
            f'transform="rotate({rot} {x} {y})">{ch}</text>'
        )

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">'
        f'<rect width="{width}" height="{height}" rx="8" fill="#f8fafc" stroke="#cbd5e1"/>'
        f'{"".join(noise_lines)}{"".join(dots)}{"".join(glyphs)}'
        f"</svg>"
    )
    b64 = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{b64}"


def create_captcha_challenge() -> dict[str, object]:
    """Generate a single-use 6-character visual CAPTCHA challenge (5-min TTL)."""
    now = time.monotonic()
    _prune_expired(now)

    code = "".join(secrets.choice(_ALPHABET) for _ in range(6))
    captcha_id = secrets.token_urlsafe(24)
    _CHALLENGES[captcha_id] = (now + _CAPTCHA_TTL_SECONDS, _hash_answer(captcha_id, code))

    return {
        "captcha_id": captcha_id,
        "image_data_url": _render_svg_data_url(code),
        "expires_in_seconds": _CAPTCHA_TTL_SECONDS,
    }


def verify_captcha_challenge(captcha_id: Optional[str], captcha_answer: Optional[str]) -> bool:
    """Verify & immediately consume a CAPTCHA challenge (prevents replay)."""
    if not captcha_id or not captcha_answer:
        return False
    now = time.monotonic()
    entry = _CHALLENGES.pop(captcha_id, None)
    if entry is None:
        return False
    expires_at, expected_digest = entry
    if expires_at < now:
        return False
    candidate_digest = _hash_answer(captcha_id, captcha_answer)
    return hmac.compare_digest(expected_digest, candidate_digest)
