"""
Optional CLI seed script creating a clearly labelled demonstration account
and sample businesses (`is_demo_data=True`) for local exploration.
Run with: python -m app.db.seed
"""

import asyncio
from datetime import datetime, timezone

from sqlalchemy import select

from app.api.auth import DEFAULT_SCORING_WEIGHTS
from app.core.profile_crypto import encode_profile_dict, encode_value
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import AsyncSessionLocal, engine
from app.discovery.deduplicator import upsert_discovered_business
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
)
from app.models.auth import (
    Organization,
    OrganizationMember,
    ScoringConfig,
    Subscription,
    User,
)

SAMPLE_DEMO_BUSINESSES = [
    {
        "name": "[DEMO] Sahyadri Waterproofing Solutions",
        "category": "Waterproofing Services",
        "address": "42 Tilak Road, Sadashiv Peth",
        "locality": "Sadashiv Peth",
        "city": "Pune",
        "state": "Maharashtra",
        "country": "India",
        "postal_code": "411030",
        "primary_phone": "+91-20-24470000",
        "primary_email": None,
        "website_url": None,
        "source_name": "Demo Sample Dataset",
        "_demo_classification": "No Website",
    },
    {
        "name": "[DEMO] Deccan Shield Coatings",
        "category": "Waterproofing Services",
        "address": "18 FC Road, Shivajinagar",
        "locality": "Shivajinagar",
        "city": "Pune",
        "state": "Maharashtra",
        "country": "India",
        "postal_code": "411004",
        "primary_phone": "+91-20-25530000",
        "primary_email": "contact@example-deccanshield.invalid",
        "website_url": "http://example.com",
        "source_name": "Demo Sample Dataset",
        "_demo_classification": "HTTP Only",
    },
    {
        "name": "[DEMO] Western RoofTech Engineers",
        "category": "Waterproofing Services",
        "address": "Plot 9, Baner Road",
        "locality": "Baner",
        "city": "Pune",
        "state": "Maharashtra",
        "country": "India",
        "postal_code": "411045",
        "primary_phone": "+91-20-27290000",
        "primary_email": "hello@example-rooftech.invalid",
        "website_url": "https://example.org",
        "source_name": "Demo Sample Dataset",
        "_demo_classification": "HTTPS Website",
    },
]


