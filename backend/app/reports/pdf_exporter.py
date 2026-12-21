import html
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def generate_pdf_report(
    output_path: Path,
    *,
    organization_name: str,
    brand_email: str = "",
    brand_phone: str = "",
    brand_footer: str = "",
    businesses_payload: list[dict[str, Any]],
) -> Path:
    """
    Generate an agency-ready PDF report containing verified company info,
    website audit status, security & SEO findings, AI recommendations,
    scores, evidence references, and generation timestamp.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        leftMargin=36,
        rightMargin=36,
        topMargin=42,
        bottomMargin=36,
        title="BizScope AI — Digital Presence & Website Intelligence Report",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "BizScopeTitle",
        parent=styles["Heading1"],
        fontSize=18,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=6,
    )
    h2_style = ParagraphStyle(
        "BizScopeH2",
        parent=styles["Heading2"],
        fontSize=13,
        textColor=colors.HexColor("#1E3A8A"),
        spaceBefore=10,
        spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "BizScopeBody",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13,
        textColor=colors.HexColor("#1E293B"),
    )

    story: list[Any] = []
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    story.append(Paragraph(f"{organization_name} — Business Intelligence Report", title_style))
    contact_line = " | ".join(p for p in [brand_email, brand_phone] if p)
    story.append(
        Paragraph(
            f"Prepared by: <b>{organization_name}</b>"
            + (f" ({contact_line})" if contact_line else "")
            + f" &nbsp;|&nbsp; Generated: {generated_at} &nbsp;|&nbsp; Businesses Included: {len(businesses_payload)}",
            body_style,
        )
    )
    story.append(Spacer(1, 14))

    for idx, item in enumerate(businesses_payload, start=1):
        biz = item["business"]
        scores = item.get("scores") or {}
        findings = item.get("findings") or []
        ai_rep = item.get("ai_report") or {}

        story.append(Paragraph(f"{idx}. {biz['name']} ({biz.get('category', 'Business')})", h2_style))

        meta_table_data = [
            ["Address", biz.get("address") or "Not recorded", "City / Country", f"{biz.get('city') or '-'}, {biz.get('country') or '-'}"],
            ["Phone", biz.get("primary_phone") or "Not recorded", "Email", biz.get("primary_email") or "Not recorded"],
            ["Website", biz.get("website_url") or "No Website", "Classification", biz.get("website_classification") or "Unknown"],
            [
                "Tech Health Score",
                f"{scores.get('technical_health_score', 'N/A')}% / 100%",
                "Opportunity Score",
                f"{scores.get('opportunity_score', 'N/A')}% / 100%",
            ],
        ]
        tbl = Table(meta_table_data, colWidths=[95, 165, 95, 165])
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
                    ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#F1F5F9")),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                    ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                    ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("PADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(tbl)
        story.append(Spacer(1, 8))

        if findings:
            story.append(Paragraph("<b>Evidence-Backed Technical, Security & SEO Findings</b>", body_style))
            f_rows = [["Severity", "Category", "Finding", "Evidence"]]
            for f in findings[:12]:
                f_rows.append(
                    [
                        f.get("severity", ""),
                        f.get("category", ""),
                        Paragraph(html.escape(str(f.get("title", ""))), body_style),
                        Paragraph(html.escape(str(f.get("evidence", ""))[:180]), body_style),
                    ]
                )
            f_tbl = Table(f_rows, colWidths=[60, 65, 175, 220])
            f_tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                        ("FONTSIZE", (0, 0), (-1, -1), 8),
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("PADDING", (0, 0), (-1, -1), 4),
                    ]
                )
            )
            story.append(f_tbl)
            story.append(Spacer(1, 8))

        if ai_rep:
            story.append(
                Paragraph(
                    f"<b>AI Intelligence Summary ({ai_rep.get('provider', 'rules')})</b>: {ai_rep.get('business_overview', '')}",
                    body_style,
                )
            )
            services = ai_rep.get("suggested_services") or []
            if services:
                svc_text = "; ".join(f"{s.get('service')} ({s.get('reason')})" for s in services[:4])
                story.append(Paragraph(f"<b>Suggested Services:</b> {svc_text}", body_style))
            story.append(Spacer(1, 8))

        story.append(Spacer(1, 10))

    if brand_footer:
        story.append(Spacer(1, 8))
        story.append(Paragraph(f"<i>{brand_footer}</i>", body_style))

    doc.build(story)
    return output_path
