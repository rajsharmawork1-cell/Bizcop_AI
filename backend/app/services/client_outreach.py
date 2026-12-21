import smtplib
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Any, Optional


def build_client_pitch_email(
    *,
    business: dict[str, Any],
    classification: str,
    tech_score_display: Optional[int],
    findings: list[dict[str, Any]],
    social_averages: Optional[dict[str, Any]],
    agency_name: str,
    sender_name: str,
    brand_email: str = "",
    brand_phone: str = "",
) -> dict[str, Any]:
    """Draft a factual, business-specific outreach email pitching digital & ad management with attached report."""
    biz_name = business["name"]
    category = business.get("category") or "Business"
    location_parts = [
        p
        for p in [
            business.get("locality"),
            business.get("city"),
            business.get("state"),
            business.get("country"),
        ]
        if p
    ]
    location_str = ", ".join(location_parts) if location_parts else "your area"

    highlights: list[str] = []
    if classification == "No Website":
        highlights.append("No active official website is currently linked to your listing.")
    else:
        if tech_score_display is not None:
            highlights.append(f"Current Website Technical Health Score: {min(65, tech_score_display)}% / 100%.")
        highlights.append(f"Website Status: {classification}.")

    for f in findings[:3]:
        highlights.append(f"{f['title']} ({f['severity']})")

    ig_status = (social_averages or {}).get("instagram_status")
    if ig_status == "Not Provided":
        highlights.append("No verified social media / Instagram growth campaign detected in checked links.")
    elif ig_status:
        highlights.append(f"Instagram Status observed: {ig_status}.")

    bullets_text = "\n".join(f"- {h}" for h in highlights) if highlights else "- Foundational website & ad review completed."

    subject = f"{biz_name} — Website & Digital Advertising Audit Report ({category})"

    contact_footer_parts = [p for p in [sender_name, agency_name, brand_phone, brand_email] if p]
    signature = "\n".join(contact_footer_parts) if contact_footer_parts else agency_name

    body = (
        f"Hello {biz_name} Team,\n\n"
        f"We noticed the great work you are doing in {category} in {location_str}, and our team ran a quick technical & digital presence audit on your online profile.\n\n"
        f"Key observations from your attached Audit Report:\n"
        f"{bullets_text}\n\n"
        f"We understand that managing daily operations for your {category} business takes most of your time. "
        f"If you don't have the time to manage website updates, local SEO, social media, and digital advertising for {biz_name}, "
        f"{agency_name} can handle the complete digital marketing and business promotion for you — from fixing website issues to running targeted local ads so customers find you first.\n\n"
        f"Please find your detailed Website & Digital Presence Audit Report PDF attached to this email.\n\n"
        f"Would you be open to a quick 10-minute call this week to walk through these findings?\n\n"
        f"Best regards,\n"
        f"{signature}"
    )

    return {
        "to_email": business.get("primary_email") or "",
        "subject": subject,
        "body": body,
        "highlights": highlights,
    }


def send_smtp_email_with_attachment(
    *,
    smtp_host: str,
    smtp_port: int,
    smtp_user: str,
    smtp_password: str,
    from_email: str,
    use_tls: bool,
    to_email: str,
    subject: str,
    body: str,
    attachment_path: Optional[Path] = None,
    attachment_filename: Optional[str] = None,
) -> None:
    """Send a plain-text email with an optional PDF report attachment via SMTP."""
    msg = MIMEMultipart()
    msg["From"] = from_email
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))

    if attachment_path and attachment_path.exists():
        pdf_bytes = attachment_path.read_bytes()
        part = MIMEApplication(pdf_bytes, _subtype="pdf")
        fname = attachment_filename or attachment_path.name
        part.add_header("Content-Disposition", "attachment", filename=fname)
        msg.attach(part)

    with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as server:
        if use_tls:
            server.starttls()
        if smtp_user and smtp_password:
            server.login(smtp_user, smtp_password)
        server.send_message(msg)
