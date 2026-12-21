# BizScope AI

**AI-powered Business Discovery, Digital Presence Intelligence & Website Audit Platform**

BizScope AI helps digital marketing agencies, web development studios, consultants, and sales teams discover businesses from permitted data sources, audit their websites for availability, TLS/SSL hygiene, and on-page SEO, compare cross-source business identity consistency, compute explainable Technical Health & Opportunity Scores, generate grounded AI intelligence summaries, and export client-ready Excel (11-sheet) and PDF reports.

## Key Capabilities

- **Multi-Tenant SaaS Architecture**: Organization-isolated data, JWT authentication, RBAC (`super_admin`, `admin`, `standard_user`), activity logging, and subscription/usage tracking.
- **Permitted Business Discovery**: OpenStreetMap Overpass API discovery with attribution + CSV/Excel bulk import with downloadable template and normalized duplicate detection.
- **SSRF-Hardened Website Auditing**: Strict scheme/port allowlists, pre-connect DNS IP validation (blocking private/loopback/link-local/metadata ranges), hop-by-hop redirect revalidation, `robots.txt` compliance, TLS/SSL certificate & security header inspection, and content/SEO checks.
- **Business Identity Intelligence**: Cross-source comparison (name, address, phone, email, website) highlighting conflicts without silently overwriting verified records.
- **Explainable Dual Scoring**: Separate **Technical Website Health Score (0–100)** and **Business Opportunity Score (0–100)** with admin-configurable signal weights.
- **Hybrid AI Engine (Zero Vendor Lock-In)**: Deterministic rule-based baseline works out-of-the-box (`AI_PROVIDER=disabled`), with pluggable adapters for local GGUF via `llama.cpp` or any OpenAI-compatible cloud API. AI never invents company facts or contacts.
- **Client-Ready Exports**: 11-sheet OpenPyXL Excel workbook and ReportLab PDF intelligence reports.

## Documentation

- [System Architecture](docs/architecture.md)
- [Database Schema & ER Diagram](docs/database.md)
- [REST API Contract](docs/api.md)
- [Security & SSRF Controls](docs/security.md)
- [Deployment Guide](docs/deployment.md)
- [Development Plan](docs/development_plan.md)

## Quick Start (Windows 11 / Local Development)

### 1. Backend Setup (Python 3.12+)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item ..\.env.example .env
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Optional: Seed clearly labelled sample demo records & demo account (`demo@bizscope.example.com` / `DemoPass123!`):
```powershell
python -m app.db.seed
```

### 2. Frontend Setup (Node.js LTS)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser. Backend OpenAPI docs are at `http://localhost:8000/docs`.

### 3. Running Tests & Linting

```powershell
cd backend
pytest -v
ruff check app tests
```

```powershell
cd frontend
npm run build
```

### 4. Migration & Free Provider Configuration Guide

No paid Google or Meta API keys are required in `.env`:

- **Business Discovery (OpenStreetMap)**: Enabled out-of-the-box (`DISCOVERY_PROVIDER=osm`). Customize self-hosted endpoints via `OVERPASS_API_URL` and `NOMINATIM_API_URL`.
- **Self-Hosted SearXNG Search** *(optional)*: Run a local SearXNG container with `format=json` enabled and set `SEARXNG_BASE_URL=http://127.0.0.1:8080`. When omitted, BizScope uses public handle probing & direct web search links.
- **YouTube RSS Activity**: Automatic via public YouTube Atom RSS feeds (`feeds/videos.xml?channel_id=...`) — zero `YOUTUBE_API_KEY` required.
- **Meta Ads Verification**: Uses public Meta Ad Library search URLs + `POST /api/social/{business_id}/advertising/manual-evidence` ("Record Meta Ad Library Evidence" in Social & Ads UI) — zero `META_AD_LIBRARY_ACCESS_TOKEN` required.
- **Local Google Lighthouse CLI** *(optional)*: Install `npm install -g lighthouse` (with Chrome/Chromium available), set `LIGHTHOUSE_ENABLED=true`, or click **"Run Local Lighthouse"** on any Business Detail page. Historical runs are persisted in `website_performance_reports`.
- **Database Upgrade**: Apply latest Alembic migration (`b1d9c4e2a701_add_website_performance_reports`):
  ```powershell
  cd backend
  alembic upgrade head
  ```

## License

MIT — see [LICENSE](LICENSE).
