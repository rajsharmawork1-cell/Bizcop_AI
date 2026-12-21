import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Copy,
  ExternalLink,
  Eye,
  Facebook,
  FileDown,
  Globe,
  Instagram,
  Linkedin,
  Mail,
  Megaphone,
  Play,
  Plus,
  Search,
  Share2,
  Sparkles,
  Trash2,
  X,
  Youtube,
} from "lucide-react";
import { EmailClientModal } from "@/components/EmailClientModal";
import { api, getErrorMessage } from "@/services/api";
import { useAuth } from "@/hooks/useAuth";
import { useToast } from "@/hooks/useToast";
import type {
  BusinessSummary,
  CombinedScoreSummary,
  PaginatedBusinesses,
} from "@/types/api";
import { BackButton } from "@/components/BackButton";
import { Badge, Button, Card, PageSpinner } from "@/components/ui";

interface SocialProfileItem {
  profile_id: string;
  platform: string;
  profile_url: string;
  normalized_url?: string;
  username?: string | null;
  display_name?: string | null;
  source_page_url?: string | null;
  is_verified_match: boolean;
  profile_verification_status?: string;
  identity_match_status?: string;
  corrected_by_user_id?: string | null;
  corrected_at?: string | null;
  audit_notes?: string | null;
  status_label: string;
  verification_status: string;
  http_status?: number | null;
  error_detail?: string | null;
  has_profile_picture?: boolean | null;
  bio_description?: string | null;
  website_link?: string | null;
  website_link_works?: boolean | null;
  contact_info?: string | null;
  profile_completeness_pct?: number | null;
  identity_match?: boolean | null;
  source: string;
  evidence_url?: string | null;
  confidence: number;
  coverage: number;
  observed_at: string;
  last_post_date?: string | null;
  posts_30_days?: number | null;
  posts_90_days?: number | null;
  follower_count?: number | null;
  activity: {
    posts_30d?: number | null;
    posts_90d?: number | null;
    latest_post_date?: string | null;
    posting_frequency_per_week?: number | null;
    activity_status: string;
  } | null;
  engagement: {
    followers_count?: number | null;
    recent_likes?: number | null;
    recent_comments?: number | null;
    recent_views?: number | null;
    engagement_rate?: number | null;
  } | null;
}

interface SocialAuditDetail {
  business: {
    id: string;
    name: string;
    category: string;
    website_url?: string | null;
    city?: string | null;
    country?: string | null;
  };
  crawl_summary?: {
    crawl_job_id?: string | null;
    website_crawled?: string | null;
    crawl_status: string;
    started_at?: string | null;
    completed_at?: string | null;
    total_pages_discovered: number;
    pages_analyzed: number;
    failed_pages: number;
    total_social_profiles_detected: number;
    verified_profiles: number;
    profiles_requiring_manual_verification: number;
    error_message?: string | null;
  };
  crawled_pages?: {
    id: string;
    page_url: string;
    page_title?: string | null;
    http_status?: number | null;
    discovered_from: string;
    contains_social_links: boolean;
    social_links_count: number;
    error_message?: string | null;
    crawled_at: string;
  }[];
  audit_history?: {
    id: string;
    audit_id?: string | null;
    crawl_job_id?: string | null;
    initiated_by?: string | null;
    status: string;
    started_at: string;
    completed_at?: string | null;
    summary?: Record<string, unknown>;
  }[];
  score: {
    raw_score: number;
    maximum_score: number;
    display_score: number;
    component_breakdown: Record<string, { score: number; max: number; status: string }>;
    evidence_coverage: number;
    confidence: number;
    audit_period_days: number;
    calculated_at: string;
  } | null;
  score_diagnostics?: {
    reasons_for_lower_score: {
      component: string;
      key: string;
      earned: number;
      max: number;
      points_lost: number;
      status: string;
      reason: string;
    }[];
    last_activity: {
      latest_post_date?: string | null;
      latest_post_platform?: string | null;
      last_checked_at?: string | null;
    };
    unanalyzed_items: {
      type: string;
      platform: string;
      profile_url?: string | null;
      status_label: string;
      http_status?: number | null;
      source?: string | null;
      reason: string;
    }[];
    potential_score_if_verified?: {
      verified_raw_score: number;
      unverified_potential_points: number;
      potential_raw_score: number;
      potential_display_score: number;
    } | null;
    client_pitch_summary?: string[];
  };
  suggested_industry_preset?: string;
  available_presets?: Record<string, string>;
  platform_search_links?: {
    platform: string;
    label: string;
    search_query: string;
    app_search_url: string;
    web_search_url: string;
  }[];
  distributed_platform_scores?: {
    platform: string;
    profile_url?: string | null;
    status_label: string;
    raw_score: number;
    maximum_score: number;
    display_score: number;
    share_of_total_pct: number;
    last_post_date?: string | null;
    posts_30_days?: number | null;
    components: Record<string, { score: number; max: number }>;
    note?: string | null;
  }[];
  platform_status_summary: Record<string, string>;
  combined_summary?: CombinedScoreSummary | null;
  profiles: SocialProfileItem[];
  advertising_audits: {
    id: string;
    platform: string;
    source: string;
    evidence_url?: string | null;
    ad_status: string;
    verification_status: string;
    advertiser_name?: string | null;
    identity_match?: boolean | null;
    ads_count?: number | null;
    regions?: string[] | null;
    latest_ad_date?: string | null;
    confidence: number;
    coverage: number;
    observed_at: string;
    evidence_items: {
      evidence_url?: string | null;
      creative_summary?: string | null;
      ad_start_date?: string | null;
      ad_end_date?: string | null;
      region?: string | null;
    }[];
  }[];
  recommendations: {
    id: string;
    platform: string;
    code: string;
    title: string;
    verified_observation: string;
    recommendation: string;
    ai_explanation?: string | null;
    priority: string;
    status: string;
  }[];
}

function statusBadgeTone(
  status: string
): "success" | "warning" | "danger" | "info" | "neutral" {
  if (status === "Active" || status === "Active ads found" || status === "OK") return "success";
  if (status === "Irregular" || status === "Historical ads found" || status === "API Limit Reached")
    return "warning";
  if (
    status === "Inactive" ||
    status === "Private" ||
    status === "Advertiser identity mismatch" ||
    status === "Permission Required"
  )
    return "danger";
  if (
    status === "Unable to Access" ||
    status === "Unable to verify" ||
    status === "Unable to Verify" ||
    status === "Source unavailable"
  )
    return "info";
  return "neutral";
}

