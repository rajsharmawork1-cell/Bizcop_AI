from typing import Any, Optional

from app.intelligence.social_averages import cap_display_65
from app.models.audit import BusinessScore, SEOAudit, SSLAudit, WebsiteAudit, WebsiteFinding
from app.models.business import Business, BusinessWebsite


def build_master_fields(
    *,
    biz: Business,
    website: Optional[BusinessWebsite],
    latest_audit: Optional[WebsiteAudit],
    ssl_audit: Optional[SSLAudit],
    seo_audit: Optional[SEOAudit],
    findings: list[WebsiteFinding],
    score: Optional[BusinessScore],
) -> dict[str, Any]:
    classification = (
        website.classification
        if website is not None
        else ("Pending Audit" if biz.website_url else "No Website")
    )
    has_website = "Yes" if biz.website_url else "No"

    # SSL Certified status
    if not biz.website_url or classification == "No Website":
        ssl_certified = "N/A (No Website)"
    elif ssl_audit is None:
        ssl_certified = "Not Checked"
    elif not ssl_audit.has_https:
        ssl_certified = "No (HTTP Only)"
    elif ssl_audit.certificate_valid:
        ssl_certified = (
            f"Yes (Valid TLS, expires in {ssl_audit.days_until_expiry}d)"
            if ssl_audit.days_until_expiry is not None
            else "Yes (Valid TLS)"
        )
    else:
        ssl_certified = "No (Invalid / Expired TLS)"

    # Website Accuracy & Changes Needed (out of 65, capped <= 65% display)
    website_accuracy: Optional[float] = None
    if score is not None:
        tb = score.technical_breakdown or {}
        if isinstance(tb, dict) and tb.get("raw_score") is not None and tb.get("maximum_score") == 65:
            website_accuracy = float(cap_display_65(float(tb["raw_score"])))
        else:
            website_accuracy = float(cap_display_65((float(score.technical_health_score) / 100.0) * 65.0))
    if not biz.website_url:
        changes_needed = "Build mobile-first HTTPS website with Services, About, and Contact pages"
    elif not latest_audit:
        changes_needed = "Run audit to evaluate website accuracy and required fixes"
    elif findings:
        changes_needed = "; ".join(f.recommendation for f in findings[:4])
    else:
        changes_needed = "Core SSL, availability, and on-page SEO checks passed"

    # Website Activity
    if not biz.website_url:
        website_activity = "No Website"
    elif latest_audit is None:
        website_activity = "Pending Audit"
    elif website and website.is_reachable:
        ms = f"{latest_audit.response_time_ms:.0f} ms" if latest_audit.response_time_ms else "N/A"
        website_activity = f"Active (HTTP {latest_audit.http_status or 200}, {ms})"
    else:
        website_activity = f"Inactive / {classification}"

    # Grounded Company Bio Description
    loc = ", ".join(p for p in [biz.locality, biz.city, biz.state, biz.country] if p)
    if biz.description:
        company_bio = biz.description
    elif seo_audit and seo_audit.meta_description:
        company_bio = seo_audit.meta_description
    else:
        company_bio = f"{biz.name} operates in {biz.category}" + (f" in {loc}." if loc else ".")

    # Extra Details (Tips & Whom to Contact — strictly factual channels, never fabricated names)
    contact_channels: list[str] = []
    if biz.primary_phone:
        contact_channels.append(f"Phone: {biz.primary_phone}")
    if biz.primary_email:
        contact_channels.append(f"Email: {biz.primary_email}")
    if seo_audit and seo_audit.has_contact_page and biz.website_url:
        contact_channels.append(f"Official Contact Page ({biz.website_url})")

    whom_to_contact = (
        " | ".join(contact_channels)
        if contact_channels
        else "No public email/phone listed; verify official contact via directory or site visit"
    )

    if not biz.website_url:
        tip = "Tip: Pitch foundational website + Google Business Profile optimization + WhatsApp inquiry integration."
    elif ssl_certified.startswith("No"):
        tip = "Tip: Lead with browser 'Not Secure' SSL/HTTPS fix before pitching SEO or redesign."
    elif findings:
        tip = f"Tip: Highlight top issue ({findings[0].title}) as a quick-win audit hook."
    else:
        tip = "Tip: Website fundamentals are healthy; pitch local SEO growth, speed tuning, or ongoing monitoring."

    extra_details_tips = f"Contact via: {whom_to_contact}. {tip}"

    return {
        "classification": classification,
        "has_website": has_website,
        "ssl_certified": ssl_certified,
        "website_accuracy": website_accuracy,
        "changes_needed": changes_needed,
        "website_activity": website_activity,
        "company_bio": company_bio,
        "extra_details_tips": extra_details_tips,
    }
