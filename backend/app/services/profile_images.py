"""Safe validation, sanitization, and local storage for user profile images."""

import re
import uuid
from io import BytesIO
from pathlib import Path
from typing import Optional

from fastapi import HTTPException, status
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import get_settings

MAX_PROFILE_IMAGE_BYTES = 2 * 1024 * 1024  # 2 MB
_ALLOWED_PIL_FORMATS = {"PNG", "JPEG", "WEBP"}
_ALLOWED_CONTENT_TYPES = {
    "image/png",
    "image/jpeg",
    "image/jpg",
    "image/webp",
}
_SAFE_FILENAME_RE = re.compile(r"^[a-zA-Z0-9_-]{8,100}\.(png|jpg|jpeg|webp)$")


def get_profile_images_dir() -> Path:
    """Return directory for sanitized user profile images, creating it if needed."""
    export_dir = Path(get_settings().EXPORT_STORAGE_DIR).resolve()
    target = export_dir.parent / "profile_images"
    target.mkdir(parents=True, exist_ok=True)
    return target


def build_profile_image_url(profile_image_path: Optional[str]) -> Optional[str]:
    """Convert stored safe filename into public API image URL."""
    if not profile_image_path or not _SAFE_FILENAME_RE.match(profile_image_path):
        return None
    return f"/api/profile-images/{profile_image_path}"


def save_uploaded_profile_image(
    user_id: str,
    raw_bytes: bytes,
    content_type: Optional[str] = None,
) -> str:
    """Validate, strip EXIF/polyglot payloads via Pillow, resize <=512px, and save as PNG."""
    if not raw_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded profile image file is empty.",
        )
    if len(raw_bytes) > MAX_PROFILE_IMAGE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Profile image exceeds maximum size of 2 MB.",
        )

    ct_norm = (content_type or "").split(";")[0].strip().lower()
    if ct_norm and ct_norm not in _ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported image format. Please upload PNG, JPEG, or WebP.",
        )

    try:
        with Image.open(BytesIO(raw_bytes)) as probe:
            probe.verify()
        with Image.open(BytesIO(raw_bytes)) as img:
            if (img.format or "").upper() not in _ALLOWED_PIL_FORMATS:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Unsupported image encoding. Only PNG, JPEG, and WebP are permitted.",
                )
            normalized = ImageOps.exif_transpose(img)
            if normalized.mode not in ("RGB", "RGBA"):
                normalized = normalized.convert("RGBA" if "A" in normalized.getbands() else "RGB")
            normalized.thumbnail((512, 512), Image.Resampling.LANCZOS)

            safe_uid = re.sub(r"[^a-zA-Z0-9-]", "", user_id)[:36] or "user"
            filename = f"{safe_uid}_{uuid.uuid4().hex[:12]}.png"
            dest = get_profile_images_dir() / filename
            normalized.save(dest, format="PNG", optimize=True)
            return filename
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or corrupted image file.",
        ) from exc


def delete_profile_image_file(profile_image_path: Optional[str]) -> None:
    """Safely delete an existing stored profile image file if inside profile_images dir."""
    resolved = resolve_profile_image_file(profile_image_path)
    if resolved is not None and resolved.exists():
        resolved.unlink(missing_ok=True)


def resolve_profile_image_file(filename: Optional[str]) -> Optional[Path]:
    """Validate safe filename regex and verify resolved path remains within profile_images dir."""
    if not filename or not _SAFE_FILENAME_RE.match(filename):
        return None
    base_dir = get_profile_images_dir().resolve()
    candidate = (base_dir / filename).resolve()
    if not candidate.is_relative_to(base_dir) or not candidate.is_file():
        return None
    return candidate
