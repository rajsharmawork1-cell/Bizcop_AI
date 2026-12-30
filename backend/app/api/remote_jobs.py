import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import CurrentContext, get_current_context
from app.db.session import get_db
from app.models.remote_job import RemoteJob

router = APIRouter(prefix="/remote-jobs", tags=["Remote Client"])

TARGET_TERMS = (
    "developer", "software", "engineer", "ai", "data", "cloud",
    "digital marketing", "seo", "social media", "website", "voice agent",
    "automation", "technical", "web", "content", "customer support",
)


class RemoteJobOut(BaseModel):
    id: str
    title: str
    company: str
    location: Optional[str]
    country: Optional[str]
    employment_type: str
    work_mode: str
    category: Optional[str]
    description: Optional[str]
    source: str
    source_url: str
    salary_text: Optional[str]
    tags: list[str]
    posted_at: datetime


def _clean_text(value: Any, limit: int = 4000) -> Optional[str]:
    if value is None:
        return None
    text = re.sub(r"<[^>]+>", " ", str(value))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit] or None


def _country(location: Optional[str]) -> Optional[str]:
    text = (location or "").lower()
    if any(k in text for k in ("india", "mumbai", "bengaluru", "bangalore", "pune", "delhi")):
        return "India"
    if any(k in text for k in ("canada", "toronto", "vancouver", "montreal")):
        return "Canada"
    if any(k in text for k in ("united kingdom", "uk", "london")):
        return "United Kingdom"
    if any(k in text for k in ("united states", "usa", "us", "new york", "california")):
        return "United States"
    if any(k in text for k in ("europe", "germany", "france", "spain", "italy", "netherlands", "poland", "portugal")):
        return "Europe"
    if "remote" in text:
        return "Worldwide"
    return None


def _employment(text: str) -> str:
    lower = text.lower()
    if "part time" in lower or "part-time" in lower:
        return "Part-time"
    if "contract" in lower or "freelance" in lower:
        return "Contract"
    if "intern" in lower:
        return "Internship"
    return "Full-time"


def _category(text: str) -> Optional[str]:
    lower = text.lower()
    for label, markers in (
        ("AI / Data", ("ai ", "machine learning", "data", "voice agent")),
        ("Tech Development", ("developer", "software", "engineer", "coding", "web")),
        ("Digital Marketing", ("digital marketing", "seo", "social media", "marketing")),
        ("Website Handling", ("website", "wordpress", "shopify", "cms")),
        ("Customer Support", ("customer support", "support", "voice")),
    ):
        if any(marker in lower for marker in markers):
            return label
    return None


def _dedupe_key(title: str, company: str, location: Optional[str]) -> str:
    def norm(value: Optional[str]) -> str:
        return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()
    raw = f"{norm(title)}|{norm(company)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def _fetch_remoteok() -> list[dict[str, Any]]:
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.get("https://remoteok.com/api", headers={"User-Agent": "BizScopeAI/1.0"})
        response.raise_for_status()
        return [row for row in response.json() if isinstance(row, dict) and row.get("position")]


async def _fetch_arbeitnow() -> list[dict[str, Any]]:
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.get("https://www.arbeitnow.com/api/job-board-api")
        response.raise_for_status()
        return response.json().get("data", [])


async def _fetch_himalayas() -> list[dict[str, Any]]:
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.get("https://himalayas.app/jobs/api")
        response.raise_for_status()
        return response.json().get("jobs", [])


