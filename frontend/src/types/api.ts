export interface User {
  id: string;
  email: string;
  full_name: string;
  phone?: string;
  job_title?: string;
  department?: string;
  location?: string;
  bio?: string;
  is_profile_encoded_in_db?: boolean;
  profile_image_url?: string | null;
  can_change_profile_image?: boolean;
  role: "super_admin" | "admin" | "manager" | "employee" | "viewer" | "standard_user" | string;
  account_status?: "ACTIVE" | "BLOCKED" | "DEACTIVATED" | string;
  is_active: boolean;
  is_verified: boolean;
  is_root_admin?: boolean;
  admin_level?: "ROOT_ADMIN" | "ADMIN" | null;
  reporting_manager_id?: string | null;
  mfa_enabled?: boolean;
  organization_id: string;
  organization_name: string;
  last_login_at?: string | null;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  user: User;
}

export interface BusinessSummary {
  id: string;
  name: string;
  category: string;
  address?: string | null;
  city?: string | null;
  state?: string | null;
  country?: string | null;
  continent?: string | null;
  primary_phone?: string | null;
  primary_email?: string | null;
  website_url?: string | null;
  google_maps_url?: string | null;
  social_search_links?: Array<{
    platform: string;
    label: string;
    search_query: string;
    app_search_url: string;
    web_search_url: string;
  }>;
  verification_status: string;
  followup_status: string;
  is_monitored?: boolean;
  monitoring_stage?: "working" | "selected_future" | string | null;
  monitored_at?: string | null;
  assigned_to_user_id?: string | null;
  assigned_to_name?: string | null;
  business_status: string;
  established_year?: number | null;
  established_source?: string | null;
  google_rating?: number | null;
  google_review_count?: number | null;
  authenticity_status: string;
  authenticity_signals: string[];
  is_demo_data: boolean;
  website_classification: string;
  has_website: string;
  ssl_certified: string;
  website_accuracy?: number | null;
  changes_needed: string;
  website_activity: string;
  company_bio: string;
  extra_details_tips: string;
  technical_health_score?: number | null;
  technical_health_raw?: number | null;
  technical_maximum_score?: number;
  social_score_raw?: number | null;
  social_score_display?: number | null;
  combined_average_raw?: number | null;
  combined_average_display?: number | null;
  social_averages?: SocialAveragesSummary | null;
  opportunity_score?: number | null;
  opportunity_raw?: number | null;
  opportunity_maximum_score?: number;
  findings_count: number;
  discovered_at: string;
  last_audited_at?: string | null;
}

export interface SocialAveragesSummary {
  profiles_count: number;
  platforms_linked: string[];
  instagram_status: string;
  instagram_url?: string | null;
  instagram_completeness_pct?: number | null;
  instagram_posts_30d?: number | null;
  instagram_posts_90d?: number | null;
  avg_completeness_pct?: number | null;
  avg_posts_30d?: number | null;
  avg_posts_90d?: number | null;
}

export interface CombinedScoreSummary {
  technical_health_raw?: number | null;
  technical_health_display?: number | null;
  technical_maximum_score: number;
  opportunity_raw?: number | null;
  opportunity_display?: number | null;
  opportunity_maximum_score?: number;
  social_score_raw?: number | null;
  social_score_display?: number | null;
  social_maximum_score: number;
  combined_average_raw?: number | null;
  combined_average_display?: number | null;
  combined_maximum_score: number;
  scored_dimensions_count: number;
  social_averages: SocialAveragesSummary;
}

export interface PaginatedBusinesses {
  items: BusinessSummary[];
  total: number;
  page: number;
  page_size: number;
}

export interface DiscoverySearchResult {
  query: Record<string, unknown>;
  source: string;
  attribution: string;
  discovered_count: number;
  created_count: number;
  duplicate_merged_count: number;
  businesses: BusinessSummary[];
  warning?: string | null;
}

