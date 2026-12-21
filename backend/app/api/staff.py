"""Admin-only Employee & Intern profile management API endpoints."""

import re
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.deps import CurrentContext, require_roles
from app.core.roles import ADMIN_ROLES
from app.core.timezones import to_ist_iso
from app.db.session import get_db
from app.models.staff import StaffDocument, StaffProfile
from app.models.auth import User
from app.core.profile_crypto import decode_value
from app.schemas.staff import StaffProfileCreate, StaffProfileUpdate
from app.services.activity import log_activity
from app.services.staff_files import (
    build_staff_photo_url,
    delete_staff_document_file,
    delete_staff_photo_file,
    resolve_staff_document,
    resolve_staff_photo,
    save_staff_document,
    save_staff_photo,
)

router = APIRouter(tags=["Employee Management"])


def _serialize_staff_profile(profile: StaffProfile) -> dict[str, Any]:
    docs = [
        {
            "id": d.id,
            "original_filename": d.original_filename,
            "content_type": d.content_type,
            "file_size_bytes": d.file_size_bytes,
            "download_url": f"/api/admin/staff/{profile.id}/documents/{d.id}/download",
            "created_at": to_ist_iso(d.created_at),
        }
        for d in (profile.documents or [])
    ]
    return {
        "id": profile.id,
        "organization_id": profile.organization_id,
        "profile_category": profile.profile_category,
        "record_code": profile.record_code,
        "full_name": decode_value(profile.full_name) or profile.full_name,
        "photo_url": build_staff_photo_url(profile.profile_photo_path),
        "mobile_number": profile.mobile_number,
        "email": profile.email,
        "address": profile.address or "",
        "college_university": profile.college_university or "",
        "department": profile.department,
        "designation": profile.designation,
        "date_of_joining": profile.date_of_joining or "",
        "monthly_salary": profile.monthly_salary or "",
        "salary_stipend": profile.salary_stipend or "",
        "internship_start_date": profile.internship_start_date or "",
        "internship_end_date": profile.internship_end_date or "",
        "status": profile.status,
        "documents": docs,
        "created_at": to_ist_iso(profile.created_at),
        "updated_at": to_ist_iso(profile.updated_at),
    }


def _employee_alpha_prefix(full_name: str) -> str:
    decoded = decode_value(full_name) or full_name or ""
    letters = re.sub(r"[^A-Za-z]", "", decoded).upper()
    return (letters + "XXXXX")[:5]


async def _generate_next_record_code(
    db: AsyncSession,
    *,
    organization_id: str,
    profile_category: str,
    full_name: str = "",
) -> str:
    existing_codes = (
        await db.execute(
            select(StaffProfile.record_code).where(
                StaffProfile.organization_id == organization_id,
                StaffProfile.profile_category == profile_category,
            )
        )
    ).scalars().all()
    if profile_category == "employee":
        alpha = _employee_alpha_prefix(full_name)
        max_num = 0
        for code in existing_codes:
            m = re.search(r"(\d{5})$", code or "")
            if m:
                max_num = max(max_num, int(m.group(1)))
        return f"{alpha}{max_num + 1:05d}"
    prefix = "INT"
    max_num = 0
    pattern = re.compile(rf"^{prefix}-(\d+)$")
    for code in existing_codes:
        m = pattern.match(code or "")
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"{prefix}-{max_num + 1:04d}"


async def _load_staff_for_org(
    db: AsyncSession,
    *,
    staff_id: str,
    ctx: CurrentContext,
) -> StaffProfile:
    q = (
        select(StaffProfile)
        .options(selectinload(StaffProfile.documents))
        .execution_options(populate_existing=True)
        .where(StaffProfile.id == staff_id)
    )
    if not ctx.is_root_admin and ctx.role != "super_admin":
        q = q.where(StaffProfile.organization_id == ctx.organization.id)
    profile = (await db.execute(q)).scalar_one_or_none()
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Employee or Intern profile not found.",
        )
    return profile