async def _fetch_jobicy() -> list[dict[str, Any]]:
    settings = get_settings()
    results: list[dict[str, Any]] = []
    headers = {"Accept": "application/json"}
    if getattr(settings, "JOBICY_API_KEY", ""):
        headers["Authorization"] = f"Bearer {settings.JOBICY_API_KEY}"
    async with httpx.AsyncClient(timeout=15) as client:
        for geo in ("apac", "usa", "canada", "europe"):
            response = await client.get("https://jobicy.com/api/jobs", params={"count": 100, "geo": geo}, headers=headers)
            if response.status_code != 200:
                continue
            for item in response.json().get("jobs", []):
                created = item.get("jobPostedDate") or item.get("pubDate")
                try:
                    posted = datetime.fromisoformat(str(created).replace("Z", "+00:00")) if created else datetime.now(timezone.utc)
                except Exception:
                    posted = datetime.now(timezone.utc)
                if posted.tzinfo is None:
                    posted = posted.replace(tzinfo=timezone.utc)
                results.append({
                    "title": item.get("jobTitle") or item.get("title") or "",
                    "company": item.get("companyName") or "Unknown",
                    "location": item.get("jobGeo") or geo,
                    "description": item.get("jobDescription") or item.get("jobExcerpt"),
                    "url": item.get("url") or "",
                    "source": "Jobicy",
                    "external_id": str(item.get("id") or ""),
                    "employment_type": ", ".join(item.get("jobType") or []) or _employment(str(item)),
                    "salary_text": item.get("salary"),
                    "tags": list(item.get("jobIndustry") or [])[:12],
                    "posted_at": posted,
                })
    return results


async def _fetch_remotive() -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.get(
            "https://remotive.com/api/remote-jobs",
            headers={"User-Agent": "BizScopeAI/1.0"},
        )
        if response.status_code != 200:
            return results
        for item in response.json().get("jobs", []):
            try:
                posted = datetime.fromisoformat(str(item.get("publication_date") or "").replace("Z", "+00:00"))
            except Exception:
                posted = datetime.now(timezone.utc)
            if posted.tzinfo is None:
                posted = posted.replace(tzinfo=timezone.utc)
            results.append({
                "title": item.get("title") or "",
                "company": item.get("company_name") or "Unknown",
                "location": item.get("candidate_required_location") or "Remote",
                "description": item.get("description"),
                "url": item.get("url") or "",
                "source": "Remotive",
                "external_id": str(item.get("id") or ""),
                "employment_type": str(item.get("job_type") or "Full-time").replace("_", "-").title(),
                "salary_text": item.get("salary") or None,
                "tags": list(item.get("tags") or [])[:12],
                "posted_at": posted,
            })
    return results


async def _fetch_usajobs() -> list[dict[str, Any]]:
    settings = get_settings()
    api_key = (settings.USAJOBS_API_KEY or "").strip()
    host_header = (settings.USAJOBS_HOST_HEADER or "data.usajobs.gov").strip()
    if not api_key:
        return []

    results: list[dict[str, Any]] = []
    headers = {
        "Authorization-Key": api_key,
        "Host": host_header,
        "User-Agent": settings.SCANNER_USER_AGENT,
    }
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(
            "https://data.usajobs.gov/api/search",
            params={"Keyword": "remote", "ResultsPerPage": 100},
            headers=headers,
        )
        response.raise_for_status()
        for item in (response.json().get("SearchResult") or {}).get("SearchResultItems", []):
            descriptor = item.get("MatchedObjectDescriptor") or {}
            position = descriptor.get("PositionTitle") or ""
            organization = descriptor.get("OrganizationName") or ""
            locations = descriptor.get("PositionLocation") or []
            location = ", ".join(
                str(location.get("LocationName") or "")
                for location in locations
                if location.get("LocationName")
            ) or "United States"
            posted = descriptor.get("PublicationStartDate")
            try:
                posted_at = datetime.fromisoformat(str(posted).replace("Z", "+00:00"))
            except Exception:
                posted_at = datetime.now(timezone.utc)
            if posted_at.tzinfo is None:
                posted_at = posted_at.replace(tzinfo=timezone.utc)
            results.append(
                {
                    "title": position,
                    "company": organization,
                    "location": location,
                    "description": descriptor.get("UserArea", {}).get("Details", {}).get("JobSummary"),
                    "url": descriptor.get("PositionURI") or "",
                    "source": "USAJOBS",
                    "external_id": str(descriptor.get("PositionID") or item.get("MatchedObjectId") or ""),
                    "employment_type": descriptor.get("PositionSchedule", [{}])[0].get("Name", "Full-time"),
                    "salary_text": descriptor.get("PositionRemuneration", [{}])[0].get("Description"),
                    "tags": [str(tag) for tag in descriptor.get("JobCategory", [])][:12],
                    "posted_at": posted_at,
                }
            )
    return results


