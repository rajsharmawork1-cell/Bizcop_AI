"""Safe validation and local storage for Employee & Intern photos and documents."""

import re
import uuid
from io import BytesIO
from pathlib import Path
from typing import Optional

from fastapi import HTTPException, status
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import get_settings

MAX_STAFF_PHOTO_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_STAFF_DOC_BYTES = 10 * 1024 * 1024  # 10 MB

_ALLOWED_PIL_FORMATS = {"PNG", "JPEG", "WEBP"}
_ALLOWED_PHOTO_CONTENT_TYPES = {"image/png", "image/jpeg", "image/jpg", "image/webp"}
_ALLOWED_DOC_EXTENSIONS = {
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".doc",
    ".docx",
    ".txt",
    ".csv",
    ".xlsx",
    ".xls",
}
_SAFE_PHOTO_RE = re.compile(r"^[a-zA-Z0-9_-]{8,100}\.(png|jpg|jpeg|webp)$")
_SAFE_DOC_RE = re.compile(r"^[a-zA-Z0-9_-]{8,120}\.[a-z0-9]{2,6}$")


def get_staff_photos_dir() -> Path:
    export_dir = Path(get_settings().EXPORT_STORAGE_DIR).resolve()
    target = export_dir.parent / "staff_photos"
    target.mkdir(parents=True, exist_ok=True)
    return target


def get_staff_documents_dir() -> Path:
    export_dir = Path(get_settings().EXPORT_STORAGE_DIR).resolve()
    target = export_dir.parent / "staff_documents"
    target.mkdir(parents=True, exist_ok=True)
    return target


def build_staff_photo_url(photo_path: Optional[str]) -> Optional[str]:
    if not photo_path or not _SAFE_PHOTO_RE.match(photo_path):
        return None
    return f"/api/staff/photos/{photo_path}"


def save_staff_photo(
    staff_id: str,
    raw_bytes: bytes,
    content_type: Optional[str] = None,
) -> str:
    if not raw_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded photograph file is empty.",
        )
    if len(raw_bytes) > MAX_STAFF_PHOTO_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Profile photograph exceeds maximum size of 2 MB.",
        )
    ct_norm = (content_type or "").split(";")[0].strip().lower()
    if ct_norm and ct_norm not in _ALLOWED_PHOTO_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported photograph format. Upload PNG, JPEG, or WebP.",
        )
    try:
        with Image.open(BytesIO(raw_bytes)) as probe:
            probe.verify()
        with Image.open(BytesIO(raw_bytes)) as img:
            if (img.format or "").upper() not in _ALLOWED_PIL_FORMATS:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Unsupported photograph encoding.",
                )
            normalized = ImageOps.exif_transpose(img)
            if normalized.mode not in ("RGB", "RGBA"):
                normalized = normalized.convert("RGBA" if "A" in normalized.getbands() else "RGB")
            normalized.thumbnail((512, 512), Image.Resampling.LANCZOS)
            safe_sid = re.sub(r"[^a-zA-Z0-9-]", "", staff_id)[:36] or "staff"
            filename = f"{safe_sid}_{uuid.uuid4().hex[:12]}.png"
            dest = get_staff_photos_dir() / filename
            normalized.save(dest, format="PNG", optimize=True)
            return filename
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or corrupted image file.",
        ) from exc


def resolve_staff_photo(filename: Optional[str]) -> Optional[Path]:
    if not filename or not _SAFE_PHOTO_RE.match(filename):
        return None
    base_dir = get_staff_photos_dir().resolve()
    candidate = (base_dir / filename).resolve()
    if not candidate.is_relative_to(base_dir) or not candidate.is_file():
        return None
    return candidate


def delete_staff_photo_file(filename: Optional[str]) -> None:
    resolved = resolve_staff_photo(filename)
    if resolved is not None and resolved.exists():
        resolved.unlink(missing_ok=True)


def save_staff_document(
    staff_id: str,
    original_filename: str,
    raw_bytes: bytes,
) -> tuple[str, str]:
    """Validate and save a staff document; returns (clean_original_name, stored_filename)."""
    if not raw_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Document '{original_filename}' is empty.",
        )
    if len(raw_bytes) > MAX_STAFF_DOC_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Document '{original_filename}' exceeds maximum size of 10 MB.",
        )
    clean_orig = Path(original_filename or "document.pdf").name.strip() or "document.pdf"
    ext = Path(clean_orig).suffix.lower()
    if ext not in _ALLOWED_DOC_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Unsupported document type '{ext or 'unknown'}'. "
                "Allowed: PDF, PNG, JPG, WebP, DOC, DOCX, TXT, CSV, XLSX, XLS."
            ),
        )
    safe_sid = re.sub(r"[^a-zA-Z0-9-]", "", staff_id)[:36] or "staff"
    stored_filename = f"{safe_sid}_{uuid.uuid4().hex[:12]}{ext}"
    dest = get_staff_documents_dir() / stored_filename
    dest.write_bytes(raw_bytes)
    return clean_orig[:255], stored_filename


def resolve_staff_document(stored_filename: Optional[str]) -> Optional[Path]:
    if not stored_filename or not _SAFE_DOC_RE.match(stored_filename):
        return None
    base_dir = get_staff_documents_dir().resolve()
    candidate = (base_dir / stored_filename).resolve()
    if not candidate.is_relative_to(base_dir) or not candidate.is_file():
        return None
    return candidate


def delete_staff_document_file(stored_filename: Optional[str]) -> None:
    resolved = resolve_staff_document(stored_filename)
    if resolved is not None and resolved.exists():
        resolved.unlink(missing_ok=True)
