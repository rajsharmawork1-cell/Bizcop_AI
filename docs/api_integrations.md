# BizScope AI — Official API Integrations Guide

This guide documents each official API integration restored as a primary provider in BizScope AI, where to obtain credentials, required permissions/quotas, and how BizScope AI handles unavailability without breaking core features.

## 1. Environment Variables (Backend `.env` / Secrets Manager)

Never place API keys in frontend React/Vite code (`VITE_*`), commit `.env` to GitHub, or return credentials in API responses.

```dotenv
GOOGLE_PLACES_API_KEY=""
YOUTUBE_API_KEY=""
GOOGLE_CSE_API_KEY=""
GOOGLE_CSE_CX=""
META_AD_LIBRARY_ACCESS_TOKEN=""
PAGESPEED_API_KEY=""
```

## 2. Where to Obtain Each API Key

| Provider | Env Variable(s) | Where to Obtain & Enable |
|---|---|---|
| **Google Places API (New)** | `GOOGLE_PLACES_API_KEY` | 1. Open [Google Cloud Console](https://console.cloud.google.com/).<br>2. Enable **Places API (New)** (`places-backend.googleapis.com`).<br>3. Create an API key under **APIs & Services → Credentials** and restrict it to server IPs + Places API (New). |
| **YouTube Data API v3** | `YOUTUBE_API_KEY` | 1. In the same or dedicated Google Cloud project, enable **YouTube Data API v3** (`youtube.googleapis.com`).<br>2. Create or reuse a server-restricted API key. |
| **Google Custom Search API** | `GOOGLE_CSE_API_KEY`<br>`GOOGLE_CSE_CX` | 1. Enable **Custom Search API** (`customsearch.googleapis.com`) in Google Cloud Console.<br>2. Create a Search Engine in [Google Programmable Search Engine](https://programmablesearchengine.google.com/), enable **Search the entire web**, and copy the **Search engine ID (`cx`)**. |
| **Meta Ad Library API** | `META_AD_LIBRARY_ACCESS_TOKEN` | 1. Register an app at [Meta for Developers](https://developers.facebook.com/).<br>2. Complete Identity & Ad Library API verification under [Meta Ad Library API Docs](https://www.facebook.com/ads/library/api/).<br>3. Generate an access token with `ads_read` / Ad Library API access. |
| **Google PageSpeed Insights API v5** | `PAGESPEED_API_KEY` | 1. Enable **PageSpeed Insights API** (`pagespeedonline.googleapis.com`) in Google Cloud Console.<br>2. Supply a server API key to run Mobile + Desktop Core Web Vitals & category audits. |

## 3. Standardized API Statuses & Resilience

Every provider enforces:
- **In-memory TTL caching** (`ProviderTTLCache`) and **minimum-interval rate limiting** (`ProviderRateLimiter`).
- **Exponential backoff retries** on transient `5xx` or network timeout errors (`fetch_with_retries`).
- **Distinct status classification** (`app/core/api_status.py`):
  - `OK` — real API data retrieved and stamped with `collected_at`.
  - `API Limit Reached` — HTTP `429` or upstream quota/rate-limit exhaustion (`RESOURCE_EXHAUSTED`, `quotaExceeded`, Meta error codes `4/17/32/613`).
  - `Permission Required` — invalid key, disabled Google API service, or rejected Meta token (`401`/`403`, `PERMISSION_DENIED`, Meta codes `10/190/200/294`).
  - `No Results` — valid query executed cleanly with zero matches.
  - `Unable to Verify` — credential unconfigured or upstream unreachable.

## 4. Live Connection Testing in Admin UI

Navigate to **Admin → Official API Integrations & Live Connection Testing** (or call `GET /api/admin/api-connections` and `POST /api/admin/api-connections/test`) to run live verification checks and view per-provider status, latency, and troubleshooting messages without exposing any keys.