@router.get("/admin/staff")
async def list_staff_profiles(
    category: Optional[str] = None,
    search: Optional[str] = None,
    status_filter: Optional[str] = None,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """List Employee and Intern profiles with category separation and search by name or ID."""
    base_org_filter = StaffProfile.organization_id == ctx.organization.id

    emp_count = int(
        (
            await db.execute(
                select(func.count(StaffProfile.id)).where(
                    base_org_filter, StaffProfile.profile_category == "employee"
                )
            )
        ).scalar_one()
        or 0
    )
    int_count = int(
        (
            await db.execute(
                select(func.count(StaffProfile.id)).where(
                    base_org_filter, StaffProfile.profile_category == "intern"
                )
            )
        ).scalar_one()
        or 0
    )

    q = (
        select(StaffProfile)
        .options(selectinload(StaffProfile.documents))
        .where(base_org_filter)
    )
    if category in ("employee", "intern"):
        q = q.where(StaffProfile.profile_category == category)
    if status_filter in ("ACTIVE", "DEACTIVATED"):
        q = q.where(StaffProfile.status == status_filter)
    if search and search.strip():
        term = f"%{search.strip()}%"
        q = q.where(
            StaffProfile.full_name.ilike(term)
            | StaffProfile.record_code.ilike(term)
            | StaffProfile.email.ilike(term)
            | StaffProfile.mobile_number.ilike(term)
            | StaffProfile.department.ilike(term)
            | StaffProfile.designation.ilike(term)
        )

    rows = (await db.execute(q.order_by(StaffProfile.created_at.desc()))).scalars().all()
    user_emails = {
        e.lower()
        for (e,) in (await db.execute(select(User.email))).all()
        if e
    }
    items = []
    for r in rows:
        item = _serialize_staff_profile(r)
        has_acc = bool(r.email and r.email.lower() in user_emails)
        item["has_platform_account"] = has_acc
        item["eligible_for_platform_account"] = (r.status == "ACTIVE") and (not has_acc)
        items.append(item)
    return {
        "items": items,
        "counts": {
            "employee": emp_count,
            "intern": int_count,
            "total": emp_count + int_count,
        },
    }


@router.post("/admin/staff", status_code=status.HTTP_201_CREATED)
async def create_staff_profile(
    payload: StaffProfileCreate,
    request: Request,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Create a new Employee (EMP-XXXX) or Intern (INT-XXXX) profile (Admin only)."""
    code = await _generate_next_record_code(
        db,
        organization_id=ctx.organization.id,
        profile_category=payload.profile_category,
    )

    is_employee = payload.profile_category == "employee"
    profile = StaffProfile(
        organization_id=ctx.organization.id,
        profile_category=payload.profile_category,
        record_code=code,
        full_name=payload.full_name.strip(),
        mobile_number=payload.mobile_number.strip(),
        email=payload.email.strip().lower(),
        address=(payload.address or "").strip() if is_employee else "",
        college_university=(payload.college_university or "").strip() if not is_employee else "",
        department=payload.department.strip(),
        designation=payload.designation.strip(),
        date_of_joining=(payload.date_of_joining or "").strip() if is_employee else "",
        monthly_salary=(payload.monthly_salary or "").strip() if is_employee else "",
        salary_stipend=(payload.salary_stipend or "").strip() if not is_employee else "",
        internship_start_date=(payload.internship_start_date or "").strip() if not is_employee else "",
        internship_end_date=(payload.internship_end_date or "").strip() if not is_employee else "",
        status="ACTIVE",
        created_by_user_id=ctx.user.id,
    )
    db.add(profile)
    await db.flush()

    await log_activity(
        db,
        action=f"admin.staff_{payload.profile_category}_created",
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        resource_type="staff_profile",
        resource_id=profile.id,
        ip_address=request.client.host if request.client else None,
        details={"record_code": code, "full_name": profile.full_name},
    )
    await db.commit()
    loaded = await _load_staff_for_org(db, staff_id=profile.id, ctx=ctx)
    return _serialize_staff_profile(loaded)


@router.patch("/admin/staff/{staff_id}")
async def update_staff_profile(
    staff_id: str,
    payload: StaffProfileUpdate,
    request: Request,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Update an existing Employee or Intern profile (Admin only)."""
    profile = await _load_staff_for_org(db, staff_id=staff_id, ctx=ctx)

    for field in (
        "full_name",
        "mobile_number",
        "address",
        "college_university",
        "department",
        "designation",
        "date_of_joining",
        "monthly_salary",
        "salary_stipend",
        "internship_start_date",
        "internship_end_date",
        "status",
    ):
        val = getattr(payload, field)
        if val is not None:
            setattr(profile, field, val.strip())

    if payload.email is not None:
        profile.email = payload.email.strip().lower()

    await log_activity(
        db,
        action="admin.staff_updated",
        organization_id=profile.organization_id,
        user_id=ctx.user.id,
        resource_type="staff_profile",
        resource_id=profile.id,
        ip_address=request.client.host if request.client else None,
        details={"record_code": profile.record_code, "status": profile.status},
    )
    await db.commit()
    loaded = await _load_staff_for_org(db, staff_id=profile.id, ctx=ctx)
    return _serialize_staff_profile(loaded)


@router.post("/admin/staff/{staff_id}/deactivate")
async def deactivate_staff_profile(
    staff_id: str,
    request: Request,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    profile = await _load_staff_for_org(db, staff_id=staff_id, ctx=ctx)
    profile.status = "DEACTIVATED"
    await log_activity(
        db,
        action="admin.staff_deactivated",
        organization_id=profile.organization_id,
        user_id=ctx.user.id,
        resource_type="staff_profile",
        resource_id=profile.id,
        ip_address=request.client.host if request.client else None,
        details={"record_code": profile.record_code},
    )
    await db.commit()
    loaded = await _load_staff_for_org(db, staff_id=profile.id, ctx=ctx)
    return _serialize_staff_profile(loaded)


@router.post("/admin/staff/{staff_id}/activate")
async def activate_staff_profile(
    staff_id: str,
    request: Request,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    profile = await _load_staff_for_org(db, staff_id=staff_id, ctx=ctx)
    profile.status = "ACTIVE"
    await log_activity(
        db,
        action="admin.staff_activated",
        organization_id=profile.organization_id,
        user_id=ctx.user.id,
        resource_type="staff_profile",
        resource_id=profile.id,
        ip_address=request.client.host if request.client else None,
        details={"record_code": profile.record_code},
    )
    await db.commit()
    loaded = await _load_staff_for_org(db, staff_id=profile.id, ctx=ctx)
    return _serialize_staff_profile(loaded)


@router.delete("/admin/staff/{staff_id}")
async def delete_staff_profile(
    staff_id: str,
    request: Request,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Permanently remove an Employee or Intern profile and its uploaded files (Admin only)."""
    profile = await _load_staff_for_org(db, staff_id=staff_id, ctx=ctx)
    photo_to_del = profile.profile_photo_path
    docs_to_del = [d.stored_filename for d in (profile.documents or [])]
    record_code = profile.record_code
    org_id = profile.organization_id

    await db.delete(profile)
    await log_activity(
        db,
        action="admin.staff_deleted",
        organization_id=org_id,
        user_id=ctx.user.id,
        resource_type="staff_profile",
        resource_id=staff_id,
        ip_address=request.client.host if request.client else None,
        details={"record_code": record_code},
    )
    await db.commit()

    delete_staff_photo_file(photo_to_del)
    for fn in docs_to_del:
        delete_staff_document_file(fn)

    return {"message": f"Profile {record_code} removed."}


@router.post("/admin/staff/{staff_id}/photo")
async def upload_staff_photo(
    staff_id: str,
    file: UploadFile = File(...),
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    profile = await _load_staff_for_org(db, staff_id=staff_id, ctx=ctx)
    raw_bytes = await file.read()
    new_filename = save_staff_photo(profile.id, raw_bytes, file.content_type)
    old_filename = profile.profile_photo_path
    profile.profile_photo_path = new_filename
    await db.commit()
    if old_filename and old_filename != new_filename:
        delete_staff_photo_file(old_filename)
    loaded = await _load_staff_for_org(db, staff_id=profile.id, ctx=ctx)
    return _serialize_staff_profile(loaded)


@router.delete("/admin/staff/{staff_id}/photo")
async def remove_staff_photo(
    staff_id: str,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    profile = await _load_staff_for_org(db, staff_id=staff_id, ctx=ctx)
    old_filename = profile.profile_photo_path
    profile.profile_photo_path = None
    await db.commit()
    delete_staff_photo_file(old_filename)
    loaded = await _load_staff_for_org(db, staff_id=profile.id, ctx=ctx)
    return _serialize_staff_profile(loaded)


@router.get("/staff/photos/{filename}")
async def serve_staff_photo(filename: str) -> FileResponse:
    file_path = resolve_staff_photo(filename)
    if file_path is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photograph not found")
    return FileResponse(
        path=file_path,
        media_type="image/png",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "public, max-age=300",
        },
    )


@router.post("/admin/staff/{staff_id}/documents")
async def upload_staff_documents(
    staff_id: str,
    files: list[UploadFile] = File(...),
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    profile = await _load_staff_for_org(db, staff_id=staff_id, ctx=ctx)
    if not files:
        raise HTTPException(status_code=400, detail="Please attach at least one document.")

    for up in files:
        raw_bytes = await up.read()
        clean_orig, stored_name = save_staff_document(
            profile.id,
            up.filename or "document.pdf",
            raw_bytes,
        )
        db.add(
            StaffDocument(
                staff_profile_id=profile.id,
                organization_id=profile.organization_id,
                original_filename=clean_orig,
                stored_filename=stored_name,
                content_type=(up.content_type or "application/octet-stream")[:120],
                file_size_bytes=len(raw_bytes),
                uploaded_by_user_id=ctx.user.id,
            )
        )
    await db.commit()
    loaded = await _load_staff_for_org(db, staff_id=profile.id, ctx=ctx)
    return _serialize_staff_profile(loaded)


@router.get("/admin/staff/{staff_id}/documents/{doc_id}/download")
async def download_staff_document(
    staff_id: str,
    doc_id: str,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    profile = await _load_staff_for_org(db, staff_id=staff_id, ctx=ctx)
    doc = next((d for d in (profile.documents or []) if d.id == doc_id), None)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    file_path = resolve_staff_document(doc.stored_filename)
    if file_path is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document file missing")
    return FileResponse(
        path=file_path,
        filename=doc.original_filename,
        media_type=doc.content_type or "application/octet-stream",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.delete("/admin/staff/{staff_id}/documents/{doc_id}")
async def delete_staff_document(
    staff_id: str,
    doc_id: str,
    ctx: CurrentContext = Depends(require_roles(*ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    profile = await _load_staff_for_org(db, staff_id=staff_id, ctx=ctx)
    doc = next((d for d in (profile.documents or []) if d.id == doc_id), None)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    stored = doc.stored_filename
    await db.delete(doc)
    await db.commit()
    delete_staff_document_file(stored)
    loaded = await _load_staff_for_org(db, staff_id=profile.id, ctx=ctx)
    return _serialize_staff_profile(loaded)
