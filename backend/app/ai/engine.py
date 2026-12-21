import asyncio
import json
from threading import Lock
from typing import Any, Optional

import httpx

from app.core.config import get_settings

_LLAMA_LOCK = Lock()


def _build_deterministic_report(context: dict[str, Any]) -> dict[str, Any]:
    """
    Strictly grounded deterministic intelligence generator.
    Works with zero AI models/APIs. Never fabricates contacts, facts, or decision-makers.
    Clearly separates verified observations from potential opportunities & suggested services.
    """
    biz = context["business"]
    website = context.get("website") or {}
    ssl_info = context.get("ssl") or {}
    findings = context.get("findings") or []
    scores = context.get("scores") or {}

    name = biz["name"]
    category = biz.get("category") or "Business"
    location_parts = [p for p in [biz.get("locality"), biz.get("city"), biz.get("state"), biz.get("country")] if p]
    location_str = ", ".join(location_parts) if location_parts else "unspecified location"

    verified_company_info = {
        "name": name,
        "category": category,
        "location": location_str,
        "address": biz.get("address"),
        "website_url": biz.get("website_url"),
        "public_phone": biz.get("primary_phone"),
        "public_email": biz.get("primary_email"),
        "verification_status": biz.get("verification_status"),
        "sources": context.get("sources") or [],
    }

    classification = website.get("classification") or ("Pending Audit" if biz.get("website_url") else "No Website")

    overview_parts = [
        f"{name} is a {category} business recorded in {location_str}.",
    ]
    if biz.get("website_url"):
        overview_parts.append(f"Recorded website: {biz['website_url']} (classified as {classification}).")
    else:
        overview_parts.append("No website URL is currently recorded across discovered sources.")

    if biz.get("primary_phone") or biz.get("primary_email"):
        overview_parts.append("Public contact information is partially or fully available in verified/discovered records.")
    else:
        overview_parts.append("Public telephone or email contact details were not found in current records.")

    digital_summary = f"Website classification: {classification}."
    if website.get("http_status"):
        digital_summary += f" Last HTTP status: {website['http_status']}."
    if ssl_info:
        if ssl_info.get("has_https") and ssl_info.get("certificate_valid"):
            digital_summary += " TLS certificate validated at inspection time (note: a valid certificate alone does not guarantee full application security)."
        elif ssl_info.get("has_https"):
            digital_summary += " HTTPS is configured but TLS certificate verification reported an issue."
        else:
            digital_summary += " Website does not serve encrypted HTTPS."

    tech_score = scores.get("technical_health_score")
    opp_score = scores.get("opportunity_score")
    health_summary = (
        f"Technical Website Health Score: {tech_score}/100. "
        f"Business Opportunity Signal Score: {opp_score}/100 (weighted indicator of improvement areas, not a purchase guarantee)."
        if tech_score is not None
        else "Website audit has not been run yet; run an audit to measure technical health and opportunity signals."
    )

    main_problems = [
        f"[{f['severity']}] {f['title']} — Evidence: {f['evidence']}"
        for f in findings[:6]
    ]
    if classification == "No Website" and not main_problems:
        main_problems.append("No website URL found in discovered business records.")

    opportunities: list[dict[str, Any]] = []
    services: list[dict[str, Any]] = []
    finding_codes = {f["code"] for f in findings}

    if classification == "No Website":
        opportunities.append(
            {
                "verified_observation": "No official website URL is associated with this business.",
                "potential_opportunity": "Establishing a verified web presence may help local customers discover services and contact details.",
            }
        )
        services.append(
            {
                "service": "Foundational Responsive Business Website",
                "reason": "No website was found in the business discovery records.",
            }
        )
    if "NO_HTTPS" in finding_codes or "INVALID_TLS_CERT" in finding_codes or "EXPIRED_TLS_CERT" in finding_codes:
        opportunities.append(
            {
                "verified_observation": "Website either uses HTTP or failed TLS certificate validation.",
                "potential_opportunity": "HTTPS and TLS certificate remediation could improve visitor trust and search visibility.",
            }
        )
        services.append(
            {
                "service": "SSL/TLS Installation & HTTPS Redirect Configuration",
                "reason": "Audit detected missing HTTPS or certificate validation issues.",
            }
        )
    if any(c in finding_codes for c in ("MISSING_TITLE", "MISSING_META_DESCRIPTION", "MISSING_H1", "MISSING_SITEMAP")):
        opportunities.append(
            {
                "verified_observation": "On-page SEO tags (title, meta description, H1, or sitemap) are incomplete.",
                "potential_opportunity": "Local search optimization could improve organic visibility for regional queries.",
            }
        )
        services.append(
            {
                "service": "Technical & Local SEO Optimization",
                "reason": "Homepage HTML audit found missing core SEO metadata.",
            }
        )
    if "MISSING_MOBILE_VIEWPORT" in finding_codes:
        opportunities.append(
            {
                "verified_observation": "Homepage HTML lacks a mobile viewport configuration.",
                "potential_opportunity": "Mobile responsiveness upgrades could improve usability on smartphones.",
            }
        )
        services.append(
            {
                "service": "Mobile Responsiveness & UI Modernization",
                "reason": "No <meta name='viewport'> tag detected on homepage.",
            }
        )
    if "MISSING_CONTACT_SIGNALS" in finding_codes or not biz.get("primary_email"):
        opportunities.append(
            {
                "verified_observation": "Public contact channels or dedicated contact page signals are limited.",
                "potential_opportunity": "Adding clear inquiry forms and structured contact details could reduce lead friction.",
            }
        )
        services.append(
            {
                "service": "Conversion & Lead Capture Page Setup",
                "reason": "Audit detected limited visible contact channels or missing /contact page.",
            }
        )

    if not services:
        services.append(
            {
                "service": "Ongoing Technical Monitoring & Performance Review",
                "reason": "Core technical checks passed; periodic monitoring helps detect regressions early.",
            }
        )

    next_steps = [
        "Verify business contact information directly via public directory or official website.",
        "Review evidence-backed technical findings in the Business Detail view.",
        "Prioritize outreach if the suggested digital improvements align with your agency's services.",
    ]

    issue_snippet = (
        findings[0]["title"].lower()
        if findings
        else ("enhancing your online presence" if classification == "No Website" else "periodic technical optimization")
    )
    followup_draft = (
        f"Hello {name} team,\n\n"
        f"We reviewed your public digital presence for {category} in {location_str} and noticed an opportunity around {issue_snippet}. "
        f"If helpful, we can share a short, factual technical summary covering what we observed and practical steps to address it.\n\n"
        f"Best regards,\n[Your Name / Agency]"
    )

    evidence_refs = [
        {
            "source_url": f.get("source_url") or biz.get("website_url"),
            "code": f["code"],
            "evidence": f["evidence"],
        }
        for f in findings[:10]
    ]

    confidence = "High" if classification in ("HTTPS Website", "HTTP Only") else "Medium"

    return {
        "provider": "deterministic_rules",
        "model_name": "bizscope-grounded-rules-v1",
        "business_overview": " ".join(overview_parts),
        "verified_company_info": verified_company_info,
        "digital_presence_summary": digital_summary,
        "website_health_summary": health_summary,
        "main_problems": main_problems,
        "improvement_opportunities": opportunities,
        "suggested_services": services,
        "next_steps": next_steps,
        "followup_message_draft": followup_draft,
        "confidence_level": confidence,
        "evidence_references": evidence_refs,
    }