function PlatformBrandBadge({ platform }: { platform: string }) {
  const key = platform.toLowerCase();
  const styles: Record<string, { bg: string; label: string }> = {
    instagram: { bg: "bg-pink-50 text-pink-700 border-pink-200", label: "Instagram" },
    facebook: { bg: "bg-blue-50 text-blue-700 border-blue-200", label: "Facebook" },
    linkedin: { bg: "bg-indigo-50 text-indigo-700 border-indigo-200", label: "LinkedIn" },
    youtube: { bg: "bg-red-50 text-red-700 border-red-200", label: "YouTube" },
    tiktok: { bg: "bg-slate-100 text-slate-800 border-slate-300", label: "TikTok" },
    x: { bg: "bg-zinc-100 text-zinc-800 border-zinc-300", label: "X (Twitter)" },
    pinterest: { bg: "bg-rose-50 text-rose-700 border-rose-200", label: "Pinterest" },
  };
  const cfg = styles[key] || { bg: "bg-emerald-50 text-emerald-700 border-emerald-200", label: platform };
  const Icon =
    key === "instagram"
      ? Instagram
      : key === "facebook"
      ? Facebook
      : key === "linkedin"
      ? Linkedin
      : key === "youtube"
      ? Youtube
      : Globe;

  return (
    <span className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-[11px] font-semibold ${cfg.bg}`}>
      <Icon className="h-3 w-3 shrink-0" />
      <span>{cfg.label}</span>
    </span>
  );
}

function ScoreMiniBar({ score, max }: { score: number; max: number }) {
  const pct = max > 0 ? Math.min(100, Math.round((score / max) * 100)) : 0;
  const barColor =
    pct >= 70 ? "bg-emerald-500" : pct >= 40 ? "bg-blue-500" : pct > 0 ? "bg-amber-500" : "bg-slate-300";
  return (
    <div className="min-w-[68px]">
      <div className="text-[11px] font-medium text-slate-700">
        {score}
        <span className="text-slate-400">/{max}</span>
      </div>
      <div className="mt-1 h-1.5 w-full rounded-full bg-slate-100 overflow-hidden">
        <div className={`h-full rounded-full ${barColor}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

export function SocialAuditPage() {
  const { businessId } = useParams<{ businessId?: string }>();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const { user } = useAuth();
  const { notify } = useToast();
  const isViewer = user?.role === "viewer";

  const [businesses, setBusinesses] = useState<BusinessSummary[]>([]);
  const [selectedId, setSelectedId] = useState(businessId || "");
  const [detail, setDetail] = useState<SocialAuditDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [savingUrls, setSavingUrls] = useState(false);
  const [runningAudit, setRunningAudit] = useState(false);
  const [crawlingWebsite, setCrawlingWebsite] = useState(false);
  const [searchingPlatforms, setSearchingPlatforms] = useState(false);
  const [platformSearchResult, setPlatformSearchResult] = useState<{
    query: string;
    missing_platforms: string[];
    candidates: {
      platform: string;
      profile_url: string;
      display_name?: string | null;
      bio_snippet?: string | null;
      identity_match: boolean;
      source: string;
      status: string;
    }[];
    auto_saved?: { id: string; platform: string; profile_url: string }[];
    api_statuses?: Record<string, { provider: string; status: string; error?: string | null; warning?: string | null }>;
    platform_search_links: {
      platform: string;
      label: string;
      search_query: string;
      app_search_url: string;
      web_search_url: string;
    }[];
  } | null>(null);
  const autoSearchTriggeredRef = useRef<string | null>(null);
  const [exportingPdf, setExportingPdf] = useState(false);
  const [showCrawledPages, setShowCrawledPages] = useState(false);
  const [selectedProfile, setSelectedProfile] = useState<SocialProfileItem | null>(null);
  const [showViewModal, setShowViewModal] = useState(false);
  const [showDistributedModal, setShowDistributedModal] = useState(false);
  const [distTab, setDistTab] = useState<"all" | "linked" | "issues">("all");
  const [showEmailModal, setShowEmailModal] = useState(false);
  const [industryPreset, setIndustryPreset] = useState("general");
  const [editProfileUrl, setEditProfileUrl] = useState("");
  const [editAuditNotes, setEditAuditNotes] = useState("");
  const [savingProfileEdit, setSavingProfileEdit] = useState(false);

  // Separate URL inputs
  const [instagram, setInstagram] = useState("");
  const [facebook, setFacebook] = useState("");
  const [linkedin, setLinkedin] = useState("");
  const [youtube, setYoutube] = useState("");
  const [tiktok, setTiktok] = useState("");
  const [xUrl, setXUrl] = useState("");
  const [pinterest, setPinterest] = useState("");
  const [otherUrl, setOtherUrl] = useState("");
  const [activeDays, setActiveDays] = useState(30);
  const [irregularDays, setIrregularDays] = useState(90);
  const [showManualMetaForm, setShowManualMetaForm] = useState(false);
  const [manualAdStatus, setManualAdStatus] = useState("Active ads found");
  const [manualAdName, setManualAdName] = useState("");
  const [manualAdsCount, setManualAdsCount] = useState("");
  const [manualAdUrl, setManualAdUrl] = useState("");
  const [manualAdNote, setManualAdNote] = useState("");
  const [savingManualAd, setSavingManualAd] = useState(false);

  useEffect(() => {
    api
      .get<PaginatedBusinesses>("/businesses", { params: { page: 1, page_size: 100 } })
      .then((res) => {
        setBusinesses(res.data.items);
        if (!selectedId && res.data.items.length > 0) {
          setSelectedId(res.data.items[0].id);
        } else if (res.data.items.length === 0) {
          setLoading(false);
        }
      })
      .catch((err) => {
        notify(getErrorMessage(err), "error");
        setLoading(false);
      });
  }, []);

  useEffect(() => {
    if (businessId) setSelectedId(businessId);
  }, [businessId]);

  const loadSocialDetail = async (id: string) => {
    if (!id) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const res = await api.get<SocialAuditDetail>(`/social/${id}`);
      setDetail(res.data);
      if (res.data.suggested_industry_preset) {
        setIndustryPreset(res.data.suggested_industry_preset);
      }
      if (selectedProfile) {
        const refreshed = res.data.profiles.find((p) => p.profile_id === selectedProfile.profile_id) || null;
        setSelectedProfile(refreshed);
      }
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (selectedId) {
      setPlatformSearchResult(null);
      void loadSocialDetail(selectedId);
    }
  }, [selectedId]);

  const searchAllPlatforms = async (autoSave = true) => {
    if (!selectedId) return;
    setSearchingPlatforms(true);
    try {
      const res = await api.post(`/social/${selectedId}/search-platforms`, {
        auto_save_matched: autoSave,
        probe_handles: true,
      });
      setPlatformSearchResult(res.data);
      const candCount = res.data.candidates?.length ?? 0;
      const savedCount = res.data.auto_saved?.length ?? 0;
      if (savedCount > 0) {
        notify(`Found & saved ${savedCount} matching social profile(s)!`, "success");
        await loadSocialDetail(selectedId);
      } else if (candCount > 0) {
        notify(`Found ${candCount} candidate social profile(s) across platforms`, "info");
      } else {
        notify("Generated direct search links across all 7 social platforms", "info");
      }
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setSearchingPlatforms(false);
    }
  };

  useEffect(() => {
    if (
      detail &&
      searchParams.get("autoSearch") === "1" &&
      !isViewer &&
      autoSearchTriggeredRef.current !== detail.business.id
    ) {
      autoSearchTriggeredRef.current = detail.business.id;
      const next = new URLSearchParams(searchParams);
      next.delete("autoSearch");
      setSearchParams(next, { replace: true });
      if (detail.profiles.length === 0) {
        void searchAllPlatforms(true);
      }
    }
  }, [detail, searchParams, isViewer]);

  const addCandidateProfile = async (platform: string, url: string) => {
    if (!selectedId) return;
    try {
      await api.post(`/social/${selectedId}/profiles`, {
        [platform]: url,
        is_verified_match: true,
      });
      notify(`Added & verified ${platform} profile`, "success");
      await loadSocialDetail(selectedId);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const handleSaveAndRun = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId) return;
    setSavingUrls(true);
    try {
      const hasAnyUrl = [
        instagram,
        facebook,
        linkedin,
        youtube,
        tiktok,
        xUrl,
        pinterest,
        otherUrl,
      ].some((u) => u.trim().length > 0);

      if (hasAnyUrl) {
        const res = await api.post<{ added: unknown[]; invalid: { url: string; reason: string }[] }>(
          `/social/${selectedId}/profiles`,
          {
            instagram: instagram || undefined,
            facebook: facebook || undefined,
            linkedin: linkedin || undefined,
            youtube: youtube || undefined,
            tiktok: tiktok || undefined,
            x: xUrl || undefined,
            pinterest: pinterest || undefined,
            other: otherUrl || undefined,
          }
        );
        if (res.data.invalid.length > 0) {
          notify(`Skipped ${res.data.invalid.length} invalid/blocked URL(s)`, "info");
        }
        setInstagram("");
        setFacebook("");
        setLinkedin("");
        setYoutube("");
        setTiktok("");
        setXUrl("");
        setPinterest("");
        setOtherUrl("");
      }

      setRunningAudit(true);
      const runRes = await api.post<{ raw_score: number; maximum_score: number; display_score: number }>(
        `/social/${selectedId}/run`,
        {
          audit_period_days: irregularDays,
          active_days_threshold: activeDays,
          irregular_days_threshold: irregularDays,
          industry_preset: industryPreset,
        }
      );
      notify(
        `Social & Ads Audit complete: ${Math.min(65, runRes.data.display_score)}% / 100%`,
        "success"
      );
      await loadSocialDetail(selectedId);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setSavingUrls(false);
      setRunningAudit(false);
    }
  };

  const discoverFromWebsite = async () => {
    if (!selectedId) return;
    setCrawlingWebsite(true);
    try {
      const res = await api.post<{
        status: string;
        pages_discovered: number;
        pages_processed: number;
        social_profiles_detected: number;
        message?: string;
      }>(`/social/${selectedId}/discover-from-website`);
      if (res.data.status === "Unable to Complete") {
        notify(res.data.message || "Website unavailable; add social URLs manually.", "info");
      } else {
        notify(
          `Crawled ${res.data.pages_processed}/${res.data.pages_discovered} webpages; detected ${res.data.social_profiles_detected} social profile(s)`,
          "success"
        );
      }
      await loadSocialDetail(selectedId);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setCrawlingWebsite(false);
    }
  };

  const saveManualMetaEvidence = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId) return;
    setSavingManualAd(true);
    try {
      await api.post(`/social/${selectedId}/advertising/manual-evidence`, {
        platform: "meta_ads",
        ad_status: manualAdStatus,
        advertiser_name: manualAdName.trim() || undefined,
        ads_count: manualAdsCount ? Number(manualAdsCount) : undefined,
        evidence_url: manualAdUrl.trim() || undefined,
        creative_summary: manualAdNote.trim() || undefined,
      });
      notify("Meta Ad Library evidence recorded", "success");
      setShowManualMetaForm(false);
      setManualAdName("");
      setManualAdsCount("");
      setManualAdUrl("");
      setManualAdNote("");
      await loadSocialDetail(selectedId);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setSavingManualAd(false);
    }
  };

  const saveProfileCorrection = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId || !selectedProfile) return;
    setSavingProfileEdit(true);
    try {
      await api.patch(`/social/${selectedId}/profiles/${selectedProfile.profile_id}`, {
        profile_url: editProfileUrl.trim() || undefined,
        audit_notes: editAuditNotes,
      });
      notify("Profile details updated and recorded", "success");
      await loadSocialDetail(selectedId);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setSavingProfileEdit(false);
    }
  };

  const toggleVerifyProfile = async (profileId: string, current: boolean) => {
    if (!selectedId) return;
    try {
      await api.patch(`/social/${selectedId}/profiles/${profileId}`, {
        is_verified_match: !current,
      });
      notify("Profile ownership verification updated", "success");
      await loadSocialDetail(selectedId);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const removeProfile = async (profileId: string) => {
    if (!selectedId) return;
    try {
      await api.delete(`/social/${selectedId}/profiles/${profileId}`);
      notify("Profile removed", "success");
      await loadSocialDetail(selectedId);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const deleteAllSocialData = async () => {
    if (!selectedId) return;
    try {
      await api.delete(`/social/${selectedId}/data`);
      notify("Social & advertising audit data deleted", "success");
      await loadSocialDetail(selectedId);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const exportPdf = async () => {
    if (!selectedId) return;
    setExportingPdf(true);
    try {
      const res = await api.post(`/social/${selectedId}/export/pdf`, {}, { responseType: "blob" });
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const a = document.createElement("a");
      a.href = url;
      a.download = `${detail?.business.name || "business"}_social_ads_audit.pdf`;
      a.click();
      window.URL.revokeObjectURL(url);
      notify("Social & Ads PDF exported", "success");
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setExportingPdf(false);
    }
  };

  const chartData = detail?.score
    ? Object.entries(detail.score.component_breakdown).map(([k, v]) => ({
        name: k.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()).slice(0, 18),
        score: v.score,
        max: v.max,
      }))
    : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-start gap-3">
          <BackButton fallbackPath={businessId ? "/social" : "/dashboard"} className="mt-1" />
          <div>
            <h1 className="text-2xl font-bold text-slate-900">
              Social Media & Advertising Intelligence
            </h1>
            <p className="text-sm text-slate-500">
              Analyze public social profiles, 30d/90d activity, Google & Meta Ads transparency, and Digital Presence scoring.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={selectedId}
            onChange={(e) => {
              setSelectedId(e.target.value);
              navigate(`/social/${e.target.value}`);
            }}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm min-w-[240px]"
          >
            {businesses.length === 0 && <option value="">No businesses found</option>}
            {businesses.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name} {b.city ? `(${b.city})` : ""}
              </option>
            ))}
          </select>
          {selectedId && (
            <>
              <Button size="sm" variant="secondary" onClick={() => setShowDistributedModal(true)}>
                <BarChart3 className="h-3.5 w-3.5" /> Distributed Social Scores
              </Button>
              <Button size="sm" variant="outline" onClick={() => setShowViewModal(true)}>
                <Eye className="h-3.5 w-3.5" /> View Links & Score Report
              </Button>
              {!isViewer && (
                <Button size="sm" loading={crawlingWebsite} onClick={discoverFromWebsite}>
                  <Play className="h-3.5 w-3.5" /> Auto-Discover from Website
                </Button>
              )}
              <Button size="sm" variant="outline" loading={exportingPdf} onClick={exportPdf}>
                <FileDown className="h-3.5 w-3.5" /> Export PDF
              </Button>
              {!isViewer && (
                <Button size="sm" variant="danger" onClick={deleteAllSocialData}>
                  <Trash2 className="h-3.5 w-3.5" /> Delete / Clear Social Data
                </Button>
              )}
            </>
          )}
        </div>
      </div>

      {loading ? (
        <PageSpinner label="Loading social & advertising intelligence..." />
      ) : !selectedId || !detail ? (
        <Card className="p-8 text-center text-sm text-slate-500">
          Discover or add a business first to run a Social Media & Advertising audit.
        </Card>
      ) : (
        <>
          {/* URL Inputs & Audit Runner */}
          {!isViewer && (
            <Card className="p-6">
              <div className="flex items-center gap-2 mb-4">
                <Share2 className="h-5 w-5 text-blue-600" />
                <h2 className="text-base font-semibold text-slate-900">
                  Add Social Media URLs & Run Audit for {detail.business.name}
                </h2>
              </div>
              <form onSubmit={handleSaveAndRun} className="space-y-4">
                <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
                  <input
                    value={instagram}
                    onChange={(e) => setInstagram(e.target.value)}
                    placeholder="Instagram URL (https://instagram.com/...)"
                    className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                  <input
                    value={facebook}
                    onChange={(e) => setFacebook(e.target.value)}
                    placeholder="Facebook URL (https://facebook.com/...)"
                    className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                  <input
                    value={linkedin}
                    onChange={(e) => setLinkedin(e.target.value)}
                    placeholder="LinkedIn URL (https://linkedin.com/company/...)"
                    className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                  <input
                    value={youtube}
                    onChange={(e) => setYoutube(e.target.value)}
                    placeholder="YouTube URL (https://youtube.com/@...)"
                    className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                  <input
                    value={tiktok}
                    onChange={(e) => setTiktok(e.target.value)}
                    placeholder="TikTok URL (https://tiktok.com/@...)"
                    className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                  <input
                    value={xUrl}
                    onChange={(e) => setXUrl(e.target.value)}
                    placeholder="X (Twitter) URL (https://x.com/...)"
                    className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                  <input
                    value={pinterest}
                    onChange={(e) => setPinterest(e.target.value)}
                    placeholder="Pinterest URL (https://pinterest.com/...)"
                    className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                  <input
                    value={otherUrl}
                    onChange={(e) => setOtherUrl(e.target.value)}
                    placeholder="Other Social Media URL"
                    className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                  <div className="flex flex-wrap items-center gap-4 text-xs text-slate-600">
                    <label className="flex items-center gap-1.5">
                      Active Threshold (days):
                      <input
                        type="number"
                        min={1}
                        max={180}
                        value={activeDays}
                        onChange={(e) => setActiveDays(Number(e.target.value))}
                        className="w-16 rounded border border-slate-300 px-2 py-1 text-xs"
                      />
                    </label>
                    <label className="flex items-center gap-1.5">
                      Audit Window (days):
                      <input
                        type="number"
                        min={7}
                        max={365}
                        value={irregularDays}
                        onChange={(e) => setIrregularDays(Number(e.target.value))}
                        className="w-16 rounded border border-slate-300 px-2 py-1 text-xs"
                      />
                    </label>
                    <label className="flex items-center gap-1.5">
                      Weight Model:
                      <select
                        value={industryPreset}
                        onChange={(e) => setIndustryPreset(e.target.value)}
                        className="rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                      >
                        {Object.entries(
                          detail.available_presets || {
                            general: "General Business (Default)",
                            local_consumer: "Local Consumer (Instagram Focus)",
                            b2b_services: "B2B & Services (LinkedIn Focus)",
                            ecommerce: "E-Commerce & Growth Brands",
                          }
                        ).map(([k, lbl]) => (
                          <option key={k} value={k}>
                            {lbl}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      onClick={() => {
                        setInstagram("");
                        setFacebook("");
                        setLinkedin("");
                        setYoutube("");
                        setTiktok("");
                        setXUrl("");
                        setPinterest("");
                        setOtherUrl("");
                      }}
                    >
                      <X className="h-3.5 w-3.5" /> Clear URL Inputs
                    </Button>
                    <Button type="submit" loading={savingUrls || runningAudit}>
                      <Play className="h-3.5 w-3.5" /> Save URLs & Run Social + Ads Audit
                    </Button>
                  </div>
                </div>
              </form>
            </Card>
          )}

          {/* 65-Point Backend Score & /100 Normalized Display Score */}
          <div className="grid lg:grid-cols-3 gap-6">
            <Card className="p-6 flex flex-col justify-between">
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h2 className="text-sm font-semibold text-slate-900">
                      Digital Presence Score
                    </h2>
                    <p className="text-xs text-slate-500 mt-0.5">
                      Overall Digital Presence Audit Score
                    </p>
                  </div>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => setShowDistributedModal(true)}
                  >
                    <BarChart3 className="h-3.5 w-3.5" /> Distributed Scores
                  </Button>
                </div>
                <div className="mt-4 flex items-baseline gap-3">
                  <span className="text-5xl font-bold text-blue-600">
                    {detail.score ? `${Math.min(65, detail.score.display_score)}%` : "—"}
                  </span>
                  <span className="text-lg text-slate-500 font-medium">/ 100%</span>
                </div>
              </div>
              {detail.score && (
                <div className="mt-4 pt-3 border-t border-slate-100 text-xs text-slate-500 space-y-1">
                  <div>
                    Activity Score (Raw):{" "}
                    <strong>
                      {detail.score.raw_score} / {detail.score.maximum_score}
                    </strong>
                  </div>
                  <div>
                    Last Post Activity:{" "}
                    <strong>
                      {detail.score_diagnostics?.last_activity?.latest_post_date
                        ? `${new Date(
                            detail.score_diagnostics.last_activity.latest_post_date
                          ).toLocaleDateString()} (${
                            detail.score_diagnostics.last_activity.latest_post_platform
                          })`
                        : "Not publicly exposed"}
                    </strong>
                  </div>
                  <div>
                    Last Checked:{" "}
                    <strong>
                      {detail.score_diagnostics?.last_activity?.last_checked_at
                        ? new Date(
                            detail.score_diagnostics.last_activity.last_checked_at
                          ).toLocaleString()
                        : new Date(detail.score.calculated_at).toLocaleString()}
                    </strong>
                  </div>
                  <div>
                    Evidence Coverage:{" "}
                    <strong>{Math.round(detail.score.evidence_coverage * 100)}%</strong> · Confidence:{" "}
                    <strong>{Math.round(detail.score.confidence * 100)}%</strong>
                  </div>
                </div>
              )}
              {detail.combined_summary && (
                <div className="mt-3 pt-3 border-t border-slate-100 text-xs space-y-1 text-slate-600">
                  <div>
                    Website Tech:{" "}
                    {detail.combined_summary.technical_health_display !== null &&
                    detail.combined_summary.technical_health_display !== undefined
                      ? `${Math.min(65, detail.combined_summary.technical_health_display)}% / 100%`
                      : "Not audited"}
                  </div>
                  <div>
                    Instagram:{" "}
                    <strong>{detail.combined_summary.social_averages.instagram_status}</strong>
                    {detail.combined_summary.social_averages.avg_completeness_pct !== null &&
                      detail.combined_summary.social_averages.avg_completeness_pct !== undefined && (
                        <span>
                          {" "}
                          · Avg Complete: {detail.combined_summary.social_averages.avg_completeness_pct}%
                        </span>
                      )}
                  </div>
                </div>
              )}
            </Card>

            <Card className="p-6 lg:col-span-2">
              <h2 className="text-sm font-semibold text-slate-900 mb-3">
                Component Breakdown
              </h2>
              {!detail.score ? (
                <p className="text-sm text-slate-500 py-10 text-center">
                  Run the Social & Ads Audit to compute the 8 weighted components.
                </p>
              ) : (
                <div className="h-56">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={chartData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                      <XAxis dataKey="name" tick={{ fontSize: 10 }} />
                      <YAxis tick={{ fontSize: 11 }} />
                      <Tooltip />
                      <Bar dataKey="score" fill="#2563EB" name="Earned" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="max" fill="#CBD5E1" name="Max Points" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>
          </div>

          {/* Why Score Is Less + Unable to Analyze Social Media Section */}
          {detail.score_diagnostics && (
            <div className="grid lg:grid-cols-2 gap-6">
              <Card className="p-6">
                <div className="flex items-center justify-between gap-2 mb-3">
                  <h2 className="text-sm font-semibold text-slate-900">
                    Why Score Is Less (Activity & Presence Breakdown)
                  </h2>
                  {detail.score && (
                    <Badge tone="info">
                      {detail.score.raw_score} / {detail.score.maximum_score} ({Math.min(65, detail.score.display_score)}% / 100%)
                    </Badge>
                  )}
                </div>
                {detail.score_diagnostics.reasons_for_lower_score.length === 0 ? (
                  <p className="text-xs text-slate-500">
                    Run a Social & Ads Audit to evaluate score components and see exact deductions.
                  </p>
                ) : (
                  <div className="space-y-2.5 text-xs">
                    {detail.score_diagnostics.reasons_for_lower_score.map((r) => (
                      <div key={r.key} className="rounded-lg border border-slate-200 p-3">
                        <div className="flex items-center justify-between gap-2 font-semibold text-slate-800">
                          <span>{r.component}</span>
                          <span className="text-rose-600">
                            {r.earned} / {r.max} pts (-{r.points_lost})
                          </span>
                        </div>
                        <p className="mt-1 text-slate-600">{r.reason}</p>
                      </div>
                    ))}
                  </div>
                )}
              </Card>

              <Card className="p-6">
                <div className="flex items-center gap-2 mb-3">
                  <AlertTriangle className="h-4 w-4 text-amber-600" />
                  <h2 className="text-sm font-semibold text-slate-900">
                    Social Media Not Analyzed / Restricted / Missing ({detail.score_diagnostics.unanalyzed_items.length})
                  </h2>
                </div>
                {detail.score_diagnostics.unanalyzed_items.length === 0 ? (
                  <p className="text-xs text-emerald-700">
                    All linked social media platforms and ad sources were successfully analyzed.
                  </p>
                ) : (
                  <div className="space-y-2.5 text-xs max-h-96 overflow-y-auto">
                    {detail.score_diagnostics.unanalyzed_items.map((item, idx) => (
                      <div
                        key={`${item.type}-${item.platform}-${idx}`}
                        className="rounded-lg border border-amber-200 bg-amber-50/40 p-3"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-semibold uppercase text-slate-800">
                            {item.platform.replace("_", " ")}
                          </span>
                          <div className="flex items-center gap-1.5">
                            {item.http_status && (
                              <span className="font-mono text-[11px] text-slate-500">
                                HTTP {item.http_status}
                              </span>
                            )}
                            <Badge tone={statusBadgeTone(item.status_label)}>
                              {item.status_label}
                            </Badge>
                          </div>
                        </div>
                        {item.profile_url && (
                          <div className="mt-1 truncate text-blue-600">
                            <a href={item.profile_url} target="_blank" rel="noreferrer" className="hover:underline">
                              {item.profile_url}
                            </a>
                          </div>
                        )}
                        <p className="mt-1 text-slate-700">
                          <strong>Why not analyzed:</strong> {item.reason}
                        </p>
                      </div>
                    ))}
                  </div>
                )}
              </Card>
            </div>
          )}

          {/* 7-Platform Activity Status Matrix */}
          <Card className="p-6">
            <h2 className="text-sm font-semibold text-slate-900 mb-4">
              Platform Activity Summary
            </h2>
            <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-3">
              {Object.entries(detail.platform_status_summary).map(([plat, st]) => (
                <div key={plat} className="rounded-lg border border-slate-200 p-3 text-center">
                  <div className="text-xs font-semibold uppercase text-slate-700 mb-1.5">
                    {plat === "x" ? "X (Twitter)" : plat}
                  </div>
                  <Badge tone={statusBadgeTone(st)}>{st}</Badge>
                </div>
              ))}
            </div>
          </Card>

          {/* Missing Social Media Lookup Across All 7 Platforms */}
          <Card className="p-6 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  Find Missing Social Media Across All Platforms
                </h2>
                <p className="text-xs text-slate-500">
                  When a Maps listing or website lacks social media links, search Instagram, Facebook, LinkedIn, YouTube, TikTok, X, and Pinterest automatically or open direct app searches.
                </p>
              </div>
              {!isViewer && (
                <Button
                  size="sm"
                  variant="secondary"
                  loading={searchingPlatforms}
                  onClick={() => searchAllPlatforms(true)}
                >
                  <Search className="h-3.5 w-3.5" /> Search All Social Platforms
                </Button>
              )}
            </div>

            {platformSearchResult?.api_statuses && (
              <div className="flex flex-wrap items-center gap-2 text-[11px]">
                {Object.entries(platformSearchResult.api_statuses).map(([k, info]) => (
                  <Badge key={k} tone={statusBadgeTone(info.status)}>
                    {k}: {info.status}
                  </Badge>
                ))}
              </div>
            )}

            {platformSearchResult && platformSearchResult.candidates.length > 0 && (
              <div className="space-y-2">
                <p className="text-xs font-semibold text-emerald-800">
                  Discovered Candidate Profiles ({platformSearchResult.candidates.length})
                </p>
                <div className="divide-y divide-slate-100 rounded-lg border border-emerald-200 bg-emerald-50/30 text-xs">
                  {platformSearchResult.candidates.map((cand) => {
                    const alreadyAdded = detail.profiles.some(
                      (p) => p.profile_url === cand.profile_url
                    );
                    return (
                      <div key={cand.profile_url} className="p-3 flex flex-wrap items-center justify-between gap-2">
                        <div className="min-w-0 space-y-0.5">
                          <div className="flex flex-wrap items-center gap-2">
                            <PlatformBrandBadge platform={cand.platform} />
                            <Badge tone={cand.identity_match ? "success" : "info"}>
                              {cand.status}
                            </Badge>
                            <span className="font-medium text-slate-800">
                              {cand.display_name || cand.profile_url}
                            </span>
                          </div>
                          <a
                            href={cand.profile_url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-blue-600 hover:underline break-all block"
                          >
                            {cand.profile_url}
                          </a>
                          {cand.bio_snippet && (
                            <p className="text-[11px] text-slate-500 line-clamp-1">{cand.bio_snippet}</p>
                          )}
                        </div>
                        {!isViewer && !alreadyAdded && (
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => addCandidateProfile(cand.platform, cand.profile_url)}
                          >
                            <Plus className="h-3.5 w-3.5" /> Add &amp; Verify
                          </Button>
                        )}
                        {alreadyAdded && <Badge tone="success">Added</Badge>}
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
              {(platformSearchResult?.platform_search_links || detail.platform_search_links || []).map((item) => {
                const currentStatus = detail.platform_status_summary[item.platform] || "Not Provided";
                const isMissing = currentStatus === "Not Provided";
                return (
                  <div
                    key={item.platform}
                    className={`rounded-lg border p-3 space-y-2 ${
                      isMissing ? "border-amber-200 bg-amber-50/30" : "border-slate-200 bg-white"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <PlatformBrandBadge platform={item.platform} />
                      <Badge tone={isMissing ? "warning" : statusBadgeTone(currentStatus)}>
                        {currentStatus}
                      </Badge>
                    </div>
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      <a
                        href={item.app_search_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                      >
                        App Search <ExternalLink className="h-3 w-3" />
                      </a>
                      <a
                        href={item.web_search_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 rounded border border-blue-200 bg-blue-50 px-2 py-1 text-[11px] font-medium text-blue-700 hover:bg-blue-100"
                      >
                        Web Search <ExternalLink className="h-3 w-3" />
                      </a>
                    </div>
                  </div>
                );
              })}
            </div>
          </Card>

          {/* Website Discovery Summary */}
          {detail.crawl_summary && (
            <Card className="p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-sm font-semibold text-slate-900">
                    Website Discovery & Crawling Summary
                  </h2>
                  <p className="text-xs text-slate-500">
                    Website crawled:{" "}
                    <span className="font-medium text-slate-800">
                      {detail.crawl_summary.website_crawled || "No Website URL Saved"}
                    </span>
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <Badge
                    tone={
                      detail.crawl_summary.crawl_status === "Completed"
                        ? "success"
                        : detail.crawl_summary.crawl_status === "Unable to Complete"
                        ? "warning"
                        : "neutral"
                    }
                  >
                    {detail.crawl_summary.crawl_status}
                  </Badge>
                  {(detail.crawled_pages?.length ?? 0) > 0 && (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => setShowCrawledPages((prev) => !prev)}
                    >
                      {showCrawledPages
                        ? "Hide Crawled Webpages"
                        : `View Crawled Webpages (${detail.crawled_pages?.length})`}
                    </Button>
                  )}
                </div>
              </div>
              {detail.crawl_summary.error_message && (
                <p className="rounded border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
                  {detail.crawl_summary.error_message}
                </p>
              )}
              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
                <div className="rounded-lg border border-slate-200 p-3">
                  <p className="text-[11px] text-slate-500">Webpages Discovered</p>
                  <p className="text-lg font-bold text-slate-900">
                    {detail.crawl_summary.total_pages_discovered}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-200 p-3">
                  <p className="text-[11px] text-slate-500">Pages Analyzed</p>
                  <p className="text-lg font-bold text-emerald-700">
                    {detail.crawl_summary.pages_analyzed}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-200 p-3">
                  <p className="text-[11px] text-slate-500">Failed Webpages</p>
                  <p className="text-lg font-bold text-rose-600">
                    {detail.crawl_summary.failed_pages}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-200 p-3">
                  <p className="text-[11px] text-slate-500">Social Profiles Detected</p>
                  <p className="text-lg font-bold text-blue-700">
                    {detail.crawl_summary.total_social_profiles_detected}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-200 p-3">
                  <p className="text-[11px] text-slate-500">Verified Profiles</p>
                  <p className="text-lg font-bold text-emerald-700">
                    {detail.crawl_summary.verified_profiles}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-200 p-3">
                  <p className="text-[11px] text-slate-500">Manual Verification</p>
                  <p className="text-lg font-bold text-amber-700">
                    {detail.crawl_summary.profiles_requiring_manual_verification}
                  </p>
                </div>
              </div>

              {showCrawledPages && (detail.crawled_pages?.length ?? 0) > 0 && (
                <div className="overflow-x-auto border-t border-slate-100 pt-3">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-200 text-slate-500">
                      <tr>
                        <th className="py-2 pr-3">Page URL</th>
                        <th className="py-2 pr-3">Title</th>
                        <th className="py-2 pr-3">HTTP</th>
                        <th className="py-2 pr-3">Source</th>
                        <th className="py-2">Social Links</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {detail.crawled_pages?.map((pg) => (
                        <tr key={pg.id}>
                          <td className="py-2 pr-3 max-w-[260px] truncate text-blue-600">
                            <a href={pg.page_url} target="_blank" rel="noreferrer" className="hover:underline">
                              {pg.page_url}
                            </a>
                          </td>
                          <td className="py-2 pr-3 max-w-[220px] truncate text-slate-700">
                            {pg.page_title || pg.error_message || "—"}
                          </td>
                          <td className="py-2 pr-3 font-mono">
                            {pg.http_status ?? "ERR"}
                          </td>
                          <td className="py-2 pr-3 text-slate-500">{pg.discovered_from}</td>
                          <td className="py-2">
                            {pg.contains_social_links ? (
                              <Badge tone="success">{pg.social_links_count} found</Badge>
                            ) : (
                              <span className="text-slate-400">None</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          )}

          {/* Detected Social Profiles Table + Detail Drawer */}
          <Card className="p-6 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-slate-900">
                Detected & Audited Social Profiles ({detail.profiles.length})
              </h2>
              <span className="text-xs text-slate-500">
                Click any profile row to inspect source page, evidence, metrics, and manual correction.
              </span>
            </div>
            {detail.profiles.length === 0 ? (
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs text-slate-600">
                <strong>No social profiles detected on the website.</strong> This does not mean the business lacks social accounts — enter known social URLs above manually or click Auto-Discover after adding a website URL.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 text-slate-500">
                    <tr>
                      <th className="py-2 pr-3">Platform</th>
                      <th className="py-2 pr-3">Profile</th>
                      <th className="py-2 pr-3">Activity</th>
                      <th className="py-2 pr-3">Last Post</th>
                      <th className="py-2 pr-3">30-Day Posts</th>
                      <th className="py-2 pr-3">Status</th>
                      <th className="py-2 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {detail.profiles.map((p) => {
                      const actStatus = p.activity?.activity_status || p.status_label || "Not Verified";
                      const lastPost = p.last_post_date || p.activity?.latest_post_date;
                      const posts30 = p.posts_30_days ?? p.activity?.posts_30d;
                      const verLabel = p.is_verified_match
                        ? "Verified"
                        : p.profile_verification_status || "Pending";
                      return (
                        <tr
                          key={p.profile_id}
                          onClick={() => {
                            setSelectedProfile(p);
                            setEditProfileUrl(p.profile_url);
                            setEditAuditNotes(p.audit_notes || "");
                          }}
                          className={`cursor-pointer hover:bg-slate-50 ${
                            selectedProfile?.profile_id === p.profile_id ? "bg-blue-50/60" : ""
                          }`}
                        >
                          <td className="py-2.5 pr-3 font-semibold uppercase text-slate-800">
                            {p.platform === "x" ? "X (Twitter)" : p.platform}
                          </td>
                          <td className="py-2.5 pr-3 max-w-[260px] truncate">
                            <a
                              href={p.profile_url}
                              target="_blank"
                              rel="noreferrer"
                              onClick={(e) => e.stopPropagation()}
                              className="text-blue-600 hover:underline inline-flex items-center gap-1"
                            >
                              {p.profile_url} <ExternalLink className="h-3 w-3 shrink-0" />
                            </a>
                            {p.source_page_url && (
                              <div className="text-[11px] text-slate-400 truncate">
                                Found on: {p.source_page_url}
                              </div>
                            )}
                          </td>
                          <td className="py-2.5 pr-3">
                            <Badge tone={statusBadgeTone(actStatus)}>{actStatus}</Badge>
                          </td>
                          <td className="py-2.5 pr-3 text-slate-600">
                            {lastPost ? new Date(lastPost).toLocaleDateString() : "Not Available"}
                          </td>
                          <td className="py-2.5 pr-3 text-slate-600">
                            {posts30 !== null && posts30 !== undefined ? posts30 : "Not Available"}
                          </td>
                          <td className="py-2.5 pr-3">
                            <Badge
                              tone={
                                verLabel === "Verified"
                                  ? "success"
                                  : verLabel === "Manual Review" || verLabel === "Pending"
                                  ? "warning"
                                  : "neutral"
                              }
                            >
                              {verLabel}
                            </Badge>
                          </td>
                          <td className="py-2.5 text-right whitespace-nowrap space-x-1.5">
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={(e) => {
                                e.stopPropagation();
                                setSelectedProfile(p);
                                setEditProfileUrl(p.profile_url);
                                setEditAuditNotes(p.audit_notes || "");
                              }}
                            >
                              <Eye className="h-3.5 w-3.5" /> View
                            </Button>
                            {!isViewer && (
                              <>
                                <Button
                                  size="sm"
                                  variant="outline"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    void toggleVerifyProfile(p.profile_id, p.is_verified_match);
                                  }}
                                >
                                  {p.is_verified_match ? "Unverify" : "Verify"}
                                </Button>
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    void removeProfile(p.profile_id);
                                  }}
                                >
                                  <Trash2 className="h-3.5 w-3.5 text-rose-600" />
                                </Button>
                              </>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}

            {selectedProfile && (
              <div className="rounded-lg border border-blue-200 bg-slate-50 p-4 space-y-3 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold text-slate-900">
                    Profile Detail: {selectedProfile.platform.toUpperCase()} ({selectedProfile.display_name || selectedProfile.username || "Profile"})
                  </h3>
                  <button
                    type="button"
                    onClick={() => setSelectedProfile(null)}
                    className="text-slate-400 hover:text-slate-700"
                    aria-label="Close profile detail"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>
                <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3 text-slate-700">
                  <div>
                    <strong>Original URL:</strong>{" "}
                    <span className="break-all">{selectedProfile.profile_url}</span>
                  </div>
                  <div>
                    <strong>Source Webpage:</strong>{" "}
                    <span className="break-all">{selectedProfile.source_page_url || selectedProfile.source}</span>
                  </div>
                  <div>
                    <strong>Verification / Identity:</strong>{" "}
                    {selectedProfile.profile_verification_status || selectedProfile.verification_status} /{" "}
                    {selectedProfile.identity_match_status || (selectedProfile.identity_match ? "Matched" : "Unverified")}
                  </div>
                  <div>
                    <strong>Evidence Collected:</strong>{" "}
                    {new Date(selectedProfile.observed_at).toLocaleString()}
                  </div>
                  <div>
                    <strong>Followers:</strong>{" "}
                    {selectedProfile.follower_count ?? selectedProfile.engagement?.followers_count ?? "Not Available"}
                  </div>
                  <div>
                    <strong>30d / 90d Posts:</strong>{" "}
                    {selectedProfile.posts_30_days ?? selectedProfile.activity?.posts_30d ?? "Not Available"} /{" "}
                    {selectedProfile.posts_90_days ?? selectedProfile.activity?.posts_90d ?? "Not Available"}
                  </div>
                  <div>
                    <strong>Completeness:</strong>{" "}
                    {selectedProfile.profile_completeness_pct !== null &&
                    selectedProfile.profile_completeness_pct !== undefined
                      ? `${selectedProfile.profile_completeness_pct}%`
                      : "Not Available"}
                  </div>
                  <div>
                    <strong>Bio Website:</strong>{" "}
                    {selectedProfile.website_link || "Not Available"}
                  </div>
                </div>
                {selectedProfile.error_detail && (
                  <p className="rounded border border-amber-200 bg-amber-50 px-3 py-2 text-amber-800">
                    <strong>Unable to Fully Analyze:</strong> {selectedProfile.error_detail}
                    {selectedProfile.http_status ? ` (HTTP ${selectedProfile.http_status})` : ""}
                  </p>
                )}
                {selectedProfile.bio_description && (
                  <p className="text-slate-600">
                    <strong>Public Bio:</strong> {selectedProfile.bio_description}
                  </p>
                )}
                {selectedProfile.corrected_at && (
                  <p className="text-[11px] text-slate-500">
                    Last manually updated by user {selectedProfile.corrected_by_user_id} at{" "}
                    {new Date(selectedProfile.corrected_at).toLocaleString()}
                  </p>
                )}
                {!isViewer && (
                  <form onSubmit={saveProfileCorrection} className="grid sm:grid-cols-3 gap-2 pt-2 border-t border-slate-200">
                    <input
                      value={editProfileUrl}
                      onChange={(e) => setEditProfileUrl(e.target.value)}
                      placeholder="Correct profile URL..."
                      className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                    />
                    <input
                      value={editAuditNotes}
                      onChange={(e) => setEditAuditNotes(e.target.value)}
                      placeholder="Audit notes (optional)..."
                      className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                    />
                    <Button type="submit" size="sm" loading={savingProfileEdit}>
                      Save Manual Correction
                    </Button>
                  </form>
                )}
              </div>
            )}
          </Card>

          {/* Advertising Intelligence */}
          <Card className="p-6">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
              <div className="flex items-center gap-2">
                <Megaphone className="h-5 w-5 text-blue-600" />
                <h2 className="text-sm font-semibold text-slate-900">
                  Advertising Transparency & Presence (Google Ads, Meta Ads & Planned Platforms)
                </h2>
              </div>
              {!isViewer && (
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => setShowManualMetaForm((v) => !v)}
                >
                  {showManualMetaForm ? "Close Meta Verification Form" : "Record Meta Ad Library Evidence"}
                </Button>
              )}
            </div>

            {showManualMetaForm && !isViewer && (
              <form
                onSubmit={saveManualMetaEvidence}
                className="mb-4 rounded-lg border border-blue-200 bg-blue-50/40 p-4 space-y-3"
              >
                <div className="text-xs font-semibold text-slate-900">
                  Manual Meta Ad Library Verification (No Paid Meta API Token Needed)
                </div>
                <p className="text-xs text-slate-600">
                  Inspect the public Meta Ad Library using the evidence link below, then record your verified finding here.
                </p>
                <div className="grid sm:grid-cols-3 gap-3">
                  <div>
                    <label className="block text-[11px] font-medium text-slate-700 mb-1">
                      Ad Verification Status
                    </label>
                    <select
                      value={manualAdStatus}
                      onChange={(e) => setManualAdStatus(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                    >
                      <option value="Active ads found">Active ads found</option>
                      <option value="No ads found in checked sources">No ads found in checked sources</option>
                      <option value="Historical ads found">Historical ads found</option>
                      <option value="Advertiser identity mismatch">Advertiser identity mismatch</option>
                      <option value="Unable to verify">Unable to verify</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-[11px] font-medium text-slate-700 mb-1">
                      Observed Advertiser Page Name
                    </label>
                    <input
                      type="text"
                      value={manualAdName}
                      onChange={(e) => setManualAdName(e.target.value)}
                      placeholder="e.g. Official Page Name"
                      className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-medium text-slate-700 mb-1">
                      Observed Ad Count (optional)
                    </label>
                    <input
                      type="number"
                      min={0}
                      value={manualAdsCount}
                      onChange={(e) => setManualAdsCount(e.target.value)}
                      placeholder="0"
                      className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                    />
                  </div>
                </div>
                <div className="grid sm:grid-cols-2 gap-3">
                  <div>
                    <label className="block text-[11px] font-medium text-slate-700 mb-1">
                      Meta Ad Library Snapshot / Search URL
                    </label>
                    <input
                      type="url"
                      value={manualAdUrl}
                      onChange={(e) => setManualAdUrl(e.target.value)}
                      placeholder="https://www.facebook.com/ads/library/..."
                      className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-medium text-slate-700 mb-1">
                      Creative / Evidence Note
                    </label>
                    <input
                      type="text"
                      value={manualAdNote}
                      onChange={(e) => setManualAdNote(e.target.value)}
                      placeholder="e.g. 3 active lead-gen Instagram reels spotted"
                      className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                    />
                  </div>
                </div>
                <div className="flex justify-end">
                  <Button type="submit" size="sm" loading={savingManualAd}>
                    Save Verified Meta Evidence
                  </Button>
                </div>
              </form>
            )}
            {detail.advertising_audits.length === 0 ? (
              <p className="text-xs text-slate-500">
                Click "Save URLs & Run Social + Ads Audit" to inspect Google & Meta Ad transparency sources.
              </p>
            ) : (
              <div className="grid md:grid-cols-2 gap-4">
                {detail.advertising_audits.map((ad) => (
                  <div key={ad.id} className="rounded-lg border border-slate-200 p-4">
                    <div className="flex items-center justify-between gap-2 mb-2">
                      <span className="text-sm font-semibold uppercase text-slate-900">
                        {ad.platform.replace("_", " ")}
                      </span>
                      <Badge tone={statusBadgeTone(ad.ad_status)}>{ad.ad_status}</Badge>
                    </div>
                    <div className="text-xs text-slate-600 space-y-1">
                      <div>
                        <strong>Source:</strong> {ad.source}
                      </div>
                      {ad.advertiser_name && (
                        <div>
                          <strong>Advertiser:</strong> {ad.advertiser_name}
                        </div>
                      )}
                      {ad.ads_count !== null && ad.ads_count !== undefined && (
                        <div>
                          <strong>Observed Ads:</strong> {ad.ads_count}
                        </div>
                      )}
                      {ad.evidence_url && (
                        <div>
                          <a
                            href={ad.evidence_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-blue-600 hover:underline"
                          >
                            Open Ad Transparency Evidence <ExternalLink className="h-3 w-3" />
                          </a>
                        </div>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Card>

          {/* Evidence-Backed Recommendations */}
          <Card className="p-6">
            <div className="flex items-center gap-2 mb-4">
              <CheckCircle2 className="h-5 w-5 text-blue-600" />
              <h2 className="text-sm font-semibold text-slate-900">
                Social & Advertising Recommendations ({detail.recommendations.length})
              </h2>
            </div>
            {detail.recommendations.length === 0 ? (
              <p className="text-xs text-slate-500">
                Run an audit to generate evidence-grounded recommendations.
              </p>
            ) : (
              <div className="space-y-3">
                {detail.recommendations.map((r) => (
                  <div key={r.id} className="rounded-lg border border-slate-200 p-4">
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <span className="text-sm font-semibold text-slate-900">{r.title}</span>
                      <div className="flex items-center gap-2">
                        <Badge>{r.platform}</Badge>
                        <Badge tone={r.priority === "High" ? "danger" : "warning"}>
                          {r.priority}
                        </Badge>
                      </div>
                    </div>
                    <p className="text-xs text-slate-700">
                      <strong>Verified Observation:</strong> {r.verified_observation}
                    </p>
                    <p className="text-xs text-blue-700 mt-1">
                      <strong>Recommended Action:</strong> {r.recommendation}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </Card>

          {/* Social & Discovery Audit History */}
          {(detail.audit_history?.length ?? 0) > 0 && (
            <Card className="p-6">
              <h2 className="text-sm font-semibold text-slate-900 mb-3">
                Social & Discovery Audit History ({detail.audit_history?.length})
              </h2>
              <div className="divide-y divide-slate-100 text-xs">
                {detail.audit_history?.map((h) => (
                  <div key={h.id} className="py-2 flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Badge
                        tone={
                          h.status.startsWith("Completed")
                            ? "success"
                            : h.status === "Unable to Complete"
                            ? "warning"
                            : "neutral"
                        }
                      >
                        {h.status}
                      </Badge>
                      <span className="text-slate-600">
                        Profiles: {String(h.summary?.profiles_audited ?? 0)} • Score:{" "}
                        {h.summary?.display_score !== undefined
                          ? `${Math.min(65, Number(h.summary.display_score))}% / 100%`
                          : "N/A"}
                      </span>
                    </div>
                    <span className="text-slate-400">
                      {new Date(h.started_at).toLocaleString()}
                    </span>
                  </div>
                ))}
              </div>
            </Card>
          )}
        </>
      )}

      {/* Polished Distributed Social Media Scores Modal */}
      {showDistributedModal && detail && (() => {
        const allRows = detail.distributed_platform_scores || [];
        const linkedRows = allRows.filter((r) => Boolean(r.profile_url));
        const issueRows = allRows.filter(
          (r) =>
            r.status_label === "Not Provided" ||
            r.status_label === "Not Verified" ||
            r.status_label === "Private" ||
            r.status_label === "Unable to Access" ||
            r.status_label === "Inactive"
        );
        const visibleRows =
          distTab === "linked" ? linkedRows : distTab === "issues" ? issueRows : allRows;

        const bestRow = [...linkedRows].sort((a, b) => b.raw_score - a.raw_score)[0] || null;
        const weakestRow = [...allRows].sort((a, b) => a.raw_score - b.raw_score)[0] || null;
        const verifiedCnt = linkedRows.filter(
          (r) => r.status_label === "Active" || r.status_label === "Irregular" || r.status_label === "Inactive"
        ).length;
        const pot = detail.score_diagnostics?.potential_score_if_verified;

        const copySummary = async () => {
          const lines = [
            `BizScope AI — Social & Digital Presence Audit (${detail.business.name})`,
            `Overall Score: ${detail.score ? `${Math.min(65, detail.score.display_score)}% / 100% (${detail.score.raw_score}/65)` : "Not Audited"}`,
            ...linkedRows.map(
              (r) => `- ${r.platform.toUpperCase()}: ${Math.min(65, r.display_score)}% / 100% (${r.status_label}) — ${r.profile_url}`
            ),
            ...(detail.score_diagnostics?.client_pitch_summary || []).map((b) => `* ${b}`),
          ];
          try {
            await navigator.clipboard.writeText(lines.join("\n"));
            notify("Copied formatted social audit summary", "success");
          } catch {
            notify("Copy failed in browser permissions", "error");
          }
        };

        return (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
            <div className="w-full max-w-6xl max-h-[92vh] overflow-y-auto rounded-lg border border-slate-200 bg-white p-6 space-y-5">
              <div className="flex items-start justify-between gap-3 border-b border-slate-200 pb-3">
                <div>
                  <h2 className="text-lg font-bold text-slate-900">
                    Distributed Social Media Scores — {detail.business.name}
                  </h2>
                  <p className="text-xs text-slate-500">
                    Per-platform point distribution across Presence (/10), Activity (/15), Consistency (/10), Engagement (/10), Completeness (/12), and Identity (/8)
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setShowDistributedModal(false)}
                  className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                  aria-label="Close distributed social scores"
                >
                  <X className="h-5 w-5" />
                </button>
              </div>

              {/* Top KPI Summary Strip */}
              <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
                <div className="rounded-lg border border-emerald-200 bg-emerald-50/40 p-3">
                  <p className="text-slate-500">Best Performing Platform</p>
                  <p className="mt-1 text-sm font-bold uppercase text-emerald-800">
                    {bestRow ? `${bestRow.platform} (${Math.min(65, bestRow.display_score)}%)` : "None Linked"}
                  </p>
                </div>
                <div className="rounded-lg border border-amber-200 bg-amber-50/40 p-3">
                  <p className="text-slate-500">Weakest / Opportunity</p>
                  <p className="mt-1 text-sm font-bold uppercase text-amber-800">
                    {weakestRow ? `${weakestRow.platform} (${weakestRow.status_label})` : "—"}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-200 p-3">
                  <p className="text-slate-500">Verified vs Restricted</p>
                  <p className="mt-1 text-sm font-bold text-slate-900">
                    {verifiedCnt} Verified / {Math.max(0, linkedRows.length - verifiedCnt)} Unverified
                  </p>
                </div>
                <div className="rounded-lg border border-blue-200 bg-blue-50/40 p-3">
                  <p className="text-slate-500">Potential Score (If Connected)</p>
                  <p className="mt-1 text-sm font-bold text-blue-700">
                    {pot
                      ? `Up to ${pot.potential_display_score}% / 100% (${pot.potential_raw_score}/65)`
                      : "Run audit to estimate"}
                  </p>
                </div>
              </div>

              {/* Filter Tabs inside Modal */}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-1 text-xs">
                  <button
                    type="button"
                    onClick={() => setDistTab("all")}
                    className={`rounded-md px-3 py-1 font-medium transition-colors ${
                      distTab === "all" ? "bg-white text-slate-900 border border-slate-200" : "text-slate-600"
                    }`}
                  >
                    All Platforms ({allRows.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => setDistTab("linked")}
                    className={`rounded-md px-3 py-1 font-medium transition-colors ${
                      distTab === "linked" ? "bg-white text-slate-900 border border-slate-200" : "text-slate-600"
                    }`}
                  >
                    Linked Only ({linkedRows.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => setDistTab("issues")}
                    className={`rounded-md px-3 py-1 font-medium transition-colors ${
                      distTab === "issues" ? "bg-white text-slate-900 border border-slate-200" : "text-slate-600"
                    }`}
                  >
                    Unanalyzed / Issues ({issueRows.length})
                  </button>
                </div>
              </div>

              {visibleRows.length > 0 && (
                <div className="h-52">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={visibleRows.map((d) => ({
                        platform: d.platform === "x" ? "X" : d.platform.toUpperCase(),
                        score: Math.min(65, d.display_score),
                      }))}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                      <XAxis dataKey="platform" tick={{ fontSize: 11 }} />
                      <YAxis domain={[0, 65]} tick={{ fontSize: 11 }} />
                      <Tooltip />
                      <Bar dataKey="score" fill="#2563EB" name="Platform Score (% / 100%)" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}

              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 bg-slate-50 text-slate-500">
                    <tr>
                      <th className="py-2.5 px-3">Platform</th>
                      <th className="py-2.5 px-3">Status</th>
                      <th className="py-2.5 px-3">Score (/65 & /100)</th>
                      <th className="py-2.5 px-3">Share</th>
                      <th className="py-2.5 px-3">Presence</th>
                      <th className="py-2.5 px-3">Activity</th>
                      <th className="py-2.5 px-3">Consistency</th>
                      <th className="py-2.5 px-3">Engagement</th>
                      <th className="py-2.5 px-3">Complete</th>
                      <th className="py-2.5 px-3">Identity</th>
                      <th className="py-2.5 px-3">Diagnostic / Last Activity</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {visibleRows.map((row) => (
                      <tr key={row.platform} className="hover:bg-slate-50">
                        <td className="py-2.5 px-3">
                          <PlatformBrandBadge platform={row.platform} />
                          {row.profile_url && (
                            <a
                              href={row.profile_url}
                              target="_blank"
                              rel="noreferrer"
                              className="text-[11px] text-blue-600 hover:underline truncate block max-w-[160px] mt-1"
                            >
                              {row.profile_url}
                            </a>
                          )}
                        </td>
                        <td className="py-2.5 px-3">
                          <Badge tone={statusBadgeTone(row.status_label)}>{row.status_label}</Badge>
                        </td>
                        <td className="py-2.5 px-3 font-semibold text-blue-700 whitespace-nowrap">
                          {Math.min(65, row.display_score)}% / 100%
                          <div className="text-[11px] font-normal text-slate-500">
                            {row.raw_score} / {row.maximum_score}
                          </div>
                        </td>
                        <td className="py-2.5 px-3 font-medium text-slate-700">
                          {row.share_of_total_pct}%
                        </td>
                        <td className="py-2.5 px-3">
                          <ScoreMiniBar score={row.components.presence?.score ?? 0} max={10} />
                        </td>
                        <td className="py-2.5 px-3">
                          <ScoreMiniBar score={row.components.activity?.score ?? 0} max={15} />
                        </td>
                        <td className="py-2.5 px-3">
                          <ScoreMiniBar score={row.components.consistency?.score ?? 0} max={10} />
                        </td>
                        <td className="py-2.5 px-3">
                          <ScoreMiniBar score={row.components.engagement?.score ?? 0} max={10} />
                        </td>
                        <td className="py-2.5 px-3">
                          <ScoreMiniBar score={row.components.completeness?.score ?? 0} max={12} />
                        </td>
                        <td className="py-2.5 px-3">
                          <ScoreMiniBar score={row.components.identity_match?.score ?? 0} max={8} />
                        </td>
                        <td className="py-2.5 px-3 max-w-[240px] text-slate-600">
                          {row.last_post_date && (
                            <div className="text-[11px] text-slate-800 font-medium">
                              Last Post: {new Date(row.last_post_date).toLocaleDateString()}
                            </div>
                          )}
                          <div>{row.note}</div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-blue-200 bg-blue-50/60 px-4 py-3 text-xs">
                <div>
                  <span className="font-semibold text-slate-900">
                    Combined Digital Presence Score:{" "}
                  </span>
                  <span className="font-bold text-blue-700 text-sm">
                    {detail.score
                      ? `${Math.min(65, detail.score.display_score)}% / 100% (${detail.score.raw_score} / ${detail.score.maximum_score})`
                      : "Not Audited"}
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <Button size="sm" variant="outline" onClick={copySummary}>
                    <Copy className="h-3.5 w-3.5" /> Copy Summary
                  </Button>
                  <Button size="sm" variant="outline" loading={exportingPdf} onClick={exportPdf}>
                    <FileDown className="h-3.5 w-3.5" /> Export PDF
                  </Button>
                  {!isViewer && (
                    <Button
                      size="sm"
                      onClick={() => {
                        setShowDistributedModal(false);
                        setShowEmailModal(true);
                      }}
                    >
                      <Mail className="h-3.5 w-3.5" /> Draft Client Pitch Email
                    </Button>
                  )}
                </div>
              </div>
            </div>
          </div>
        );
      })()}

      {/* Dedicated View Modal: Social Links, Activity Score, Why Less, Last Activity & Unanalyzed Platforms */}
      {showViewModal && detail && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <div className="w-full max-w-4xl max-h-[92vh] overflow-y-auto rounded-lg border border-slate-200 bg-white p-6 space-y-5">
            <div className="flex items-start justify-between gap-3 border-b border-slate-200 pb-3">
              <div>
                <h2 className="text-lg font-bold text-slate-900">
                  Social & Digital Presence View — {detail.business.name}
                </h2>
                <p className="text-xs text-slate-500">
                  Social links, activity-based score, point reduction reasons, last activity, and unanalyzed platforms
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowViewModal(false)}
                className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                aria-label="Close view report"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="grid sm:grid-cols-4 gap-3 text-xs">
              <div className="rounded-lg border border-slate-200 p-3">
                <p className="text-slate-500">Verified Activity Score</p>
                <p className="mt-1 text-xl font-bold text-blue-600">
                  {detail.score
                    ? `${Math.min(65, detail.score.display_score)}% / 100%`
                    : "Not Audited Yet"}
                </p>
                {detail.score && (
                  <p className="text-[11px] text-slate-500">
                    Raw: {detail.score.raw_score} / {detail.score.maximum_score}
                  </p>
                )}
              </div>
              <div className="rounded-lg border border-blue-200 bg-blue-50/40 p-3">
                <p className="text-slate-500">Potential If Connected</p>
                <p className="mt-1 text-lg font-bold text-blue-800">
                  {detail.score_diagnostics?.potential_score_if_verified
                    ? `${detail.score_diagnostics.potential_score_if_verified.potential_display_score}% / 100%`
                    : "—"}
                </p>
                <p className="text-[11px] text-slate-500">
                  If restricted platforms verified
                </p>
              </div>
              <div className="rounded-lg border border-slate-200 p-3">
                <p className="text-slate-500">Last Social Post Activity</p>
                <p className="mt-1 text-sm font-semibold text-slate-900">
                  {detail.score_diagnostics?.last_activity?.latest_post_date
                    ? `${new Date(
                        detail.score_diagnostics.last_activity.latest_post_date
                      ).toLocaleDateString()} (${
                        detail.score_diagnostics.last_activity.latest_post_platform
                      })`
                    : "Not Available"}
                </p>
                <p className="text-[11px] text-slate-500">
                  Checked:{" "}
                  {detail.score_diagnostics?.last_activity?.last_checked_at
                    ? new Date(
                        detail.score_diagnostics.last_activity.last_checked_at
                      ).toLocaleString()
                    : "Not yet checked"}
                </p>
              </div>
              <div className="rounded-lg border border-slate-200 p-3">
                <p className="text-slate-500">Links & Restrictions</p>
                <p className="mt-1 text-sm font-semibold text-slate-900">
                  {detail.profiles.length} Linked Profile(s)
                </p>
                <p className="text-[11px] text-amber-700">
                  {detail.score_diagnostics?.unanalyzed_items.length ?? 0} Unanalyzed / Missing
                </p>
              </div>
            </div>

            {(detail.score_diagnostics?.client_pitch_summary?.length ?? 0) > 0 && (
              <div className="rounded-lg border border-blue-200 bg-blue-50/50 p-4 text-xs space-y-1.5">
                <div className="flex items-center gap-1.5 font-semibold text-slate-900">
                  <Sparkles className="h-4 w-4 text-blue-600" />
                  Client Opportunity Summary
                </div>
                <ul className="list-disc pl-5 space-y-1 text-slate-700">
                  {detail.score_diagnostics?.client_pitch_summary?.map((line, i) => (
                    <li key={i}>{line}</li>
                  ))}
                </ul>
              </div>
            )}

            <div className="space-y-2">
              <h3 className="text-sm font-semibold text-slate-900">Social Media Links & Activity</h3>
              {detail.profiles.length === 0 ? (
                <p className="text-xs text-slate-500">
                  No social media links recorded or detected on website yet.
                </p>
              ) : (
                <div className="divide-y divide-slate-100 rounded-lg border border-slate-200 text-xs">
                  {detail.profiles.map((p) => (
                    <div key={p.profile_id} className="p-3 flex flex-wrap items-center justify-between gap-2">
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <PlatformBrandBadge platform={p.platform} />
                          <a
                            href={p.profile_url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-blue-600 hover:underline break-all"
                          >
                            {p.profile_url}
                          </a>
                        </div>
                        <div className="text-[11px] text-slate-500">
                          Last Activity:{" "}
                          {p.last_post_date || p.activity?.latest_post_date
                            ? new Date(
                                (p.last_post_date || p.activity?.latest_post_date) as string
                              ).toLocaleDateString()
                            : "Not Available"}{" "}
                          · 30d Posts: {p.posts_30_days ?? p.activity?.posts_30d ?? "Not Available"}
                          {p.error_detail ? ` · Diagnostic: ${p.error_detail}` : ""}
                        </div>
                      </div>
                      <Badge tone={statusBadgeTone(p.activity?.activity_status || p.status_label)}>
                        {p.activity?.activity_status || p.status_label}
                      </Badge>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {detail.score_diagnostics && (
              <div className="grid md:grid-cols-2 gap-4 text-xs">
                <div className="space-y-2">
                  <h3 className="text-sm font-semibold text-slate-900">Why Score Is Less</h3>
                  {detail.score_diagnostics.reasons_for_lower_score.length === 0 ? (
                    <p className="text-slate-500">No deductions recorded yet.</p>
                  ) : (
                    detail.score_diagnostics.reasons_for_lower_score.map((r) => (
                      <div key={r.key} className="rounded border border-slate-200 p-2.5">
                        <div className="flex justify-between font-semibold">
                          <span>{r.component}</span>
                          <span className="text-rose-600">
                            {r.earned}/{r.max}
                          </span>
                        </div>
                        <p className="text-slate-600 mt-0.5">{r.reason}</p>
                      </div>
                    ))
                  )}
                </div>

                <div className="space-y-2">
                  <h3 className="text-sm font-semibold text-slate-900">
                    Unable to Analyze / Unverified Platforms
                  </h3>
                  {detail.score_diagnostics.unanalyzed_items.length === 0 ? (
                    <p className="text-emerald-700">All sources analyzed cleanly.</p>
                  ) : (
                    detail.score_diagnostics.unanalyzed_items.map((u, idx) => (
                      <div key={`${u.platform}-${idx}`} className="rounded border border-amber-200 bg-amber-50/40 p-2.5">
                        <div className="flex justify-between items-center gap-2 font-semibold">
                          <PlatformBrandBadge platform={u.platform} />
                          <Badge tone={statusBadgeTone(u.status_label)}>{u.status_label}</Badge>
                        </div>
                        <p className="text-slate-700 mt-1">{u.reason}</p>
                      </div>
                    ))
                  )}
                </div>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-end gap-2 border-t border-slate-200 pt-3">
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  setShowViewModal(false);
                  setShowDistributedModal(true);
                }}
              >
                <BarChart3 className="h-3.5 w-3.5" /> Open Distributed Scores
              </Button>
              <Button size="sm" variant="outline" loading={exportingPdf} onClick={exportPdf}>
                <FileDown className="h-3.5 w-3.5" /> Export PDF
              </Button>
              {!isViewer && (
                <Button
                  size="sm"
                  onClick={() => {
                    setShowViewModal(false);
                    setShowEmailModal(true);
                  }}
                >
                  <Mail className="h-3.5 w-3.5" /> Draft Client Pitch Email
                </Button>
              )}
            </div>
          </div>
        </div>
      )}

      {showEmailModal && detail && (
        <EmailClientModal
          businessId={detail.business.id}
          businessName={detail.business.name}
          onClose={() => setShowEmailModal(false)}
          onSent={() => void loadSocialDetail(detail.business.id)}
        />
      )}
    </div>
  );
}