export interface PlaceCandidate {
  candidate_id: string;
  already_saved: boolean;
  business_id?: string | null;
  name: string;
  category: string;
  description?: string | null;
  address?: string | null;
  city?: string | null;
  state?: string | null;
  country?: string | null;
  primary_phone?: string | null;
  website_url?: string | null;
  business_status: string;
  google_rating?: number | null;
  google_review_count?: number | null;
  source_name: string;
  source_record_url?: string | null;
  external_id?: string | null;
}

export interface PlaceLookupResult {
  query: string;
  google_places_enabled: boolean;
  items: PlaceCandidate[];
  warning?: string | null;
}

export interface DashboardSummary {
  kpis: {
    total_businesses: number;
    with_website: number;
    without_website: number;
    https_websites: number;
    http_only_websites: number;
    unreachable_websites: number;
    ssl_issues: number;
    seo_issues: number;
    missing_contact_info: number;
    high_opportunity_businesses: number;
  };
  website_classification_chart: { name: string; value: number }[];
  finding_severity_chart: { name: string; value: number }[];
  top_opportunity_leads: {
    business_id: string;
    name: string;
    category: string;
    city?: string | null;
    classification: string;
    technical_health_score: number;
    opportunity_score: number;
  }[];
  recent_audits: {
    audit_id: string;
    business_id: string;
    business_name: string;
    classification: string;
    http_status?: number | null;
    response_time_ms?: number | null;
    audited_at: string;
  }[];
}

export interface WebsiteFinding {
  id: string;
  category: string;
  code: string;
  title: string;
  severity: "Critical" | "High" | "Medium" | "Low" | "Informational" | string;
  description: string;
  evidence: string;
  recommendation: string;
  source_url?: string | null;
  detected_at: string;
}

export interface RecommendationItem {
  id: string;
  code: string;
  title: string;
  problem_description: string;
  why_it_matters: string;
  recommended_fix: string;
  implementation_steps: string[];
  developer_example?: string | null;
  complexity: "Low" | "Medium" | "High" | string;
  status: "New" | "Reviewed" | "In Progress" | "Completed" | "Rejected" | string;
  updated_at: string;
}

export interface AIReport {
  id: string;
  business_id: string;
  provider: string;
  model_name: string;
  business_overview: string;
  verified_company_info: Record<string, unknown>;
  digital_presence_summary: string;
  website_health_summary: string;
  main_problems: string[];
  improvement_opportunities: { verified_observation: string; potential_opportunity: string }[];
  suggested_services: { service: string; reason: string }[];
  next_steps: string[];
  followup_message_draft: string;
  confidence_level: string;
  evidence_references: { source_url?: string; code: string; evidence: string }[];
  generated_at: string;
}