async def _fetch_reed() -> list[dict[str, Any]]:
    settings = get_settings()
    public_key = (settings.REED_PUBLIC_KEY or "").strip()
    if not public_key:
        return []

    results: list[dict[str, Any]] = []
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(
            "https://www.reed.co.uk/api/1.0/search",
            params={"keywords": "remote", "results_to_take": 100},
            auth=(public_key, ""),
        )
        response.raise_for_status()
        for item in response.json().get("results", []):
            posted = item.get("date")
            try:
                posted_at = datetime.fromisoformat(str(posted).replace("Z", "+00:00"))
            except Exception:
                posted_at = datetime.now(timezone.utc)
            if posted_at.tzinfo is None:
                posted_at = posted_at.replace(tzinfo=timezone.utc)
            results.append(
                {
                    "title": item.get("jobTitle") or "",
                    "company": item.get("employerName") or "",
                    "location": item.get("locationName") or "United Kingdom",
                    "description": item.get("jobDescription"),
                    "url": item.get("jobUrl") or "",
                    "source": "Reed",
                    "external_id": str(item.get("jobId") or ""),
                    "employment_type": item.get("contractType") or "Full-time",
                    "salary_text": item.get("salary"),
                    "tags": [],
                    "posted_at": posted_at,
                }
            )
    return results


async def _fetch_greenhouse() -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    boards = ("stripe", "shopify", "github", "cloudflare", "gitlab", "coinbase", "databricks")
    async with httpx.AsyncClient(timeout=15) as client:
        for board in boards:
            response = await client.get(
                f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs",
                params={"content": "true"},
            )
            if response.status_code != 200:
                continue
            for item in response.json().get("jobs", []):
                try:
                    posted = datetime.fromisoformat(str(item.get("updated_at") or "").replace("Z", "+00:00"))
                except Exception:
                    posted = datetime.now(timezone.utc)
                if posted.tzinfo is None:
                    posted = posted.replace(tzinfo=timezone.utc)
                results.append({
                    "title": item.get("title") or "",
                    "company": item.get("company_name") or board.title(),
                    "location": (item.get("location") or {}).get("name") or "Remote",
                    "description": item.get("content"),
                    "url": item.get("absolute_url") or "",
                    "source": "Greenhouse",
                    "external_id": str(item.get("id") or ""),
                    "employment_type": "Full-time",
                    "salary_text": None,
                    "tags": [],
                    "posted_at": posted,
                })
    return results


async def _fetch_lever() -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    sites = ("netflix", "canva", "shopify", "openai", "reddit", "atlassian")
    async with httpx.AsyncClient(timeout=15) as client:
        for site in sites:
            response = await client.get(f"https://api.lever.co/v0/postings/{site}", params={"mode": "json"})
            if response.status_code != 200:
                continue
            for item in response.json():
                categories = item.get("categories") or {}
                try:
                    posted = datetime.fromisoformat(str(item.get("createdAt") or "").replace("Z", "+00:00"))
                except Exception:
                    posted = datetime.now(timezone.utc)
                if posted.tzinfo is None:
                    posted = posted.replace(tzinfo=timezone.utc)
                location = categories.get("location") or "Remote"
                results.append({
                    "title": item.get("text") or "",
                    "company": site.title(),
                    "location": location,
                    "description": item.get("descriptionPlain") or item.get("description"),
                    "url": item.get("hostedUrl") or item.get("applyUrl") or "",
                    "source": "Lever",
                    "external_id": str(item.get("id") or ""),
                    "employment_type": categories.get("commitment") or "Full-time",
                    "salary_text": None,
                    "tags": list(categories.keys())[:12],
                    "posted_at": posted,
                })
    return results