async def seed_demo() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as db:
        existing = (
            await db.execute(select(User).where(User.email == "demo@bizscope.example.com"))
        ).scalar_one_or_none()

        if existing is None:
            org = Organization(name="BizScope Demo Agency", slug="bizscope-demo-agency")
            db.add(org)
            await db.flush()

            user = User(
                email="demo@bizscope.example.com",
                full_name=encode_value("Demo Agency Admin"),
                encoded_profile_data=encode_profile_dict(
                    {
                        "full_name": "Demo Agency Admin",
                        "job_title": "Agency Administrator",
                        "department": "Leadership",
                        "location": "Pune, India",
                    }
                ),
                password_hash=hash_password("DemoPass123!"),
                role="admin",
                is_active=True,
                is_verified=True,
            )
            db.add(user)
            await db.flush()

            db.add(OrganizationMember(organization_id=org.id, user_id=user.id, role="admin"))
            db.add(Subscription(organization_id=org.id, plan_name="pro_demo", status="active"))
            db.add(ScoringConfig(organization_id=org.id, weights=dict(DEFAULT_SCORING_WEIGHTS)))
        else:
            mem = (
                await db.execute(
                    select(OrganizationMember).where(OrganizationMember.user_id == existing.id)
                )
            ).scalars().first()
            org = (
                await db.execute(select(Organization).where(Organization.id == mem.organization_id))
            ).scalar_one()

        # Ensure sample Manager, Employee, and Viewer profiles exist in the demo org
        extra_profiles = [
            ("manager@bizscope.example.com", "Demo Sales Manager", "manager", "Sales Manager", "Sales"),
            ("employee@bizscope.example.com", "Demo Audit Employee", "employee", "Digital Audit Executive", "Operations"),
            ("viewer@bizscope.example.com", "Demo Client Viewer", "viewer", "Client Stakeholder", "Client"),
        ]
        for p_email, p_name, p_role, p_title, p_dept in extra_profiles:
            p_user = (
                await db.execute(select(User).where(User.email == p_email))
            ).scalar_one_or_none()
            if p_user is None:
                p_user = User(
                    email=p_email,
                    full_name=encode_value(p_name),
                    encoded_profile_data=encode_profile_dict(
                        {
                            "full_name": p_name,
                            "job_title": p_title,
                            "department": p_dept,
                            "location": "Pune, India",
                        }
                    ),
                    password_hash=hash_password("DemoPass123!"),
                    role=p_role,
                    is_active=True,
                    is_verified=True,
                )
                db.add(p_user)
                await db.flush()
                db.add(
                    OrganizationMember(
                        organization_id=org.id,
                        user_id=p_user.id,
                        role=p_role,
                    )
                )
            elif not str(p_user.full_name or "").startswith("enc:"):
                p_user.full_name = encode_value(p_name)
                p_user.encoded_profile_data = encode_profile_dict(
                    {
                        "full_name": p_name,
                        "job_title": p_title,
                        "department": p_dept,
                        "location": "Pune, India",
                    }
                )

        if existing is not None:
            if not str(existing.full_name or "").startswith("enc:"):
                existing.full_name = encode_value("Demo Agency Admin")
                existing.encoded_profile_data = encode_profile_dict(
                    {
                        "full_name": "Demo Agency Admin",
                        "job_title": "Agency Administrator",
                        "department": "Leadership",
                        "location": "Pune, India",
                    }
                )
            await db.commit()
            print("Demo profiles ensured & encoded for BizScope Demo Agency.")
            return

        now = datetime.now(timezone.utc)
        for sample in SAMPLE_DEMO_BUSINESSES:
            cls = sample["_demo_classification"]
            rec = {k: v for k, v in sample.items() if not k.startswith("_")}
            biz, _ = await upsert_discovered_business(
                db, organization_id=org.id, record=rec, is_demo_data=True
            )

            audit = WebsiteAudit(
                business_id=biz.id,
                organization_id=org.id,
                website_url=biz.website_url,
                final_url=biz.website_url,
                status="no_website" if cls == "No Website" else "completed",
                classification=cls,
                http_status=None if cls == "No Website" else 200,
                response_time_ms=None if cls == "No Website" else 420.0,
                audited_at=now,
            )
            db.add(audit)
            await db.flush()

            findings_dicts = []
            ssl_data = None
            seo_data = None

            if cls == "HTTP Only":
                ssl_data = {"has_https": False, "certificate_valid": False, "http_to_https_redirect": False}
                seo_data = {
                    "page_title": biz.name,
                    "meta_description": None,
                    "h1_count": 1,
                    "has_mobile_viewport": False,
                    "has_contact_page": False,
                    "has_sitemap_xml": False,
                    "broken_links_count": 0,
                }
                db.add(
                    SSLAudit(
                        audit_id=audit.id,
                        has_https=False,
                        certificate_valid=False,
                        hostname_match=False,
                        http_to_https_redirect=False,
                    )
                )
                db.add(
                    SEOAudit(
                        audit_id=audit.id,
                        page_title=biz.name,
                        h1_heading=biz.name,
                        h1_count=1,
                        has_mobile_viewport=False,
                    )
                )
                findings_dicts = [
                    {
                        "category": "security",
                        "code": "NO_HTTPS",
                        "title": "Website operates over unencrypted HTTP",
                        "severity": "High",
                        "description": "Demo sample: website served over HTTP.",
                        "evidence": f"Sample URL {biz.website_url} uses http://",
                        "recommendation": "Install TLS/SSL and enforce HTTPS redirect.",
                        "source_url": biz.website_url,
                    },
                    {
                        "category": "seo",
                        "code": "MISSING_META_DESCRIPTION",
                        "title": "Missing meta description",
                        "severity": "Medium",
                        "description": "Demo sample: homepage lacks meta description.",
                        "evidence": "Sample HTML missing <meta name='description'>",
                        "recommendation": "Add a unique meta description.",
                        "source_url": biz.website_url,
                    },
                ]
            elif cls == "HTTPS Website":
                ssl_data = {
                    "has_https": True,
                    "certificate_valid": True,
                    "http_to_https_redirect": True,
                    "security_headers": {"present": {"strict-transport-security": True}},
                }
                seo_data = {
                    "page_title": biz.name,
                    "meta_description": "Commercial waterproofing specialists",
                    "h1_count": 1,
                    "has_mobile_viewport": True,
                    "has_contact_page": True,
                    "has_sitemap_xml": True,
                    "broken_links_count": 0,
                }
                db.add(
                    SSLAudit(
                        audit_id=audit.id,
                        has_https=True,
                        certificate_valid=True,
                        hostname_match=True,
                        http_to_https_redirect=True,
                        issuer="Demo CA",
                    )
                )
                db.add(
                    SEOAudit(
                        audit_id=audit.id,
                        page_title=biz.name,
                        meta_description="Commercial waterproofing specialists",
                        h1_heading=biz.name,
                        h1_count=1,
                        has_mobile_viewport=True,
                        has_contact_page=True,
                        has_sitemap_xml=True,
                    )
                )
            else:
                findings_dicts = [
                    {
                        "category": "availability",
                        "code": "NO_WEBSITE",
                        "title": "No official website recorded",
                        "severity": "Informational",
                        "description": "Demo sample: business has no website.",
                        "evidence": "Website field empty in sample record.",
                        "recommendation": "Launch a mobile-friendly HTTPS website.",
                        "source_url": None,
                    }
                ]

            for f in findings_dicts:
                db.add(WebsiteFinding(audit_id=audit.id, business_id=biz.id, **f))

            scores = calculate_dual_scores(
                classification=cls,
                ssl_data=ssl_data,
                seo_data=seo_data,
                findings=findings_dicts,
                has_identity_conflict=False,
                has_missing_contact=(not biz.primary_email),
            )
            db.add(
                BusinessScore(
                    business_id=biz.id,
                    audit_id=audit.id,
                    technical_health_score=scores["technical_health_score"],
                    opportunity_score=scores["opportunity_score"],
                    confidence_score=scores["confidence_score"],
                    technical_breakdown=scores["technical_breakdown"],
                    opportunity_signals=scores["opportunity_signals"],
                )
            )

            for r in build_remediation_items(biz.id, cls, findings_dicts):
                db.add(Recommendation(**r))

            db.add(
                AuditHistory(
                    business_id=biz.id,
                    previous_audit_id=None,
                    current_audit_id=audit.id,
                    previous_classification=None,
                    current_classification=cls,
                    resolved_issues_count=0,
                    new_issues_count=len(findings_dicts),
                    diff_summary={"resolved_codes": [], "new_codes": [f["code"] for f in findings_dicts]},
                )
            )

        await db.commit()
        print("Seeded demo account: demo@bizscope.example.com / DemoPass123!")


def _run_coro_without_sockets(coro) -> None:
    """Run an async coroutine that does not perform socket I/O, or fall back to asyncio.run."""
    try:
        asyncio.run(coro)
    except Exception:
        # Step manually when event-loop socketpair is restricted
        while True:
            try:
                coro.send(None)
            except StopIteration:
                break


if __name__ == "__main__":
    from app.core.config import get_settings

    if get_settings().DATABASE_URL.startswith("sqlite"):
        coro = seed_demo()
        try:
            while True:
                coro.send(None)
        except StopIteration:
            pass
    else:
        asyncio.run(seed_demo())
