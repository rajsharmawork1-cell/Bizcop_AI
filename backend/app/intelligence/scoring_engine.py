from typing import Any, Optional

from app.api.auth import DEFAULT_SCORING_WEIGHTS


def calculate_dual_scores(
    *,
    classification: str,
    ssl_data: Optional[dict[str, Any]],
    seo_data: Optional[dict[str, Any]],
    findings: list[dict[str, Any]],
    has_identity_conflict: bool,
    has_missing_contact: bool,
    weights: Optional[dict[str, float]] = None,
) -> dict[str, Any]:
    """
    Compute two strictly separate, explainable scores (0..100):
    1. Technical Website Health Score: measures availability, TLS/SSL, security headers, and SEO hygiene.
    2. Business Opportunity Score: weighted signal index indicating potential agency value-add areas.
       Never treated as a purchase probability.
    """
    active_weights = dict(DEFAULT_SCORING_WEIGHTS)
    if weights:
        for k, v in weights.items():
            if k in active_weights:
                active_weights[k] = float(v)

    finding_codes = {f["code"] for f in findings}

    # --- 1. Technical Website Health Score (Actual /65, Displayed /100) ---
    # Max weights: availability=16, security=23, seo=26 -> Total = 65
    if classification == "No Website":
        tech_raw_65 = 0.0
        tech_score = 0.0
        tech_breakdown = {
            "raw_score": 0.0,
            "maximum_score": 65,
            "display_score": 0,
            "availability": 0.0,
            "availability_max": 16,
            "security": 0.0,
            "security_max": 23,
            "seo": 0.0,
            "seo_max": 26,
            "note": "No website exists to evaluate technically.",
        }
    elif classification in ("Website Unreachable", "DNS Error", "Server Error"):
        tech_raw_65 = 6.5
        tech_score = float(min(65, round(tech_raw_65)))
        tech_breakdown = {
            "raw_score": tech_raw_65,
            "maximum_score": 65,
            "display_score": int(tech_score),
            "availability": 3.5,
            "availability_max": 16,
            "security": 0.0,
            "security_max": 23,
            "seo": 3.0,
            "seo_max": 26,
            "note": f"Website could not be reliably reached ({classification}).",
        }
    else:
        availability_pts = 16.0 if classification in ("HTTPS Website", "HTTP Only") else 6.0
        security_pts = 0.0
        if ssl_data and ssl_data.get("has_https"):
            security_pts += 10.0
            if ssl_data.get("certificate_valid"):
                security_pts += 6.0
            if ssl_data.get("http_to_https_redirect"):
                security_pts += 3.0
            present_headers = sum(
                1 for ok in (ssl_data.get("security_headers", {}).get("present") or {}).values() if ok
            )
            security_pts += min(4.0, round(present_headers * 0.8, 2))

        seo_pts = 0.0
        if seo_data:
            if seo_data.get("page_title"):
                seo_pts += 5.0
            if seo_data.get("meta_description"):
                seo_pts += 4.5
            if seo_data.get("h1_count", 0) > 0:
                seo_pts += 3.5
            if seo_data.get("has_mobile_viewport"):
                seo_pts += 4.5
            if seo_data.get("has_contact_page"):
                seo_pts += 3.5
            if seo_data.get("has_sitemap_xml"):
                seo_pts += 2.5
            if seo_data.get("broken_links_count", 0) == 0:
                seo_pts += 2.5

        tech_raw_65 = round(max(0.0, min(65.0, availability_pts + security_pts + seo_pts)), 2)
        tech_score = float(min(65, round(tech_raw_65)))
        tech_breakdown = {
            "raw_score": tech_raw_65,
            "maximum_score": 65,
            "display_score": int(tech_score),
            "availability": round(availability_pts, 2),
            "availability_max": 16,
            "security": round(security_pts, 2),
            "security_max": 23,
            "seo": round(seo_pts, 2),
            "seo_max": 26,
            "max_possible": 65,
        }

    # --- 2. Explainable Business Opportunity Score (0..100) ---
    signals: list[dict[str, Any]] = []

    def add_signal(key: str, label: str, evidence: str) -> None:
        w = active_weights.get(key, 0.0)
        if w > 0:
            signals.append(
                {
                    "signal_key": key,
                    "label": label,
                    "weight": w,
                    "evidence": evidence,
                }
            )

    if classification == "No Website":
        add_signal("no_website", "Business has no recorded website", "Website field empty across sources")
    if classification == "HTTP Only" or "NO_HTTPS" in finding_codes:
        add_signal("http_only", "Website uses HTTP instead of HTTPS", "Final response served over http://")
    if "INVALID_TLS_CERT" in finding_codes or "EXPIRED_TLS_CERT" in finding_codes:
        add_signal(
            "invalid_or_expired_ssl",
            "Invalid or expired TLS certificate",
            "TLS handshake or expiry check failed",
        )
    if classification in ("Website Unreachable", "DNS Error", "Server Error"):
        add_signal(
            "unreachable_website",
            f"Website is currently {classification}",
            f"Scanner classification: {classification}",
        )
    if seo_data and not seo_data.get("has_contact_page") and "MISSING_CONTACT_SIGNALS" in finding_codes:
        add_signal(
            "missing_contact_page",
            "Missing dedicated contact page or clear contact channels",
            "No /contact page or visible contact info detected",
        )
    if "MISSING_META_DESCRIPTION" in finding_codes:
        add_signal(
            "missing_meta_description",
            "Missing meta description",
            "Homepage HTML missing <meta name='description'>",
        )
    if "BROKEN_INTERNAL_LINKS" in finding_codes:
        add_signal(
            "broken_internal_links",
            "Broken internal links detected",
            "One or more sampled internal URLs failed",
        )
    if "SLOW_RESPONSE_TIME" in finding_codes or (
        seo_data and seo_data.get("pagespeed_score") is not None and seo_data["pagespeed_score"] < 55
    ):
        add_signal(
            "poor_performance",
            "Slow response or low PageSpeed performance",
            "Measured load latency > 2.5s or PageSpeed < 55",
        )
    if "MISSING_MOBILE_VIEWPORT" in finding_codes:
        add_signal(
            "missing_mobile_viewport",
            "Missing mobile viewport meta tag",
            "No <meta name='viewport'> on homepage",
        )
    if has_identity_conflict or has_missing_contact:
        add_signal(
            "inconsistent_contact_info",
            "Missing or inconsistent public contact details",
            "Cross-source identity check flagged missing/conflicting contact info",
        )
    if "MISSING_SECURITY_HEADERS" in finding_codes:
        add_signal(
            "missing_security_headers",
            "Missing standard HTTP security headers",
            "4+ security headers absent on homepage response",
        )

    raw_opp = sum(s["weight"] for s in signals)
    opp_raw_65 = round(min(65.0, (raw_opp / 100.0) * 65.0), 2)
    opp_score = float(min(65, round(opp_raw_65)))
    tech_breakdown["opportunity_raw"] = opp_raw_65
    tech_breakdown["opportunity_max"] = 65
    tech_breakdown["opportunity_display"] = int(opp_score)

    # Confidence reflects how much direct observation was possible
    confidence = 0.9 if classification in ("HTTPS Website", "HTTP Only") else 0.75
    if classification == "Website Requires Manual Review":
        confidence = 0.55

    return {
        "technical_health_score": tech_score,
        "opportunity_score": opp_score,
        "opportunity_raw": opp_raw_65,
        "confidence_score": confidence,
        "technical_breakdown": tech_breakdown,
        "opportunity_signals": signals,
    }
