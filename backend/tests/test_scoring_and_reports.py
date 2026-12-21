from pathlib import Path

from openpyxl import load_workbook

from app.intelligence.remediation_engine import build_remediation_items
from app.intelligence.scoring_engine import calculate_dual_scores
from app.intelligence.social_averages import compute_social_and_combined_summary
from app.reports.excel_exporter import SHEET_NAMES, generate_excel_workbook
from app.reports.pdf_exporter import generate_pdf_report


def test_dual_scoring_separates_health_and_opportunity() -> None:
    http_findings = [
        {"code": "NO_HTTPS", "title": "HTTP Only", "description": "No TLS", "recommendation": "Enable HTTPS"},
        {"code": "MISSING_META_DESCRIPTION", "title": "Missing meta", "description": "No meta", "recommendation": "Add meta"},
    ]
    res = calculate_dual_scores(
        classification="HTTP Only",
        ssl_data={"has_https": False, "certificate_valid": False},
        seo_data={"page_title": "Home", "meta_description": None, "h1_count": 1, "has_mobile_viewport": True, "has_contact_page": True, "has_sitemap_xml": False, "broken_links_count": 0},
        findings=http_findings,
        has_identity_conflict=False,
        has_missing_contact=True,
    )
    assert 0 <= res["technical_health_score"] <= 65
    assert 0 <= res["opportunity_score"] <= 65
    tb = res["technical_breakdown"]
    assert tb["maximum_score"] == 65
    assert tb["opportunity_max"] == 65
    assert 0 <= tb["raw_score"] <= 65
    assert res["technical_health_score"] == float(min(65, round(tb["raw_score"])))
    assert tb["availability_max"] == 16
    assert tb["security_max"] == 23
    assert tb["seo_max"] == 26
    signal_keys = {s["signal_key"] for s in res["opportunity_signals"]}
    assert "http_only" in signal_keys
    assert "missing_meta_description" in signal_keys


def test_combined_average_and_social_averages() -> None:
    tech_stub = type(
        "TechScore",
        (),
        {
            "technical_health_score": 39.0,
            "opportunity_score": 45.0,
            "technical_breakdown": {
                "raw_score": 39.0,
                "maximum_score": 65,
                "display_score": 39,
                "opportunity_raw": 45.0,
                "opportunity_max": 65,
            },
        },
    )()
    dp_stub = type(
        "DPScore",
        (),
        {"raw_score": 52.0, "maximum_score": 65, "display_score": 52},
    )()
    summary = compute_social_and_combined_summary(
        profiles=[
            {"id": "p1", "platform": "instagram", "profile_url": "https://instagram.com/abc", "status": "Active"},
            {"id": "p2", "platform": "facebook", "profile_url": "https://facebook.com/abc", "status": "Irregular"},
        ],
        latest_audits=[
            {"platform": "instagram", "status_label": "Active", "profile_completeness_pct": 80.0},
            {"platform": "facebook", "status_label": "Irregular", "profile_completeness_pct": 60.0},
        ],
        activity_metrics=[
            {"platform": "instagram", "posts_30d": 6, "posts_90d": 18},
            {"platform": "facebook", "posts_30d": 2, "posts_90d": 6},
        ],
        latest_tech_score=tech_stub,
        latest_dp_score=dp_stub,
    )
    assert summary["technical_health_raw"] == 39.0
    assert summary["technical_health_display"] == 39
    assert summary["social_score_raw"] == 52.0
    assert summary["social_score_display"] == 52
    assert summary["combined_average_raw"] == 45.5
    assert summary["combined_average_display"] == 46
    assert summary["opportunity_raw"] == 45.0
    assert summary["opportunity_display"] == 45
    assert summary["social_averages"]["instagram_status"] == "Active"
    assert summary["social_averages"]["avg_completeness_pct"] == 70.0
    assert summary["social_averages"]["avg_posts_30d"] == 4.0
    assert summary["social_averages"]["avg_posts_90d"] == 12.0


def test_remediation_items_generation() -> None:
    items = build_remediation_items(
        "biz-1",
        "HTTP Only",
        [{"id": "f1", "code": "NO_HTTPS", "title": "No HTTPS", "description": "Plain HTTP", "recommendation": "Use TLS"}],
    )
    assert len(items) == 1
    assert items[0]["complexity"] == "Low"
    assert len(items[0]["implementation_steps"]) >= 2


def test_excel_and_pdf_generation(tmp_path: Path) -> None:
    xlsx_path = tmp_path / "test_report.xlsx"
    generate_excel_workbook(
        xlsx_path,
        organization_name="Test Agency",
        business_rows=[
            {
                "Business ID": "1",
                "Company Name": "Test Co",
                "Category": "Waterproofing",
                "Has Website": "Yes",
                "Website Classification": "HTTP Only",
                "Website": "http://test.example",
                "Website Accuracy (%)": 45.0,
                "Changes To Be Done": "Enable HTTPS",
                "SSL Certified": "No (HTTP Only)",
                "Email ID": "",
                "Contact Number": "",
                "Location": "Pune, MH, India",
                "Website Activity": "Active (HTTP 200)",
                "Extra Details (Tips & Whom to Contact)": "Tip: Lead with SSL",
                "Company Bio Description": "Test Co in Pune",
                "Tech Health Actual (/65)": "29.25/65",
                "Tech Health (/100)": 45,
                "Opportunity Score": 60.0,
                "Social Score (/100)": 80,
                "Social Actual (/65)": "52.0/65",
                "Combined Avg (/65)": "40.62/65",
                "Combined Avg (/100)": 62,
                "Instagram Status": "Active",
                "Social Avg Completeness (%)": 75.0,
                "Meta Ads Status": "No ads found in checked sources",
                "Google Ads Status": "Unable to verify",
                "Assigned To": "Unassigned",
                "Verification Status": "unverified",
                "Follow-up Status": "new",
                "Last Audited": "2026-12-16",
            }
        ],
        security_issue_rows=[],
        seo_issue_rows=[],
        intelligence_rows=[],
        history_rows=[],
    )
    assert xlsx_path.exists()
    wb = load_workbook(xlsx_path)
    assert wb.sheetnames == SHEET_NAMES

    pdf_path = tmp_path / "test_report.pdf"
    generate_pdf_report(
        pdf_path,
        organization_name="Test Agency",
        businesses_payload=[
            {
                "business": {
                    "name": "Test Co",
                    "category": "Waterproofing",
                    "city": "Pune",
                    "country": "India",
                    "website_classification": "HTTP Only",
                },
                "scores": {"technical_health_score": 45, "opportunity_score": 60},
                "findings": [{"severity": "High", "category": "security", "title": "No HTTPS", "evidence": "HTTP scheme"}],
                "ai_report": {"provider": "deterministic_rules", "business_overview": "Sample overview", "suggested_services": []},
            }
        ],
    )
    assert pdf_path.exists()
    assert pdf_path.read_bytes().startswith(b"%PDF-")
