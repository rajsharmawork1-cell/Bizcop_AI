import os
import tempfile
from pathlib import Path
from threading import Lock
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.worksheet import Worksheet

from app.core.config import get_settings

_WORKBOOK_NAME = "contact_inquiries.xlsx"
_CONTACT_SHEET_NAME = "Contact Messages"
_CHAT_SHEET_NAME = "Chatbot Questions"
_CONTACT_HEADERS = (
    "Message ID",
    "Received (UTC)",
    "Name",
    "Email",
    "Phone",
    "Organization",
    "Topic",
    "Message",
)
_CHAT_HEADERS = ("Message ID", "Received (UTC)", "Question")
_WORKBOOK_LOCK = Lock()


def _safe_cell(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
        return f"'{value}"
    return value


def _workbook_path() -> Path:
    return Path(get_settings().EXPORT_STORAGE_DIR).resolve() / _WORKBOOK_NAME


def _append_missing_records(
    worksheet: Worksheet,
    headers: tuple[str, ...],
    records: list[dict[str, Any]],
    fields: tuple[str, ...],
    widths: dict[str, int],
) -> bool:
    changed = False
    if worksheet.max_row == 1 and worksheet.cell(1, 1).value is None:
        for column, header in enumerate(headers, start=1):
            worksheet.cell(row=1, column=column, value=header)
        changed = True

    known_ids = {
        str(value)
        for (value,) in worksheet.iter_rows(min_row=2, max_col=1, values_only=True)
        if value is not None
    }
    for record in records:
        record_id = str(record["id"])
        if record_id in known_ids:
            continue
        worksheet.append(
            [
                record_id,
                _safe_cell(record["created_at"]),
                *(_safe_cell(record.get(field) or "") for field in fields),
            ]
        )
        known_ids.add(record_id)
        changed = True

    if changed:
        worksheet.freeze_panes = "A2"
        worksheet.auto_filter.ref = worksheet.dimensions
        for cell in worksheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1D4ED8")
            cell.alignment = Alignment(vertical="top")
        for column, width in widths.items():
            worksheet.column_dimensions[column].width = width
    return changed


def sync_contact_inquiries_workbook(
    inquiries: list[dict[str, Any]],
    chat_messages: list[dict[str, Any]] | None = None,
) -> Path:
    """Append missing contact and chatbot records to the local monitoring workbook."""
    path = _workbook_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    with _WORKBOOK_LOCK:
        if path.exists():
            workbook = load_workbook(path)
            contact_sheet = (
                workbook[_CONTACT_SHEET_NAME]
                if _CONTACT_SHEET_NAME in workbook.sheetnames
                else workbook.create_sheet(_CONTACT_SHEET_NAME)
            )
            chat_sheet = (
                workbook[_CHAT_SHEET_NAME]
                if _CHAT_SHEET_NAME in workbook.sheetnames
                else workbook.create_sheet(_CHAT_SHEET_NAME)
            )
        else:
            workbook = Workbook()
            contact_sheet = workbook.active
            contact_sheet.title = _CONTACT_SHEET_NAME
            chat_sheet = workbook.create_sheet(_CHAT_SHEET_NAME)

        contact_changed = _append_missing_records(
            contact_sheet,
            _CONTACT_HEADERS,
            inquiries,
            ("name", "email", "phone", "organization", "topic", "message"),
            {"A": 38, "B": 28, "C": 24, "D": 32, "E": 20, "F": 28, "G": 24, "H": 72},
        )
        chat_changed = _append_missing_records(
            chat_sheet,
            _CHAT_HEADERS,
            chat_messages or [],
            ("question",),
            {"A": 38, "B": 28, "C": 100},
        )

        temp_path: Path | None = None
        try:
            if contact_changed or chat_changed:
                with tempfile.NamedTemporaryFile(
                    prefix="contact_inquiries_",
                    suffix=".tmp.xlsx",
                    dir=path.parent,
                    delete=False,
                ) as temp_file:
                    temp_path = Path(temp_file.name)
                workbook.save(temp_path)
                os.replace(temp_path, path)
        finally:
            workbook.close()
            if temp_path and temp_path.exists():
                temp_path.unlink()

    return path
