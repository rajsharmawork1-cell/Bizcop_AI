from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.discovery.normalizer import format_phone_for_country, normalize_url_and_domain
from app.intelligence.authenticity import evaluate_listing_authenticity
from app.intelligence.identity_engine import compare_business_identity
from app.intelligence.remediation_engine import build_remediation_items
from app.intelligence.scoring_engine import calculate_dual_scores
from app.models.audit import (
    AuditHistory,
    BusinessScore,
    Recommendation,
    SEOAudit,
    SSLAudit,
    WebsiteAudit,
    WebsiteFinding,
    WebsitePerformanceReport,
)
from app.models.auth import ScoringConfig
from app.models.business import (
    Business,
    BusinessContact,
    BusinessSource,
    BusinessWebsite,
)
from app.models.social import (
    SocialAuditHistory,
    SocialProfile,
    WebsiteCrawledPage,
    WebsiteCrawlJob,
)
from app.scanner.website_crawler import crawl_website_for_social_profiles
from app.scanner.website_detector import safe_fetch_website
from app.security.ssl_auditor import audit_ssl_and_headers
from app.seo.seo_auditor import audit_seo_and_content
from app.services.activity import record_usage
from app.social.platform_detector import (
    detect_social_platform,
    extract_username_from_url,
    is_valid_social_profile_url,
    normalize_social_url,
)
from app.social.social_runner import run_social_and_ads_audit