def _run_local_llamacpp_summary(prompt: str, model_path: str, n_ctx: int, max_tokens: int) -> Optional[str]:
    try:
        from llama_cpp import Llama  # type: ignore
    except ImportError:
        return None

    with _LLAMA_LOCK:
        try:
            llm = Llama(model_path=model_path, n_ctx=n_ctx, verbose=False)
            output = llm(prompt, max_tokens=max_tokens, temperature=0.2, stop=["</s>"])
            return output["choices"][0]["text"].strip()
        except Exception:
            return None


async def _run_cloud_openai_summary(prompt: str, base_url: str, api_key: str, model: str) -> Optional[str]:
    if not api_key:
        return None
    url = f"{base_url.rstrip('/')}/chat/completions"
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                url,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": model,
                    "temperature": 0.2,
                    "max_tokens": 500,
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "You are a factual B2B digital presence analyst. Summarize ONLY the verified JSON facts provided. "
                                "NEVER invent email addresses, phone numbers, company facts, or person names. "
                                "Return JSON with keys: business_overview, digital_presence_summary, followup_message_draft."
                            ),
                        },
                        {"role": "user", "content": prompt},
                    ],
                },
            )
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]
    except Exception:
        return None


async def generate_business_intelligence(context: dict[str, Any]) -> dict[str, Any]:
    """
    Hybrid AI intelligence generator:
    1. Always builds a grounded deterministic report from verified records and audit evidence.
    2. Optionally refines narrative overview & follow-up draft via local GGUF or cloud API if configured.
    """
    settings = get_settings()
    report = _build_deterministic_report(context)

    provider = settings.AI_PROVIDER.lower().strip()
    if provider == "disabled":
        return report

    compact_facts = json.dumps(
        {
            "business": report["verified_company_info"],
            "digital_presence": report["digital_presence_summary"],
            "main_problems": report["main_problems"][:4],
            "suggested_services": report["suggested_services"][:3],
        },
        ensure_ascii=False,
    )
    prompt = (
        "Summarize ONLY these verified business intelligence facts into concise JSON "
        "(keys: business_overview, digital_presence_summary, followup_message_draft) without inventing any facts:\n"
        f"{compact_facts}"
    )

    ai_text: Optional[str] = None
    model_used = report["model_name"]
    provider_used = report["provider"]

    if provider == "local_llamacpp" and settings.AI_LOCAL_MODEL_PATH:
        ai_text = await asyncio.to_thread(
            _run_local_llamacpp_summary,
            prompt,
            settings.AI_LOCAL_MODEL_PATH,
            settings.AI_LOCAL_N_CTX,
            settings.AI_LOCAL_MAX_TOKENS,
        )
        if ai_text:
            provider_used = "local_llamacpp"
            model_used = settings.AI_LOCAL_MODEL_PATH.split("/")[-1].split("\\")[-1]
    elif provider == "cloud_openai_compatible" and settings.AI_CLOUD_API_KEY:
        ai_text = await _run_cloud_openai_summary(
            prompt,
            settings.AI_CLOUD_BASE_URL,
            settings.AI_CLOUD_API_KEY,
            settings.AI_CLOUD_MODEL,
        )
        if ai_text:
            provider_used = "cloud_openai_compatible"
            model_used = settings.AI_CLOUD_MODEL

    if ai_text:
        try:
            # Strip markdown code fences if present
            cleaned = ai_text.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict):
                if parsed.get("business_overview"):
                    report["business_overview"] = str(parsed["business_overview"])
                if parsed.get("digital_presence_summary"):
                    report["digital_presence_summary"] = str(parsed["digital_presence_summary"])
                if parsed.get("followup_message_draft"):
                    report["followup_message_draft"] = str(parsed["followup_message_draft"])
                report["provider"] = provider_used
                report["model_name"] = model_used
        except Exception:
            # Keep deterministic output cleanly if LLM response wasn't valid JSON
            pass

    return report
