import asyncio
import logging
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentContext, get_current_context
from app.core.rate_limit import chat_rate_limiter, contact_rate_limiter
from app.db.session import get_db
from app.models.contact import ChatbotQuestion, ContactInquiry
from app.services.contact_inquiries import sync_contact_inquiries_workbook

router = APIRouter(prefix="/contact", tags=["Contact"])
logger = logging.getLogger(__name__)


def _serialize_inquiry(inquiry: ContactInquiry) -> dict[str, str | None]:
    return {
        "id": inquiry.id,
        "created_at": inquiry.created_at.isoformat(),
        "name": inquiry.name,
        "email": inquiry.email,
        "phone": inquiry.phone,
        "organization": inquiry.organization,
        "topic": inquiry.topic,
        "message": inquiry.message,
    }


def _serialize_chat_question(question: ChatbotQuestion) -> dict[str, str]:
    return {
        "id": question.id,
        "created_at": question.created_at.isoformat(),
        "question": question.question,
    }


def _require_platform_admin(ctx: CurrentContext) -> None:
    if not ctx.is_root_admin and ctx.role != "super_admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the platform administrator can view customer messages.",
        )


class ContactInquiryRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=40)
    organization: str | None = Field(default=None, max_length=160)
    topic: str = Field(min_length=2, max_length=80)
    message: str = Field(min_length=10, max_length=3000)
    privacy_notice_acknowledged: Literal[True]


class ChatbotQuestionRequest(BaseModel):
    question: str = Field(min_length=1, max_length=300)


@router.post("", status_code=status.HTTP_201_CREATED)
async def submit_contact_inquiry(
    payload: ContactInquiryRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str | bool]:
    client_ip = request.client.host if request.client else "unknown"
    contact_rate_limiter.check(f"contact:{client_ip}")

    inquiry = ContactInquiry(
        name=payload.name.strip(),
        email=str(payload.email).strip().lower(),
        phone=payload.phone.strip() if payload.phone and payload.phone.strip() else None,
        organization=(
            payload.organization.strip()
            if payload.organization and payload.organization.strip()
            else None
        ),
        topic=payload.topic.strip(),
        message=payload.message.strip(),
    )
    db.add(inquiry)
    await db.commit()
    await db.refresh(inquiry)
    spreadsheet_synced = True
    try:
        await asyncio.to_thread(sync_contact_inquiries_workbook, [_serialize_inquiry(inquiry)])
    except OSError:
        logger.exception("Contact message was saved, but workbook synchronization failed")
        spreadsheet_synced = False
    return {
        "message": "Thanks for getting in touch. Your message has been received.",
        "spreadsheet_synced": spreadsheet_synced,
    }


@router.post("/chat-messages", status_code=status.HTTP_201_CREATED)
async def record_chatbot_question(
    payload: ChatbotQuestionRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str | bool]:
    client_ip = request.client.host if request.client else "unknown"
    chat_rate_limiter.check(f"chat:{client_ip}")
    text = payload.question.strip()
    if not text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Question cannot be blank.",
        )

    question = ChatbotQuestion(question=text)
    db.add(question)
    await db.commit()
    await db.refresh(question)
    spreadsheet_synced = True
    try:
        await asyncio.to_thread(
            sync_contact_inquiries_workbook,
            [],
            [_serialize_chat_question(question)],
        )
    except OSError:
        logger.exception("Chatbot question was saved, but workbook synchronization failed")
        spreadsheet_synced = False
    return {"id": question.id, "spreadsheet_synced": spreadsheet_synced}


@router.get("/inquiries")
async def list_contact_inquiries(
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    _require_platform_admin(ctx)
    inquiries = (
        await db.execute(
            select(ContactInquiry).order_by(ContactInquiry.created_at.desc())
        )
    ).scalars().all()
    questions = (
        await db.execute(
            select(ChatbotQuestion).order_by(ChatbotQuestion.created_at.desc())
        )
    ).scalars().all()
    records = [_serialize_inquiry(inquiry) for inquiry in inquiries]
    chat_messages = [_serialize_chat_question(question) for question in questions]
    synced = True
    try:
        await asyncio.to_thread(sync_contact_inquiries_workbook, records, chat_messages)
    except OSError:
        logger.exception("Unable to synchronize contact inquiry workbook from the admin inbox")
        synced = False
    return {
        "items": records,
        "chat_messages": chat_messages,
        "spreadsheet_synced": synced,
        "spreadsheet_name": "contact_inquiries.xlsx",
    }


@router.get("/inquiries/export")
async def download_contact_inquiries_workbook(
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    _require_platform_admin(ctx)
    inquiries = (
        await db.execute(
            select(ContactInquiry).order_by(ContactInquiry.created_at.asc())
        )
    ).scalars().all()
    questions = (
        await db.execute(
            select(ChatbotQuestion).order_by(ChatbotQuestion.created_at.asc())
        )
    ).scalars().all()
    records = [_serialize_inquiry(inquiry) for inquiry in inquiries]
    chat_messages = [_serialize_chat_question(question) for question in questions]
    try:
        path: Path = await asyncio.to_thread(
            sync_contact_inquiries_workbook, records, chat_messages
        )
    except OSError as exc:
        logger.exception("Unable to synchronize contact inquiry workbook for download")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The local monitoring workbook is unavailable. Check the configured export folder.",
        ) from exc
    return FileResponse(
        path,
        filename=path.name,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