async def run_full_business_audit(
    db: AsyncSession,
    *,
    business: Business,
    organization_id: str,
    initiated_by: Optional[str] = None,
    crawl_website: bool = True,
    progress_callback: Optional[Callable[[str, dict[str, Any]], Awaitable[None]]] = None,
) -> WebsiteAudit:
    """
    Execute complete SSRF-safe website detection, SSL/TLS audit, SEO extraction,
    identity comparison, dual scoring, remediation generation, and history diffing.
    """
    # Load previous latest audit for historical comparison
    prev_audit_res = await db.execute(
        select(WebsiteAudit)
        .where(WebsiteAudit.business_id == business.id)
        .order_by(WebsiteAudit.audited_at.desc())
        .limit(1)
    )
    prev_audit = prev_audit_res.scalar_one_or_none()
    prev_finding_codes: set[str] = set()
    prev_ssl_valid: Optional[bool] = None
    if prev_audit is not None:
        pf_res = await db.execute(
            select(WebsiteFinding).where(WebsiteFinding.audit_id == prev_audit.id)
        )
        prev_finding_codes = {f.code for f in pf_res.scalars().all()}
        pssl_res = await db.execute(
            select(SSLAudit).where(SSLAudit.audit_id == prev_audit.id)
        )
        pssl = pssl_res.scalar_one_or_none()
        prev_ssl_valid = pssl.certificate_valid if pssl else None

    clean_url, norm_domain = normalize_url_and_domain(business.website_url)

    # Fetch or create BusinessWebsite record
    bw_res = await db.execute(
        select(BusinessWebsite).where(BusinessWebsite.business_id == business.id)
    )
    bw = bw_res.scalar_one_or_none()
    if bw is None:
        bw = BusinessWebsite(business_id=business.id, url=clean_url, normalized_domain=norm_domain)
        db.add(bw)

    findings_dicts: list[dict[str, Any]] = []
    ssl_data: dict[str, Any] = {}
    seo_data: dict[str, Any] = {}
    current_ssl_valid: Optional[bool] = None
    crawl_summary: dict[str, Any] = {
        "crawl_job_id": None,
        "crawl_status": "Skipped",
        "pages_discovered": 0,
        "pages_processed": 0,
        "failed_pages": 0,
        "social_profiles_detected": 0,
        "social_audit_status": "Pending",
    }

    now = datetime.now(timezone.utc)
    if progress_callback is not None:
        await progress_callback("Website Audit", {"business_id": business.id})

    if not clean_url:
        audit = WebsiteAudit(
            business_id=business.id,
            organization_id=organization_id,
            website_url=None,
            final_url=None,
            status="no_website",
            classification="No Website",
            dns_resolved=None,
            audited_at=now,
        )
        db.add(audit)
        await db.flush()

        bw.url = None
        bw.normalized_domain = None
        bw.classification = "No Website"
        bw.is_reachable = False
        bw.last_checked_at = now

        findings_dicts.append(
            {
                "category": "availability",
                "code": "NO_WEBSITE",
                "title": "No official website recorded",
                "severity": "Informational",
                "description": "No website URL is present across discovered business sources.",
                "evidence": f"Checked business record '{business.name}'; website_url is empty.",
                "recommendation": "Launch a mobile-friendly, HTTPS-secured business website.",
                "source_url": None,
            }
        )
    else:
        fetch = await safe_fetch_website(clean_url)
        audit = WebsiteAudit(
            business_id=business.id,
            organization_id=organization_id,
            website_url=clean_url,
            final_url=fetch.final_url,
            status=fetch.status,
            classification=fetch.classification,
            dns_resolved=fetch.dns_resolved,
            http_status=fetch.http_status,
            response_time_ms=fetch.response_time_ms,
            redirect_chain=fetch.redirect_chain,
            robots_respected=True,
            robots_allowed=fetch.robots_allowed,
            error_message=fetch.error_message,
            audited_at=now,
        )
        db.add(audit)
        await db.flush()

        is_ok = fetch.classification in ("HTTPS Website", "HTTP Only")
        bw.url = clean_url
        bw.normalized_domain = norm_domain
        bw.dns_resolved = fetch.dns_resolved
        bw.resolved_ips = fetch.resolved_ips
        bw.last_status_code = fetch.http_status
        bw.response_time_ms = fetch.response_time_ms
        bw.redirect_chain = fetch.redirect_chain
        bw.last_checked_at = now
        if is_ok:
            bw.is_reachable = True
            bw.consecutive_failures = 0
            bw.last_successful_at = now
            bw.classification = fetch.classification
        else:
            bw.consecutive_failures = (bw.consecutive_failures or 0) + 1
            # Do not permanently label unreachable on a single transient failure
            if bw.consecutive_failures == 1 and fetch.classification == "Website Unreachable":
                bw.classification = "Website Requires Manual Review"
            else:
                bw.classification = fetch.classification
                bw.is_reachable = False

        if fetch.classification in ("Website Unreachable", "DNS Error", "Server Error", "Redirect Error"):
            findings_dicts.append(
                {
                    "category": "availability",
                    "code": f"SITE_{fetch.classification.upper().replace(' ', '_')}",
                    "title": f"Website issue: {fetch.classification}",
                    "severity": "High",
                    "description": f"Audit could not cleanly load the business website ({fetch.classification}).",
                    "evidence": fetch.error_message or f"HTTP status {fetch.http_status} for {clean_url}",
                    "recommendation": "Verify DNS records, hosting uptime, and redirect configuration.",
                    "source_url": clean_url,
                }
            )

        ssl_target_url = fetch.final_url or (
            clean_url if clean_url.lower().startswith("https://") else None
        )
        if ssl_target_url and (
            fetch.classification in ("HTTPS Website", "HTTP Only")
            or ssl_target_url.lower().startswith("https://")
        ):
            ssl_data, ssl_findings = await audit_ssl_and_headers(
                ssl_target_url,
                fetch.response_headers,
                fetch.http_to_https_redirect,
            )
            findings_dicts.extend(ssl_findings)
            current_ssl_valid = ssl_data.get("certificate_valid")
            db.add(
                SSLAudit(
                    audit_id=audit.id,
                    has_https=ssl_data["has_https"],
                    certificate_valid=ssl_data["certificate_valid"],
                    issuer=ssl_data.get("issuer"),
                    subject=ssl_data.get("subject"),
                    expires_at=ssl_data.get("expires_at"),
                    days_until_expiry=ssl_data.get("days_until_expiry"),
                    hostname_match=ssl_data["hostname_match"],
                    http_to_https_redirect=ssl_data.get("http_to_https_redirect"),
                    tls_version=ssl_data.get("tls_version"),
                    security_headers=ssl_data.get("security_headers"),
                    verification_error=ssl_data.get("verification_error"),
                )
            )

        if fetch.final_url and fetch.classification in ("HTTPS Website", "HTTP Only"):

            seo_data, seo_findings = await audit_seo_and_content(
                fetch.final_url,
                fetch.html_content,
                fetch.html_size_bytes,
                fetch.response_time_ms,
            )
            if seo_data:
                observed_est_year = seo_data.pop("observed_established_year", None)
                lighthouse_report = seo_data.pop("lighthouse_report", None)
                findings_dicts.extend(seo_findings)
                db.add(SEOAudit(audit_id=audit.id, **seo_data))
                if lighthouse_report and lighthouse_report.get("verification_status") in ("verified", "failed"):
                    db.add(
                        WebsitePerformanceReport(
                            business_id=business.id,
                            organization_id=organization_id,
                            audit_id=audit.id,
                            target_url=lighthouse_report["target_url"],
                            source=lighthouse_report["source"],
                            verification_status=lighthouse_report["verification_status"],
                            performance_score=lighthouse_report.get("performance_score"),
                            accessibility_score=lighthouse_report.get("accessibility_score"),
                            seo_score=lighthouse_report.get("seo_score"),
                            best_practices_score=lighthouse_report.get("best_practices_score"),
                            first_contentful_paint_ms=lighthouse_report.get("first_contentful_paint_ms"),
                            largest_contentful_paint_ms=lighthouse_report.get("largest_contentful_paint_ms"),
                            cumulative_layout_shift=lighthouse_report.get("cumulative_layout_shift"),
                            total_blocking_time_ms=lighthouse_report.get("total_blocking_time_ms"),
                            raw_metrics=lighthouse_report.get("raw_metrics"),
                            error_detail=lighthouse_report.get("error_detail"),
                            collected_at=lighthouse_report.get("collected_at") or now,
                        )
                    )

                if not business.established_year and observed_est_year:
                    business.established_year = observed_est_year
                    business.established_source = f"Website HTML ({fetch.final_url})"
                if not business.description and seo_data.get("meta_description"):
                    business.description = seo_data["meta_description"]
                if not business.primary_email and seo_data.get("extracted_emails"):
                    business.primary_email = seo_data["extracted_emails"][0]
                if not business.primary_phone and seo_data.get("extracted_phones"):
                    business.primary_phone = format_phone_for_country(
                        seo_data["extracted_phones"][0],
                        business.country,
                    )

                for em in seo_data.get("extracted_emails") or []:
                    db.add(
                        BusinessContact(
                            business_id=business.id,
                            contact_type="email",
                            value=em,
                            source_name="Website HTML Extraction",
                            source_url=fetch.final_url,
                            is_verified=False,
                        )
                    )
                for ph in seo_data.get("extracted_phones") or []:
                    db.add(
                        BusinessContact(
                            business_id=business.id,
                            contact_type="phone",
                            value=format_phone_for_country(ph, business.country),
                            source_name="Website HTML Extraction",
                            source_url=fetch.final_url,
                            is_verified=False,
                        )
                    )
                existing_social_rows = (
                    await db.execute(
                        select(SocialProfile).where(SocialProfile.business_id == business.id)
                    )
                ).scalars().all()
                existing_social: set[str] = set()
                for row in existing_social_rows:
                    existing_social.add(row.profile_url)
                    if row.normalized_url:
                        existing_social.add(row.normalized_url)
                    else:
                        n_ex = normalize_social_url(row.profile_url)
                        if n_ex:
                            existing_social.add(n_ex)

                # Step B & C: Internal Webpage Crawl + Social Profile Discovery
                if crawl_website:
                    crawl_job = WebsiteCrawlJob(
                        business_id=business.id,
                        organization_id=organization_id,
                        audit_id=audit.id,
                        website_url=fetch.final_url,
                        status="Running",
                        started_at=now,
                    )
                    db.add(crawl_job)
                    await db.flush()

                    if progress_callback is not None:
                        await progress_callback(
                            "Website Page Discovery",
                            {"crawl_job_id": crawl_job.id, "pages_discovered": 1},
                        )

                    crawl_out = await crawl_website_for_social_profiles(
                        fetch.final_url,
                        homepage_html=fetch.html_content,
                        homepage_title=seo_data.get("page_title"),
                        homepage_status=fetch.http_status,
                    )

                    for pg in crawl_out.pages:
                        db.add(
                            WebsiteCrawledPage(
                                crawl_job_id=crawl_job.id,
                                business_id=business.id,
                                page_url=pg.page_url,
                                page_title=pg.page_title,
                                http_status=pg.http_status,
                                discovered_from=pg.discovered_from,
                                contains_social_links=pg.contains_social_links,
                                social_links_count=pg.social_links_count,
                                error_message=pg.error_message,
                                crawled_at=pg.crawled_at,
                            )
                        )

                    if progress_callback is not None:
                        await progress_callback(
                            "Social Profile Detection",
                            {
                                "crawl_job_id": crawl_job.id,
                                "pages_discovered": crawl_out.pages_discovered,
                                "pages_processed": crawl_out.pages_processed,
                                "social_profiles_detected": len(crawl_out.detected_socials),
                            },
                        )

                    for cand in crawl_out.detected_socials:
                        if cand.normalized_url in existing_social:
                            continue
                        existing_social.add(cand.normalized_url)
                        db.add(
                            SocialProfile(
                                business_id=business.id,
                                organization_id=organization_id,
                                platform=cand.platform,
                                profile_url=cand.original_url,
                                normalized_url=cand.normalized_url,
                                username=cand.username,
                                source_page_url=cand.source_page_url,
                                verification_status="Pending",
                                identity_match_status="Pending",
                                is_verified_match=False,
                                status="Not Verified",
                                source="Website Crawler",
                            )
                        )
                    await db.flush()

                    # Also include any homepage links already parsed by seo_auditor that weren't in crawler set
                    for slink in seo_data.get("social_links") or []:
                        if not is_valid_social_profile_url(slink):
                            continue
                        norm_s = normalize_social_url(slink)
                        if norm_s and norm_s not in existing_social:
                            existing_social.add(norm_s)
                            plat = detect_social_platform(norm_s)
                            db.add(
                                SocialProfile(
                                    business_id=business.id,
                                    organization_id=organization_id,
                                    platform=plat,
                                    profile_url=norm_s,
                                    normalized_url=norm_s,
                                    username=extract_username_from_url(norm_s, plat),
                                    source_page_url=fetch.final_url,
                                    verification_status="Pending",
                                    identity_match_status="Pending",
                                    is_verified_match=False,
                                    status="Not Verified",
                                    source="Website HTML Extraction",
                                )
                            )
                    await db.flush()

                    crawl_job.status = "Completed" if not crawl_out.robots_disallowed else "Unable to Complete"
                    crawl_job.completed_at = datetime.now(timezone.utc)
                    crawl_job.pages_discovered = crawl_out.pages_discovered
                    crawl_job.pages_processed = crawl_out.pages_processed
                    crawl_job.failed_pages = crawl_out.failed_pages
                    crawl_job.social_profiles_detected = len(crawl_out.detected_socials)
                    crawl_job.error_message = crawl_out.error_message

                    # Step D & E: Social Profile Verification & Activity Analysis
                    if progress_callback is not None:
                        await progress_callback(
                            "Social Profile Verification & Activity Analysis",
                            {
                                "crawl_job_id": crawl_job.id,
                                "pages_discovered": crawl_out.pages_discovered,
                                "pages_processed": crawl_out.pages_processed,
                                "social_profiles_detected": len(crawl_out.detected_socials),
                            },
                        )

                    await run_social_and_ads_audit(
                        db,
                        business=business,
                        organization_id=organization_id,
                        audit_session_id=audit.id,
                        initiated_by=initiated_by,
                        crawl_job_id=crawl_job.id,
                        skip_commit=True,
                    )

                    crawl_summary = {
                        "crawl_job_id": crawl_job.id,
                        "crawl_status": crawl_job.status,
                        "pages_discovered": crawl_job.pages_discovered,
                        "pages_processed": crawl_job.pages_processed,
                        "failed_pages": crawl_job.failed_pages,
                        "social_profiles_detected": crawl_job.social_profiles_detected,
                        "social_audit_status": "Completed",
                    }
                else:
                    for slink in seo_data.get("social_links") or []:
                        norm_s = normalize_social_url(slink)
                        if norm_s and norm_s not in existing_social:
                            existing_social.add(norm_s)
                            plat = detect_social_platform(norm_s)
                            db.add(
                                SocialProfile(
                                    business_id=business.id,
                                    organization_id=organization_id,
                                    platform=plat,
                                    profile_url=norm_s,
                                    normalized_url=norm_s,
                                    username=extract_username_from_url(norm_s, plat),
                                    source_page_url=fetch.final_url,
                                    is_verified_match=False,
                                    status="Not Verified",
                                    source="Website HTML Extraction",
                                )
                            )

    if crawl_website and crawl_summary["crawl_job_id"] is None:
        # Website was missing or unreachable: mark automatic social discovery Unable to Complete
        unavailable_reason = (
            audit.error_message
            or f"Website unavailable ({audit.classification}); automatic social discovery could not run."
        )
        crawl_job = WebsiteCrawlJob(
            business_id=business.id,
            organization_id=organization_id,
            audit_id=audit.id,
            website_url=audit.website_url,
            status="Unable to Complete",
            started_at=now,
            completed_at=datetime.now(timezone.utc),
            pages_discovered=0,
            pages_processed=0,
            failed_pages=0,
            social_profiles_detected=0,
            error_message=unavailable_reason,
        )
        db.add(crawl_job)
        await db.flush()
        db.add(
            SocialAuditHistory(
                business_id=business.id,
                organization_id=organization_id,
                audit_id=audit.id,
                crawl_job_id=crawl_job.id,
                initiated_by=initiated_by,
                status="Unable to Complete",
                started_at=now,
                completed_at=datetime.now(timezone.utc),
                summary={"reason": unavailable_reason},
            )
        )
        crawl_summary = {
            "crawl_job_id": crawl_job.id,
            "crawl_status": "Unable to Complete",
            "pages_discovered": 0,
            "pages_processed": 0,
            "failed_pages": 0,
            "social_profiles_detected": 0,
            "social_audit_status": "Unable to Complete",
        }

    # Persist findings
    persisted_findings: list[dict[str, Any]] = []
    for f in findings_dicts:
        wf = WebsiteFinding(
            audit_id=audit.id,
            business_id=business.id,
            category=f["category"],
            code=f["code"],
            title=f["title"],
            severity=f["severity"],
            description=f["description"],
            evidence=f["evidence"],
            recommendation=f["recommendation"],
            source_url=f.get("source_url"),
        )
        db.add(wf)
        await db.flush()
        persisted_findings.append({**f, "id": wf.id})

    # Identity comparison & scoring
    src_res = await db.execute(
        select(BusinessSource).where(BusinessSource.business_id == business.id)
    )
    sources = list(src_res.scalars().all())
    identity = compare_business_identity(
        business,
        sources,
        website_extracted_emails=seo_data.get("extracted_emails") if seo_data else None,
        website_extracted_phones=seo_data.get("extracted_phones") if seo_data else None,
    )
    if identity["has_conflicts"] and business.verification_status == "unverified":
        business.verification_status = "conflict_detected"

    auth_status, auth_signals = evaluate_listing_authenticity(
        name=business.name,
        address=business.address,
        phone=business.primary_phone,
        website_url=business.website_url,
        google_rating=business.google_rating,
        google_review_count=business.google_review_count,
        business_status=business.business_status,
        website_reachable=bw.is_reachable if business.website_url else None,
        has_identity_conflict=identity["has_conflicts"],
    )
    business.authenticity_status = auth_status
    business.authenticity_signals = auth_signals

    cfg_res = await db.execute(
        select(ScoringConfig).where(ScoringConfig.organization_id == organization_id)
    )
    cfg = cfg_res.scalar_one_or_none()
    scores = calculate_dual_scores(
        classification=audit.classification,
        ssl_data=ssl_data or None,
        seo_data=seo_data or None,
        findings=persisted_findings,
        has_identity_conflict=identity["has_conflicts"],
        has_missing_contact=("phone" in identity["missing_fields"] or "email" in identity["missing_fields"]),
        weights=cfg.weights if cfg else None,
    )
    db.add(
        BusinessScore(
            business_id=business.id,
            audit_id=audit.id,
            technical_health_score=scores["technical_health_score"],
            opportunity_score=scores["opportunity_score"],
            confidence_score=scores["confidence_score"],
            technical_breakdown=scores["technical_breakdown"],
            opportunity_signals=scores["opportunity_signals"],
        )
    )

    # Build remediation items (replace open 'New' items on re-audit while preserving user-triaged ones)
    existing_recs_res = await db.execute(
        select(Recommendation).where(Recommendation.business_id == business.id)
    )
    existing_recs = list(existing_recs_res.scalars().all())
    existing_by_code = {r.code: r for r in existing_recs}

    new_rems = build_remediation_items(business.id, audit.classification, persisted_findings)
    current_codes = {f["code"] for f in persisted_findings}
    for r in existing_recs:
        if r.code not in current_codes and r.status in ("New", "Reviewed", "In Progress"):
            r.status = "Completed"

    for item in new_rems:
        if item["code"] not in existing_by_code:
            db.add(Recommendation(**item))

    # Record historical diff
    resolved_codes = sorted(prev_finding_codes - current_codes) if prev_audit else []
    new_codes = sorted(current_codes - prev_finding_codes) if prev_audit else sorted(current_codes)
    db.add(
        AuditHistory(
            business_id=business.id,
            previous_audit_id=prev_audit.id if prev_audit else None,
            current_audit_id=audit.id,
            previous_classification=prev_audit.classification if prev_audit else None,
            current_classification=audit.classification,
            previous_ssl_valid=prev_ssl_valid,
            current_ssl_valid=current_ssl_valid,
            resolved_issues_count=len(resolved_codes),
            new_issues_count=len(new_codes),
            diff_summary={
                "resolved_codes": resolved_codes,
                "new_codes": new_codes,
            },
        )
    )

    await record_usage(db, organization_id=organization_id, metric_name="website_audit", quantity=1)
    await db.commit()
    await db.refresh(audit)
    setattr(audit, "_crawl_summary", crawl_summary)
    return audit