export interface BusinessDetail {
  business: {
    id: string;
    name: string;
    category: string;
    description?: string | null;
    address?: string | null;
    locality?: string | null;
    city?: string | null;
    state?: string | null;
    country?: string | null;
    postal_code?: string | null;
    primary_phone?: string | null;
    primary_email?: string | null;
    website_url?: string | null;
    google_maps_url?: string | null;
    verification_status: string;
    followup_status: string;
    is_monitored?: boolean;
    monitoring_stage?: "working" | "selected_future" | string | null;
    monitored_at?: string | null;
    assigned_to_user_id?: string | null;
    assigned_to_name?: string | null;
    business_status: string;
    established_year?: number | null;
    established_source?: string | null;
    google_rating?: number | null;
    google_review_count?: number | null;
    authenticity_status: string;
    authenticity_signals: string[];
    is_demo_data: boolean;
    discovered_at: string;
    last_verified_at?: string | null;
  };
  website: {
    id: string;
    url?: string | null;
    normalized_domain?: string | null;
    classification: string;
    dns_resolved?: boolean | null;
    is_reachable: boolean;
    consecutive_failures: number;
    last_status_code?: number | null;
    response_time_ms?: number | null;
    redirect_chain?: { from: string; to: string; status: number }[] | null;
    last_checked_at?: string | null;
    last_successful_at?: string | null;
  } | null;
  sources: {
    id: string;
    source_name: string;
    source_record_url?: string | null;
    observed_name?: string | null;
    observed_address?: string | null;
    observed_phone?: string | null;
    observed_email?: string | null;
    observed_website?: string | null;
    is_verified_source: boolean;
    fetched_at: string;
  }[];
  contacts: {
    id: string;
    contact_type: string;
    value: string;
    source_name: string;
    source_url?: string | null;
    is_verified: boolean;
    observed_at: string;
  }[];
  identity_comparison: {
    verification_status: string;
    comparisons: Record<string, { value: string; source: string; timestamp?: string | null; verified: boolean }[]>;
    conflicts: { field: string; issue: string; values: { value: string; source: string; timestamp?: string | null }[] }[];
    missing_fields: string[];
    has_conflicts: boolean;
  };
  latest_audit: {
    id: string;
    status: string;
    classification: string;
    final_url?: string | null;
    http_status?: number | null;
    response_time_ms?: number | null;
    redirect_chain?: { from: string; to: string; status: number }[] | null;
    robots_allowed?: boolean | null;
    error_message?: string | null;
    audited_at: string;
    ssl_audit: {
      has_https: boolean;
      certificate_valid: boolean;
      issuer?: string | null;
      subject?: string | null;
      expires_at?: string | null;
      days_until_expiry?: number | null;
      hostname_match: boolean;
      http_to_https_redirect?: boolean | null;
      tls_version?: string | null;
      security_headers?: { present?: Record<string, boolean>; values?: Record<string, string> } | null;
      verification_error?: string | null;
    } | null;
    seo_audit: {
      page_title?: string | null;
      meta_description?: string | null;
      h1_heading?: string | null;
      h1_count: number;
      h2_headings?: string[] | null;
      canonical_url?: string | null;
      has_robots_txt: boolean;
      has_sitemap_xml: boolean;
      has_mobile_viewport: boolean;
      images_total: number;
      images_missing_alt: number;
      internal_links_count: number;
      broken_links_count: number;
      broken_links_sample?: string[] | null;
      has_contact_page: boolean;
      has_about_page: boolean;
      has_services_page: boolean;
      extracted_emails?: string[] | null;
      extracted_phones?: string[] | null;
      social_links?: string[] | null;
      word_count: number;
      html_size_bytes: number;
      pagespeed_score?: number | null;
    } | null;
    findings: WebsiteFinding[];
  } | null;
  scores: {
    technical_health_score: number;
    technical_health_raw?: number | null;
    technical_maximum_score?: number;
    opportunity_score: number;
    opportunity_raw?: number | null;
    opportunity_maximum_score?: number;
    confidence_score: number;
    technical_breakdown: Record<string, unknown>;
    opportunity_signals: { signal_key: string; label: string; weight: number; evidence: string }[];
    calculated_at: string;
  } | null;
  combined_summary?: CombinedScoreSummary | null;
  ai_report: AIReport | null;
  recommendations: RecommendationItem[];
  audit_history: {
    id: string;
    previous_audit_id?: string | null;
    current_audit_id: string;
    previous_classification?: string | null;
    current_classification: string;
    previous_ssl_valid?: boolean | null;
    current_ssl_valid?: boolean | null;
    resolved_issues_count: number;
    new_issues_count: number;
    diff_summary: { resolved_codes?: string[]; new_codes?: string[] };
    recorded_at: string;
  }[];
  lighthouse_cli_available?: boolean;
  pagespeed_configured?: boolean;
  performance_reports?: {
    id: string;
    target_url: string;
    source: string;
    verification_status: string;
    performance_score?: number | null;
    accessibility_score?: number | null;
    seo_score?: number | null;
    best_practices_score?: number | null;
    first_contentful_paint_ms?: number | null;
    largest_contentful_paint_ms?: number | null;
    cumulative_layout_shift?: number | null;
    total_blocking_time_ms?: number | null;
    error_detail?: string | null;
    collected_at: string;
  }[];
}
