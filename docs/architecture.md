# BizScope AI — System Architecture

## 1. High-Level Architecture

BizScope AI is a multi-tenant, modular SaaS platform designed around clean separation of concerns between presentation, API orchestration, authorized discovery, SSRF-hardened website auditing, deterministic rule-based scoring, optional hybrid AI synthesis, and client-ready reporting.

```mermaid
flowchart TB
    User["Agency / Consultant / Sales User"] -->|"HTTPS"| FE["Frontend: React + TypeScript + Vite + Tailwind"]
    FE -->|"REST JSON + JWT Bearer"| API["Backend API: FastAPI (Python 3.12+)"]

    subgraph Backend["FastAPI Modular Core"]
        Auth["Auth & Multi-Tenant RBAC"]
        Discovery["Discovery Engine (Overpass / CSV / Excel)"]
        Jobs["Async Job Orchestrator"]
        Scanner["SSRF-Safe Scanner (HTTPX / DNS / SSL / BS4)"]
        SEO["Content, Contact & SEO Analyzer"]
        Identity["Entity Resolution & Cross-Source Comparison"]
        Scoring["Explainable Dual Scoring (Tech Health & Opportunity)"]
        AI["Hybrid AI Engine (Rules / Local llama.cpp / Cloud API)"]
        Reports["Export Engine (OpenPyXL 11-Sheet / ReportLab PDF)"]
    end

    API --> Auth
    API --> Discovery
    API --> Jobs
    Jobs --> Scanner
    Scanner --> SEO
    SEO --> Identity
    Identity --> Scoring
    Scoring --> AI
    API --> Reports

    Auth --> DB[("PostgreSQL / SQLite via SQLAlchemy")]
    Discovery --> DB
    Scanner --> DB
    Scoring --> DB
    AI --> DB
    Reports --> DB
    Reports --> Storage["Local / S3-Compatible R2 Export Storage"]

    Discovery -->|"Permitted Query"| OSM["OpenStreetMap Overpass / Nominatim"]
    Scanner -->|"SSRF-Validated HTTP/HTTPS"| TargetWeb["Public Business Websites"]
    SEO -.->|"Optional Local CLI"| Lighthouse["Google Lighthouse CLI"]
    Backend -.->|"Optional Self-Hosted"| SearXNG["SearXNG Instance"]
    AI -.->|"Optional"| LocalGGUF["Local GGUF (llama.cpp)"]
    AI -.->|"Optional"| CloudLLM["Cloud OpenAI-Compatible API"]
```

## 2. Free & Open-Source Provider Architecture (Zero Mandatory Paid API Keys)

| Capability | Primary Provider Adapter | Module | Notes |
|---|---|---|---|
| **Business Discovery** | `OpenStreetMapProvider` (Overpass API + Nominatim fallback) | `app/discovery/provider.py` | Configurable `OVERPASS_API_URL`, `NOMINATIM_API_URL`, TTL caching (`DISCOVERY_CACHE_TTL_SECONDS`), rate throttling, ODbL attribution. |
| **Web & Social Search** | `SearXNGClient` (self-hosted JSON search) | `app/search/searxng_client.py` | Replaces Google Custom Search & YouTube Search API; falls back cleanly to public handle checks + direct links. |
| **YouTube Activity** | `YouTubeInspector` (Public Atom RSS Feed) | `app/social/platforms/youtube.py` | Reads `youtube.com/feeds/videos.xml?channel_id=...`; collects real upload timestamps without inventing subscribers/views. |
| **Meta Advertising** | `MetaAdLibrary` Public Link + Manual Evidence | `app/social/advertising/meta_ads.py` | Provides direct public Meta Ad Library URL & manual operator verification endpoint (`/advertising/manual-evidence`). |
| **Website Performance** | Local Google Lighthouse CLI | `app/seo/lighthouse_runner.py` | Subprocess CLI runner collecting Performance, Accessibility, SEO & Best Practices scores into `website_performance_reports`. |

## 3. Core Architectural Principles

