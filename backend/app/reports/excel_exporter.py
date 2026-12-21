from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

SHEET_NAMES = [
    "All Businesses",
    "No Website",
    "HTTPS Websites",
    "HTTP Websites",
    "Security Issues",
    "SEO Issues",
    "Missing Contact Information",
    "Business Intelligence",
    "High Opportunity Businesses",
    "Audit History",
    "Summary Dashboard",
]

_HEADER_FILL = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
_HEADER_FONT = Font(color="FFFFFF", bold=True, size=10)


def _write_df_sheet(wb: Workbook, title: str, rows: list[dict[str, Any]], empty_cols: list[str]) -> None:
    ws = wb.create_sheet(title=title)
    df = pd.DataFrame(rows) if rows else pd.DataFrame(columns=empty_cols)

    headers = list(df.columns)
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="left", vertical="center")

    for row in df.itertuples(index=False, name=None):
        ws.append(["" if pd.isna(v) else v for v in row])

    sample_rows = list(df.head(100).itertuples(index=False, name=None))
    for col_idx, col_name in enumerate(headers, start=1):
        max_len = max([len(str(col_name))] + [len(str(r[col_idx - 1])) for r in sample_rows])
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 4, 14), 48)
    ws.freeze_panes = "A2"


def generate_excel_workbook(
    output_path: Path,
    *,
    organization_name: str,
    brand_email: str = "",
    brand_phone: str = "",
    business_rows: list[dict[str, Any]],
    security_issue_rows: list[dict[str, Any]],
    seo_issue_rows: list[dict[str, Any]],
    intelligence_rows: list[dict[str, Any]],
    history_rows: list[dict[str, Any]],
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    # Remove default sheet after creating ours
    default_ws = wb.active

    base_cols = [
        "Business ID",
        "Company Name",
        "Category",
        "Has Website",
        "Website Classification",
        "Website",
        "Website Accuracy (%)",
        "Changes To Be Done",
        "SSL Certified",
        "Email ID",
        "Contact Number",
        "Location",
        "Business Status",
        "Established Year",
        "Google Rating / Reviews",
        "Map Authenticity Status",
        "Suspicious / Authenticity Signals",
        "Website Activity",
        "Extra Details (Tips & Whom to Contact)",
        "Company Bio Description",
        "Tech Health Actual (/65)",
        "Tech Health (/100)",
        "Opportunity Score",
        "Social Score (/100)",
        "Social Actual (/65)",
        "Combined Avg (/65)",
        "Combined Avg (/100)",
        "Instagram Status",
        "Social Avg Completeness (%)",
        "Meta Ads Status",
        "Google Ads Status",
        "Assigned To",
        "Verification Status",
        "Follow-up Status",
        "Last Audited",
    ]

    no_website_rows = [r for r in business_rows if r.get("Website Classification") == "No Website"]
    https_rows = [r for r in business_rows if r.get("Website Classification") == "HTTPS Website"]
    http_rows = [r for r in business_rows if r.get("Website Classification") == "HTTP Only"]
    missing_contact_rows = [
        r for r in business_rows if not r.get("Contact Number") or not r.get("Email ID")
    ]
    high_opp_rows = sorted(
        [r for r in business_rows if (r.get("Opportunity Score") or 0) >= 35],
        key=lambda x: x.get("Opportunity Score") or 0,
        reverse=True,
    )

    _write_df_sheet(wb, "All Businesses", business_rows, base_cols)
    _write_df_sheet(wb, "No Website", no_website_rows, base_cols)
    _write_df_sheet(wb, "HTTPS Websites", https_rows, base_cols)
    _write_df_sheet(wb, "HTTP Websites", http_rows, base_cols)
    _write_df_sheet(
        wb,
        "Security Issues",
        security_issue_rows,
        ["Business Name", "Website", "Severity", "Code", "Title", "Evidence", "Recommendation", "Detected At"],
    )
    _write_df_sheet(
        wb,
        "SEO Issues",
        seo_issue_rows,
        ["Business Name", "Website", "Severity", "Code", "Title", "Evidence", "Recommendation", "Detected At"],
    )
    _write_df_sheet(wb, "Missing Contact Information", missing_contact_rows, base_cols)
    _write_df_sheet(
        wb,
        "Business Intelligence",
        intelligence_rows,
        ["Business Name", "Provider", "Confidence", "Overview", "Suggested Services", "Next Steps", "Generated At"],
    )
    _write_df_sheet(wb, "High Opportunity Businesses", high_opp_rows, base_cols)
    _write_df_sheet(
        wb,
        "Audit History",
        history_rows,
        ["Business Name", "Previous Status", "Current Status", "Resolved Issues", "New Issues", "Recorded At"],
    )

    # Sheet 11: Summary Dashboard
    summary_rows = [
        {"Metric": "Prepared By (Agency / Brand)", "Value": organization_name},
        {"Metric": "Contact Email / Phone", "Value": " | ".join(p for p in [brand_email, brand_phone] if p) or "—"},
        {"Metric": "Generated At (UTC)", "Value": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")},
        {"Metric": "Total Businesses", "Value": len(business_rows)},
        {"Metric": "No Website", "Value": len(no_website_rows)},
        {"Metric": "HTTPS Websites", "Value": len(https_rows)},
        {"Metric": "HTTP Only Websites", "Value": len(http_rows)},
        {"Metric": "Security Findings", "Value": len(security_issue_rows)},
        {"Metric": "SEO Findings", "Value": len(seo_issue_rows)},
        {"Metric": "Missing Contact Information", "Value": len(missing_contact_rows)},
        {"Metric": "High Opportunity Businesses (>=35)", "Value": len(high_opp_rows)},
    ]
    _write_df_sheet(wb, "Summary Dashboard", summary_rows, ["Metric", "Value"])

    wb.remove(default_ws)
    wb.save(output_path)
    return output_path