def _normalize_provider_rows(
    remoteok: list[dict],
    arbeitnow: list[dict],
    himalayas: list[dict],
    jobicy: list[dict],
    remotive: list[dict],
    greenhouse: list[dict],
    lever: list[dict],
    usajobs: list[dict],
    reed: list[dict],
) -> list[dict[str, Any]]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()

    for row in remoteok:
        try:
            posted = datetime.fromtimestamp(int(row["epoch"]), tz=timezone.utc)
        except Exception:
            continue
        if posted < cutoff:
            continue
        title = str(row.get("position") or "")
        company = str(row.get("company") or "")
        location = "Remote / Worldwide"
        combined = f"{title} {row.get('description') or ''}"
        key = _dedupe_key(title, company, location)
        if key in seen:
            continue
        seen.add(key)
        normalized.append({"title": title, "company": company, "location": location,
                           "description": _clean_text(row.get("description")),
                           "source": "Remote OK", "source_url": f"https://remoteok.com/remote-jobs/{row.get('slug')}",
                           "external_id": str(row.get("id") or ""), "salary_text": row.get("salary"),
                           "tags": list(row.get("tags") or [])[:12], "employment_type": _employment(combined),
                           "posted_at": posted})

    for row in arbeitnow:
        try:
            posted = datetime.fromtimestamp(int(row.get("created_at") or 0), tz=timezone.utc)
        except Exception:
            posted = datetime.now(timezone.utc)
        if posted < cutoff:
            continue
        title = str(row.get("title") or "")
        company = str(row.get("company_name") or "")
        location = str(row.get("location") or "Remote")
        combined = f"{title} {row.get('description') or ''}"
        key = _dedupe_key(title, company, location)
        if key in seen:
            continue
        seen.add(key)
        normalized.append({"title": title, "company": company, "location": location,
                           "description": _clean_text(row.get("description")),
                           "source": "Arbeitnow", "source_url": row.get("url") or "",
                           "external_id": str(row.get("slug") or ""), "salary_text": None,
                           "tags": list(row.get("tags") or [])[:12], "employment_type": _employment(combined),
                           "posted_at": posted})

    for row in himalayas:
        try:
            posted = datetime.fromisoformat(str(row.get("pubDate") or "").replace("Z", "+00:00"))
        except Exception:
            posted = datetime.now(timezone.utc)
        if posted.tzinfo is None:
            posted = posted.replace(tzinfo=timezone.utc)
        if posted < cutoff:
            continue
        title = str(row.get("title") or "")
        company = str(row.get("companyName") or "")
        location = ", ".join(row.get("locationRestrictions") or []) or "Remote"
        combined = f"{title} {row.get('description') or ''}"
        key = _dedupe_key(title, company, location)
        if key in seen:
            continue
        seen.add(key)
        normalized.append({"title": title, "company": company, "location": location,
                           "description": _clean_text(row.get("description")),
                           "source": "Himalayas", "source_url": f"https://himalayas.app/jobs/{row.get('slug')}",
                           "external_id": str(row.get("slug") or ""), "salary_text": None,
                           "tags": list(row.get("categories") or [])[:12], "employment_type": row.get("employmentType") or _employment(combined),
                           "posted_at": posted})

    for row in jobicy + remotive + greenhouse + lever + usajobs + reed:
        posted = row["posted_at"]
        if posted < cutoff:
            continue
        title = str(row.get("title") or "")
        company = str(row.get("company") or "")
        location = str(row.get("location") or "Remote")
        combined = f"{title} {row.get('description') or ''}"
        if row["source"] in ("Greenhouse", "Lever"):
            remote_markers = ("remote", "work from home", "distributed", "anywhere")
            if not any(marker in combined.lower() or marker in location.lower() for marker in remote_markers):
                continue
        key = _dedupe_key(title, company, location)
        if key in seen:
            continue
        seen.add(key)
        normalized.append({"title": title, "company": company, "location": location,
                           "description": _clean_text(row.get("description"), 1000),
                           "source": row["source"], "source_url": row["url"],
                           "external_id": row["external_id"], "salary_text": row["salary_text"],
                           "tags": row["tags"], "employment_type": row["employment_type"],
                           "posted_at": posted})

    return normalized


