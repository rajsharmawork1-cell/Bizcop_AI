# BizScope AI — 7-Day Commercial Automation Workflow & Pune Market Research

## 1. Why You Didn't See Live Data Earlier (and How It Is Fixed Now)

1. **Demo vs Live Discovery**: On first run, the database only shows records you discover or import (unless seeded with `[DEMO]` records).
2. **OpenStreetMap Coverage Gaps**: Specific niche tags like `"Waterproofing Services"` in Pune are sparsely tagged on OpenStreetMap alone.
3. **What Was Upgraded Now**:
   - **Authorized Google Places API (New) Connector** (`app/discovery/google_places_client.py`): Add `GOOGLE_PLACES_API_KEY` in `backend/.env` to pull live Google Business listings (name, address, phone, website, Google Maps URL, editorial summary) legally via Google's official API.
   - **Improved Overpass Querying** (`app/discovery/overpass_client.py`): Broadened city boundary + keyword matching so Indian cities like Pune return more real listings even without a Google API key.
   - **Auto-Audit on Discovery**: Enabling `Auto-audit websites, SSL, bio & tips` automatically checks reachability, SSL certificates, Website Accuracy, Changes Needed, Email/Phone extraction, Company Bio, and Extra Details (Tips & Whom to Contact).
   - **Master Columns in UI + SQL + Excel**: All requested columns (`Company Name`, `Has Website`, `Website Classification`, `Website`, `Website Accuracy (%)`, `Changes To Be Done`, `SSL Certified`, `Email ID`, `Contact Number`, `Location`, `Website Activity`, `Extra Details (Tips & Whom to Contact)`, `Company Bio Description`) are now stored in SQLite/PostgreSQL, displayed in **All Businesses**, and exported to the first sheet of the Excel workbook.

---

## 2. Market Research — Existing Platforms & Competitors (Pune, India & Global)

### A. Indian Local Discovery Marketplaces
- **Justdial (B2C & Local Services)**: Dominant hyper-local Indian directory for clinics, plumbers, waterproofing contractors, salons, and restaurants. *Weakness for agencies*: leads are shared across multiple competing vendors, creating price wars and spam.
- **IndiaMART (B2B & Industrial)**: Dominant in Pimpri-Chinchwad / Bhosari / Chakan industrial belts around Pune for manufacturers and wholesalers via RFQ flows. *Weakness*: does not audit a business's website, SSL, mobile UX, or technical health.

### B. Global Website Audit & Agency Lead-Gen Platforms
- **BrightLocal**: Strong in Local SEO & Google Business Profile (GBP) audits; widely used by agencies as a sales hook. *Gap in India*: priced in USD and lacks India-specific WhatsApp/directory workflows.
- **Insites / WooRank / SE Ranking / Semrush**: Comprehensive technical SEO & SSL site crawlers and white-label PDF widgets. *Gap*: built primarily for Western agencies and require paid subscriptions; they do not combine multi-source Indian local discovery + automated Excel lead sheets with outreach tips.
- **New-Wave AI Visibility Tools (Profound, Frase, Surfer, Alli AI)**: Focus on AI search visibility (GEO/AEO) and enterprise content workflows rather than local SMB prospecting.

### C. Pune, India Agency & Automation Landscape
- **Local Pune B2B / Automation Agencies**: Firms such as **Amura Marketing Technologies** (Pune HQ — ABM & sales enablement), **upGrowth** (NIBM Road, Pune — AI growth & GEO), **Koda** (B2B SaaS demand gen), **IdeoGraphix** (Hinjawadi/Kharadi corridor), and outbound AI platforms (**EchoLeads**, **Modern Inbound**) serve tech and SMB clients.
- **Your Commercial Wedge in Pune**:
  1. Combine **BrightLocal-style instant website + SSL + mobile audits** with **India-specific SMB conversion signals** (WhatsApp click-to-chat presence, mobile 4G/5G speed, GBP completeness).
  2. Sell **white-label audit + lead intelligence** to Pune's digital marketing & web agencies in Baner, Kothrud, Viman Nagar, Wakad, and Pimpri-Chinchwad—or use it directly to close website redesign, SSL, and local SEO retainers.

---

## 3. 7-Day Commercial Automation Execution Workflow

| Day | Focus | Concrete Deliverables & Actions |
|---|---|---|
| **Day 1** | **Data Sources & API Setup** | Configure `GOOGLE_PLACES_API_KEY` (Google Cloud Console) and `PAGESPEED_API_KEY` in `backend/.env`. Prepare sample CSV imports for Pune micro-markets (Baner, Kothrud, Wakad, Viman Nagar, Pimpri-Chinchwad). |
| **Day 2** | **Automated Discovery & Dedup** | Run discovery batches by Pune locality + high-value categories (Clinics, Dentists, Real Estate, Waterproofing, Salons, Coaching/Schools, Industrial Suppliers). Verify zero duplicate records across Google Places + OSM + CSV. |
| **Day 3** | **Website, SSL & Accuracy Engine** | Execute batch website audits across discovered records. Verify `Has Website`, `SSL Certified`, `Website Activity`, `Website Accuracy (%)`, and `Changes To Be Done` are populated in SQL and UI. |
| **Day 4** | **Bio, Contact & Outreach Tips** | Enable optional Cloud AI (`AI_PROVIDER=cloud_openai_compatible`) or local GGUF for polished Company Bios & WhatsApp/Email outreach drafts while preserving strict zero-fabrication rules. |
| **Day 5** | **Excel & PDF Client Packaging** | Export filtered **High-Opportunity Leads** to the 11-sheet Excel workbook and generate 5 sample client-ready PDF audit dossiers for Pune businesses with HTTP-only or missing websites. |
| **Day 6** | **Production Hosting & Security** | Switch `DATABASE_URL` to managed PostgreSQL (Supabase/Neon), deploy backend to Render (`render.yaml`), deploy frontend to Cloudflare Pages, set HTTPS CORS, and run SSRF + auth tests. |
| **Day 7** | **Commercial Pilot & Outreach** | Launch pilot outreach to 20 Pune businesses or 5 Pune digital agencies using the generated PDF audit report as a free value-first hook; collect feedback and configure scheduled weekly re-audits. |

---

## 4. Practical Commercial Tips (High-ROI Strategy)

1. **Never Scrape Google Maps HTML Directly**: Scraping violates Google Terms of Service and breaks frequently with CAPTCHAs. Always use the official **Google Places API** (free monthly credit tier available) + **OpenStreetMap Overpass** + **authorized CSV imports**.
2. **Never Invent Person Names or Emails**: Only record emails/phones observed on official websites or authorized directories; label public contact pages (`Contact via Official Website Contact Page`) when no named contact is public.
3. **Prioritize the Easiest Wins First**:
   - **HTTP-Only or Expired SSL Sites**: Browser "Not Secure" warnings convert well for quick-fix trust retainers.
   - **No Website + Active Phone/Location**: High demand for starter mobile-first websites + Google Business Profile setup + WhatsApp button.
4. **India-Specific Audit Signal to Highlight**: Over 80% of local Pune searches happen on mobile; flagging missing mobile viewport, slow load times, and missing WhatsApp/clickable phone links resonates immediately with business owners.