1. **Zero Fabrication & Evidence Traceability**:
   - Every finding, contact record, and score signal links back to a recorded source (`business_sources`), URL, HTTP status, timestamp, and concrete evidence snippet.
   - AI summaries are strictly grounded on verified audit/database JSON inputs and are clearly separated from verified observations.
2. **Dual Non-Conflated Scoring**:
   - **Technical Website Health Score (0–100)**: Reflects availability, TLS/SSL hygiene, security headers, and on-page SEO fundamentals.
   - **Business Opportunity Score (0–100)**: Weighted, admin-configurable signal index indicating where digital services could help—never presented as a guaranteed purchase probability.
3. **Defense-in-Depth Website Scanner**:
   - All outbound HTTP/HTTPS/DNS/TLS inspections pass through `app/scanner/ssrf_guard.py` before any socket connection and after every HTTP redirect hop.
4. **AI Optionality**:
   - Core discovery, auditing, scoring, identity checks, dashboards, and exports function 100% deterministically with `AI_PROVIDER=disabled`.
5. **Multi-Tenant Organization Isolation**:
   - Every business, audit, score, report, and export is scoped by `organization_id`, enforced in service dependencies and API queries.

## 3. Repository Folder Structure

```text
bizscope-ai/
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── components/       # Reusable UI primitives, charts, badges, modals
│   │   ├── hooks/            # Auth context, toast notifications, query helpers
│   │   ├── layouts/          # AppShell (responsive sidebar + header) & PublicLayout
│   │   ├── pages/            # Landing, Auth, Overview, Discovery, Businesses, Detail, Audits, Security, SEO, AI, Leads, Reports, Monitoring, Settings, Admin
│   │   ├── services/         # Typed Axios API client & domain service functions
│   │   ├── types/            # TypeScript interfaces matching OpenAPI schemas
│   │   └── utils/            # Formatters, score badge helpers, validators
│   ├── index.html
│   ├── package.json
│   ├── tailwind.config.js
│   ├── tsconfig.json
│   └── vite.config.ts
├── backend/
│   ├── app/
│   │   ├── api/              # FastAPI routers (auth, discovery, businesses, audits, ai, reports, dashboard, admin, jobs)
│   │   ├── core/             # Config, security/JWT, RBAC deps, rate limiter, logging
│   │   ├── models/           # SQLAlchemy 2.0 ORM models (20+ normalized tables)
│   │   ├── schemas/          # Pydantic v2 request/response schemas
│   │   ├── services/         # Tenant orchestration, activity logging, scoring weight config
│   │   ├── discovery/        # Swappable provider layer (OSM Overpass/Nominatim), CSV/Excel importer, deduplication
│   │   ├── search/           # Self-hosted SearXNG client with TTL caching, retries & throttling
│   │   ├── scanner/          # SSRF guard, DNS resolver, HTTP/redirect detector, Playwright fallback
│   │   ├── security/         # TLS/SSL certificate inspector & security headers auditor
│   │   ├── seo/              # HTML parser, meta/heading/link/viewport/contact extractor, local Lighthouse CLI runner
│   │   ├── intelligence/     # Identity comparison engine, dual scoring engine, remediation templates
│   │   ├── ai/               # Provider abstraction (disabled/rule-based, llama.cpp, OpenAI-compatible)
│   │   ├── reports/          # 11-sheet OpenPyXL workbook builder & ReportLab PDF generator
│   │   ├── db/               # Async/sync SQLAlchemy session, Base, seed script
│   │   └── main.py           # FastAPI entry point, CORS, health check, lifespan
│   ├── migrations/           # Alembic migrations
│   ├── tests/                # Pytest test suites (SSRF, auth, discovery, scanner, scoring, reports, API)
│   ├── alembic.ini
│   └── requirements.txt
├── docs/
│   ├── architecture.md
│   ├── database.md
│   ├── api.md
│   ├── security.md
│   ├── deployment.md
│   └── development_plan.md
├── .env.example
├── .gitignore
├── LICENSE
└── README.md
```