@router.get("", response_model=list[RemoteJobOut])
async def list_remote_jobs(
    country: Optional[str] = Query(default=None),
    work_mode: Optional[str] = Query(default=None),
    employment_type: Optional[str] = Query(default=None),
    keyword: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> list[RemoteJobOut]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    rows = list(
        (
            await db.execute(
                select(RemoteJob)
                .where(RemoteJob.organization_id == ctx.organization.id, RemoteJob.posted_at >= cutoff)
                .order_by(RemoteJob.posted_at.desc())
                .limit(limit)
            )
        ).scalars().all()
    )
    country_norm = (country or "").strip().lower()
    keyword_norm = (keyword or "").strip().lower()
    work_norm = (work_mode or "").strip().lower()
    employment_norm = (employment_type or "").strip().lower()
    filtered: list[RemoteJob] = []
    for row in rows:
        searchable = f"{row.title} {row.company} {row.location or ''} {row.description or ''}".lower()
        if country_norm and country_norm not in (row.country or "").lower() and country_norm not in searchable:
            continue
        if work_norm and work_norm not in row.work_mode.lower():
            continue
        if employment_norm and employment_norm not in row.employment_type.lower():
            continue
        if keyword_norm and keyword_norm not in searchable:
            continue
        filtered.append(row)
    return [RemoteJobOut.model_validate(row, from_attributes=True) for row in filtered[:limit]]


@router.post("/refresh", response_model=dict)
async def refresh_remote_jobs(
    ctx: CurrentContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    import asyncio

    provider_results = await asyncio.gather(
        _fetch_remoteok(),
        _fetch_arbeitnow(),
        _fetch_himalayas(),
        _fetch_jobicy(),
        _fetch_remotive(),
        _fetch_greenhouse(),
        _fetch_lever(),
        _fetch_usajobs(),
        _fetch_reed(),
        return_exceptions=True,
    )
    remoteok = provider_results[0] if not isinstance(provider_results[0], Exception) else []
    arbeitnow = provider_results[1] if not isinstance(provider_results[1], Exception) else []
    himalayas = provider_results[2] if not isinstance(provider_results[2], Exception) else []
    jobicy = provider_results[3] if not isinstance(provider_results[3], Exception) else []
    remotive = provider_results[4] if not isinstance(provider_results[4], Exception) else []
    greenhouse = provider_results[5] if not isinstance(provider_results[5], Exception) else []
    lever = provider_results[6] if not isinstance(provider_results[6], Exception) else []
    usajobs = provider_results[7] if not isinstance(provider_results[7], Exception) else []
    reed = provider_results[8] if not isinstance(provider_results[8], Exception) else []
    normalized = _normalize_provider_rows(
        remoteok,
        arbeitnow,
        himalayas,
        jobicy,
        remotive,
        greenhouse,
        lever,
        usajobs,
        reed,
    )
    added = 0
    for item in normalized:
        key = _dedupe_key(item["title"], item["company"], item["location"])
        existing = (
            await db.execute(
                select(RemoteJob).where(
                    RemoteJob.organization_id == ctx.organization.id,
                    RemoteJob.dedupe_key == key,
                )
            )
        ).scalar_one_or_none()
        if existing:
            continue
        location = item["location"]
        db.add(RemoteJob(
            organization_id=ctx.organization.id,
            dedupe_key=key,
            title=item["title"],
            company=item["company"],
            location=location,
            country=_country(location),
            employment_type=item["employment_type"],
            work_mode="Remote",
            category=_category(f"{item['title']} {item['description'] or ''}"),
            description=item["description"],
            source=item["source"],
            source_url=item["source_url"],
            external_id=item["external_id"],
            salary_text=item["salary_text"],
            tags=item["tags"],
            posted_at=item["posted_at"],
        ))
        added += 1
    await db.commit()
    return {
        "added": added,
        "fetched": len(normalized),
        "sources": [
            "Remote OK", "Arbeitnow", "Himalayas", "Jobicy", "Remotive",
            "Greenhouse company boards", "Lever company boards",
            "USAJOBS", "Reed",
        ],
    }
