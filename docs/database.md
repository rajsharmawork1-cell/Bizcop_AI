# BizScope AI — Database Design & ER Diagram

## 1. Design Principles

- **Multi-Tenancy**: Customer data is isolated via `organization_id` foreign keys on `businesses`, `exports`, `subscriptions`, `usage_records`, `scoring_configs`, and `background_jobs`.
- **Audit History Separation**: Current business state lives in `businesses`, `business_websites`, and `business_contacts`, while immutable point-in-time audit snapshots live in `website_audits`, `ssl_audits`, `seo_audits`, `website_findings`, and `audit_history`.
- **Source Provenance**: `business_sources` preserves source name, source URL, raw/verified attributes, and verification timestamps so unverified data never silently overwrites verified data.
- **Database Portability**: SQLAlchemy 2.0 ORM supports SQLite (`sqlite+aiosqlite`) for zero-friction local dev and PostgreSQL (`postgresql+asyncpg`) for production.

## 2. Entity Relationship Diagram (Mermaid)

```mermaid
erDiagram
    organizations ||--o{ organization_members : has
    users ||--o{ organization_members : joins
    organizations ||--o{ businesses : owns
    organizations ||--o{ subscriptions : subscribes
    organizations ||--o{ usage_records : tracks
    organizations ||--o{ exports : generates
    organizations ||--o{ scoring_configs : configures
    users ||--o{ user_activity_logs : performs

    businesses ||--o{ business_sources : sourced_from
    businesses ||--o{ business_contacts : has_contacts
    businesses ||--o| business_websites : primary_site
    businesses ||--o{ website_audits : audited_by
    businesses ||--o{ business_scores : scored_by
    businesses ||--o{ ai_reports : analyzed_by
    businesses ||--o{ recommendations : receives
    businesses ||--o{ audit_history : tracks_changes

    website_audits ||--o| ssl_audits : includes_ssl
    website_audits ||--o| seo_audits : includes_seo
    website_audits ||--o{ website_findings : produces
    website_findings ||--o{ recommendations : drives

    organizations {
        string id PK
        string name
        string slug UK
        datetime created_at
        datetime updated_at
    }
    users {
        string id PK
        string email UK
        string full_name
        string password_hash
        string role
        boolean is_active
        boolean is_verified
        datetime created_at
    }
    organization_members {
        string id PK
        string organization_id FK
        string user_id FK
        string role
    }
    businesses {
        string id PK
        string organization_id FK
        string name
        string normalized_name
        string category
        string address
        string city
        string state
        string country
        string postal_code
        string primary_phone
        string primary_email
        string website_url
        string verification_status
        string followup_status
        boolean is_demo_data
        datetime discovered_at
        datetime last_verified_at
    }
    business_sources {
        string id PK
        string business_id FK
        string source_name
        string source_record_url
        string external_id
        json raw_payload
        datetime fetched_at
    }
    business_contacts {
        string id PK
        string business_id FK
        string contact_type
        string value
        string source_name
        boolean is_verified
        datetime observed_at
    }
    business_websites {
        string id PK
        string business_id FK
        string url
        string normalized_domain
        string classification
        boolean dns_resolved
        boolean is_reachable
        integer last_status_code
        float response_time_ms
        datetime last_checked_at
        datetime last_successful_at
    }
    website_audits {
        string id PK
        string business_id FK
        string website_url
        string status
        string classification
        integer http_status
        float response_time_ms
        json redirect_chain
        boolean robots_respected
        datetime audited_at
    }
    ssl_audits {
        string id PK
        string audit_id FK
        boolean has_https
        boolean certificate_valid
        string issuer
        string subject
        datetime expires_at
        boolean hostname_match
        boolean http_to_https_redirect
        json security_headers
        string verification_error
    }
    seo_audits {
        string id PK
        string audit_id FK
        string page_title
        string meta_description
        string h1_heading
        json h2_headings
        string canonical_url
        boolean has_robots_txt
        boolean has_sitemap_xml
        boolean has_mobile_viewport
        integer images_total
        integer images_missing_alt
        integer internal_links_count
        integer broken_links_count
        boolean has_contact_page
        boolean has_about_page
        boolean has_services_page
        json extracted_emails
        json extracted_phones
        json social_links
        float pagespeed_score
    }
    website_findings {
        string id PK
        string audit_id FK
        string business_id FK
        string category
        string code
        string title
        string severity
        text description
        text evidence
        text recommendation
        string source_url
        datetime detected_at
    }
    business_scores {
        string id PK
        string business_id FK
        string audit_id FK
        float technical_health_score
        float opportunity_score
        float confidence_score
        json technical_breakdown
        json opportunity_signals
        datetime calculated_at
    }
    ai_reports {
        string id PK
        string business_id FK
        string provider
        string model_name
        text business_overview
        text digital_presence_summary
        text website_health_summary
        json main_problems
        json improvement_opportunities
        json suggested_services
        json next_steps
        text followup_message_draft
        string confidence_level
        json evidence_references
        datetime generated_at
    }
    recommendations {
        string id PK
        string business_id FK
        string finding_id FK
        string title
        text problem_description
        text why_it_matters
        text recommended_fix
        json implementation_steps
        text developer_example
        string complexity
        string status
        datetime updated_at
    }
    audit_history {
        string id PK
        string business_id FK
        string previous_audit_id
        string current_audit_id
        string previous_classification
        string current_classification
        integer resolved_issues_count
        integer new_issues_count
        json diff_summary
        datetime recorded_at
    }
    exports {
        string id PK
        string organization_id FK
        string user_id FK
        string export_type
        string file_name
        string file_path
        json filters_applied
        integer row_count
        datetime created_at
    }
    user_activity_logs {
        string id PK
        string organization_id FK
        string user_id FK
        string action
        string resource_type
        string resource_id
        string ip_address
        json details
        datetime created_at
    }
    subscriptions {
        string id PK
        string organization_id FK
        string plan_name
        string status
        integer monthly_audit_limit
        integer monthly_discovery_limit
        datetime current_period_end
    }
    usage_records {
        string id PK
        string organization_id FK
        string metric_name
        integer quantity
        string period_month
        datetime recorded_at
    }
```

## 3. Backup & Migration Strategy

- **Migrations**: Managed via Alembic (`backend/migrations/`). Every schema change creates a versioned revision.
- **PostgreSQL Production Backups**:
  - Daily automated logical backups (`pg_dump --format=custom`) retained for 30 days plus point-in-time recovery (PITR) on managed PostgreSQL (Supabase / RDS / Neon).
  - Pre-deployment migration backup check before running `alembic upgrade head`.
