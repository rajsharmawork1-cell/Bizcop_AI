import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  Bot,
  CheckCircle2,
  ExternalLink,
  FileDown,
  Globe,
  History,
  Mail,
  MapPin,
  Play,
  Share2,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import { api, getErrorMessage } from "@/services/api";
import { useAuth } from "@/hooks/useAuth";
import { useToast } from "@/hooks/useToast";
import type { BusinessDetail } from "@/types/api";
import { buildWhatsAppUrl, formatPhoneForCountry } from "@/utils/contact";
import { BackButton } from "@/components/BackButton";
import { ClientReachedModal } from "@/components/ClientReachedModal";
import { EmailClientModal } from "@/components/EmailClientModal";
import {
  Badge,
  Button,
  Card,
  PageSpinner,
  ScorePill,
  classificationTone,
  severityTone,
} from "@/components/ui";

export function BusinessDetailPage() {
  const { businessId } = useParams<{ businessId: string }>();
  const navigate = useNavigate();
  const { user } = useAuth();
  const { notify } = useToast();
  const isViewer = user?.role === "viewer";
  const isManagerOrAdmin =
    user?.role === "admin" || user?.role === "super_admin" || user?.role === "manager";
  const [teamUsers, setTeamUsers] = useState<{ id: string; full_name: string; role: string }[]>([]);
  const [showEmailModal, setShowEmailModal] = useState(false);
  const [detail, setDetail] = useState<BusinessDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [auditing, setAuditing] = useState(false);
  const [auditStep, setAuditStep] = useState<string | null>(null);
  const [auditStats, setAuditStats] = useState<{
    pagesDiscovered?: number;
    pagesProcessed?: number;
    socialsDetected?: number;
  } | null>(null);
  const [generatingAI, setGeneratingAI] = useState(false);
  const [exportingPdf, setExportingPdf] = useState(false);
  const [runningLighthouse, setRunningLighthouse] = useState(false);
  const [runningPageSpeed, setRunningPageSpeed] = useState(false);
  const [showClientReachedModal, setShowClientReachedModal] = useState(false);

  const loadDetail = async () => {
    if (!businessId) return;
    setLoading(true);
    try {
      const res = await api.get<BusinessDetail>(`/businesses/${businessId}`);
      setDetail(res.data);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadDetail();
    if (isManagerOrAdmin) {
      api
        .get<{ id: string; full_name: string; role: string }[]>("/admin/users")
        .then((r) => setTeamUsers(r.data))
        .catch(() => {});
    }
  }, [businessId, isManagerOrAdmin]);

  const runAudit = async () => {
    if (!businessId) return;
    setAuditing(true);
    setAuditStep("Queued");
    setAuditStats(null);
    try {
      const startRes = await api.post<{ job_id: string }>(`/audits/${businessId}/start`);
      const jobId = startRes.data.job_id;
      for (let attempt = 0; attempt < 90; attempt += 1) {
        await new Promise((r) => setTimeout(r, 800));
        const jobRes = await api.get<{
          status: string;
          error_message?: string | null;
          result_summary?: {
            current_step?: string;
            pages_discovered?: number;
            pages_processed?: number;
            social_profiles_detected?: number;
          } | null;
        }>(`/audits/jobs/${jobId}`);
        const rs = jobRes.data.result_summary || {};
        setAuditStep(rs.current_step || jobRes.data.status);
        setAuditStats({
          pagesDiscovered: rs.pages_discovered,
          pagesProcessed: rs.pages_processed,
          socialsDetected: rs.social_profiles_detected,
        });
        if (jobRes.data.status === "completed") {
          notify(
            `Full audit & social discovery completed (${rs.pages_processed ?? 0} page(s), ${rs.social_profiles_detected ?? 0} social profile(s))`,
            "success"
          );
          break;
        }
        if (jobRes.data.status === "failed") {
          throw new Error(jobRes.data.error_message || "Audit failed");
        }
      }
      await loadDetail();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setAuditing(false);
    }
  };

  const generateAI = async () => {
    if (!businessId) return;
    setGeneratingAI(true);
    try {
      await api.post(`/ai/${businessId}/generate`);
      notify("AI intelligence report generated", "success");
      await loadDetail();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setGeneratingAI(false);
    }
  };

  const runLocalLighthouse = async () => {
    if (!businessId) return;
    setRunningLighthouse(true);
    try {
      const res = await api.post<{
        verification_status: string;
        performance_score?: number | null;
        error_detail?: string | null;
      }>(`/audits/${businessId}/lighthouse`);
      if (res.data.verification_status === "verified") {
        notify(`Lighthouse report saved (Performance ${res.data.performance_score ?? "N/A"}/100)`, "success");
      } else {
        notify(res.data.error_detail || "Local Lighthouse CLI is unavailable in this environment.", "info");
      }
      await loadDetail();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setRunningLighthouse(false);
    }
  };

  const runPageSpeedAudit = async () => {
    if (!businessId) return;
    setRunningPageSpeed(true);
    try {
      const res = await api.post<{
        reports: { strategy: string; api_status: string; performance_score?: number | null; error_detail?: string | null }[];
      }>(`/audits/${businessId}/pagespeed`);
      const mob = res.data.reports.find((r) => r.strategy === "mobile");
      const desk = res.data.reports.find((r) => r.strategy === "desktop");
      if (mob?.api_status === "OK" || desk?.api_status === "OK") {
        notify(
          `PageSpeed saved — Mobile: ${mob?.performance_score ?? "N/A"}/100, Desktop: ${desk?.performance_score ?? "N/A"}/100`,
          "success"
        );
      } else {
        notify(
          `PageSpeed status: ${mob?.api_status || "Unable to Verify"} (${mob?.error_detail || "check PAGESPEED_API_KEY"})`,
          "info"
        );
      }
      await loadDetail();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setRunningPageSpeed(false);
    }
  };

  const downloadPdf = async () => {
    if (!businessId) return;
    setExportingPdf(true);
    try {
      const res = await api.post(
        "/reports/export/pdf",
        { business_id: businessId },
        { responseType: "blob" }
      );
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const a = document.createElement("a");
      a.href = url;
      a.download = `${detail?.business.name || "business"}_report.pdf`;
      a.click();
      window.URL.revokeObjectURL(url);
      notify("PDF report downloaded", "success");
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setExportingPdf(false);
    }
  };

  const updateFollowup = async (followup_status: string) => {
    if (!businessId) return;
    try {
      await api.patch(`/businesses/${businessId}`, { followup_status });
      notify(`Follow-up status updated to ${followup_status}`, "success");
      await loadDetail();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const updateMonitoring = async (monitoring_stage: string) => {
    if (!businessId) return;
    try {
      await api.patch(`/businesses/${businessId}`, { monitoring_stage });
      notify(
        monitoring_stage === "none"
          ? "Removed from Monitoring"
          : "Monitoring schedule updated",
        "success"
      );
      await loadDetail();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const updateRecStatus = async (recId: string, status: string) => {
    try {
      await api.patch(`/audits/recommendations/${recId}`, { status });
      notify("Recommendation status updated", "success");
      await loadDetail();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const assignLead = async (assigned_to_user_id: string) => {
    if (!businessId) return;
    try {
      await api.patch(`/businesses/${businessId}`, { assigned_to_user_id });
      notify("Lead assignment updated", "success");
      await loadDetail();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  if (loading) return <PageSpinner label="Loading business intelligence dossier..." />;
  if (!detail) return null;

  const { business, website, sources, identity_comparison, latest_audit, scores, ai_report, recommendations, audit_history } = detail;
  const googleMapsUrl =
    business.google_maps_url ||
    sources.find(
      (s) =>
        s.source_record_url &&
        (s.source_record_url.toLowerCase().includes("google") ||
          s.source_name.startsWith("Google Places"))
    )?.source_record_url ||
    `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(
      [business.name, business.address, business.city, business.state, business.country]
        .filter(Boolean)
        .join(", ")
    )}`;
  const mapQuery = [
    business.name,
    business.address,
    business.city,
    business.state,
    business.country,
  ]
    .filter(Boolean)
    .join(", ");
  const mapsEmbedKey = import.meta.env.VITE_GOOGLE_MAPS_EMBED_API_KEY?.trim();

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-start gap-3">
          <BackButton fallbackPath="/businesses" className="mt-1" />
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-2xl font-bold text-slate-900">{business.name}</h1>
              <Badge tone={classificationTone(website?.classification || "No Website")}>
                {website?.classification || "No Website"}
              </Badge>
              {business.is_demo_data && <Badge tone="info">Demo Sample</Badge>}
            </div>
            <p className="text-sm text-slate-500 mt-1">
              {business.category} • {[business.address, business.city, business.state, business.country].filter(Boolean).join(", ") || "Location not recorded"}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {isManagerOrAdmin && (
            <select
              value={business.assigned_to_user_id || ""}
              onChange={(e) => assignLead(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium"
            >
              <option value="">Assignee: Unassigned</option>
              {teamUsers.map((tu) => (
                <option key={tu.id} value={tu.id}>
                  Assign: {tu.full_name} ({tu.role})
                </option>
              ))}
            </select>
          )}
          {!isViewer && (
            <>
              <select
                value={business.followup_status}
                onChange={(e) => updateFollowup(e.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium"
              >
                <option value="new">Follow-up: New</option>
                <option value="reviewing">Follow-up: Reviewing</option>
                <option value="contacted">Follow-up: Contacted</option>
                <option value="qualified">Follow-up: Qualified</option>
                <option value="archived">Follow-up: Archived</option>
              </select>
              <select
                value={business.is_monitored ? business.monitoring_stage || "working" : "none"}
                onChange={(e) => updateMonitoring(e.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium"
              >
                <option value="none">Monitor: Off</option>
                <option value="working">Monitor: Currently Working</option>
                <option value="selected_future">Monitor: Selected for Future</option>
              </select>
              <Button size="sm" loading={auditing} onClick={runAudit}>
                <Play className="h-3.5 w-3.5" /> Run Audit
              </Button>
              <Button size="sm" variant="secondary" loading={generatingAI} onClick={generateAI}>
                <Bot className="h-3.5 w-3.5" /> Generate AI Report
              </Button>
            </>
          )}
          <Button size="sm" variant="outline" loading={exportingPdf} onClick={downloadPdf}>
            <FileDown className="h-3.5 w-3.5" /> Export PDF
          </Button>
          {!isViewer && (
            <>
              <Button size="sm" variant="outline" onClick={() => setShowEmailModal(true)}>
                <Mail className="h-3.5 w-3.5" /> Email Client
              </Button>
              <Button
                size="sm"
                variant={business.is_monitored ? "secondary" : "outline"}
                onClick={async () => {
                  try {
                    await api.post(`/leads/businesses/${business.id}/save`);
                    notify("Lead saved permanently", "success");
                    loadDetail();
                  } catch (err) {
                    notify(getErrorMessage(err), "error");
                  }
                }}
              >
                {business.is_monitored ? "Saved Lead" : "Save Lead"}
              </Button>
              <Button size="sm" onClick={() => setShowClientReachedModal(true)}>
                Client Reached
              </Button>
              <Button
                size="sm"
                variant="danger"
                onClick={async () => {
                  if (!businessId || !window.confirm(`Delete "${business.name}" and all its audits?`)) {
                    return;
                  }
                  try {
                    await api.delete(`/businesses/${businessId}`);
                    notify(`Deleted "${business.name}"`, "success");
                    navigate("/businesses");
                  } catch (err) {
                    notify(getErrorMessage(err), "error");
                  }
                }}
              >
                <Trash2 className="h-3.5 w-3.5" /> Delete Business
              </Button>
            </>
          )}
          <a
            href={googleMapsUrl}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-medium text-emerald-700 hover:bg-emerald-100"
          >
            <MapPin className="h-3.5 w-3.5" /> Google Maps <ExternalLink className="h-3 w-3" />
          </a>
          <Link
            to={`/social/${businessId}${(detail.combined_summary?.social_averages?.profiles_count ?? 0) === 0 ? "?autoSearch=1" : ""}`}
            className="inline-flex items-center gap-1.5 rounded-lg border border-blue-200 bg-blue-50 px-3 py-1.5 text-xs font-medium text-blue-700 hover:bg-blue-100"
          >
            <Share2 className="h-3.5 w-3.5" />{" "}
            {(detail.combined_summary?.social_averages?.profiles_count ?? 0) === 0
              ? "Find Social Platforms"
              : "Social & Ads Audit"}
          </Link>
        </div>
      </div>

      {(auditing || auditStep) && (
        <Card className="p-3.5 border-blue-200 bg-blue-50/70">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-semibold text-slate-900">Audit & Social Discovery Progress:</span>
              <Badge tone={auditStep === "Completed" ? "success" : "info"}>
                {auditStep || "Running"}
              </Badge>
              {auditStats?.pagesDiscovered !== undefined && (
                <span className="text-slate-600">
                  Pages Analyzed: {auditStats.pagesProcessed ?? 0}/{auditStats.pagesDiscovered}
                </span>
              )}
              {auditStats?.socialsDetected !== undefined && (
                <span className="text-slate-600">
                  Social Profiles Detected: {auditStats.socialsDetected}
                </span>
              )}
            </div>
            <Link
              to={`/social/${businessId}`}
              className="rounded border border-blue-300 bg-white px-2.5 py-1 font-medium text-blue-700 hover:bg-blue-50"
            >
              Open Social Media & Ads Audit
            </Link>
          </div>
        </Card>
      )}

      {/* Top Info & Dual / Combined Scores */}
      {mapsEmbedKey && mapQuery && (
        <Card className="overflow-hidden p-0">
          <div className="px-5 pt-4">
            <h2 className="text-sm font-semibold text-slate-900">Location</h2>
            <p className="mt-1 text-xs text-slate-500">
              Map preview provided by Google Maps.
            </p>
          </div>
          <iframe
            className="mt-3 h-64 w-full border-0"
            title={`Google Maps location for ${business.name}`}
            src={`https://www.google.com/maps/embed/v1/search?key=${encodeURIComponent(mapsEmbedKey)}&q=${encodeURIComponent(mapQuery)}`}
            loading="lazy"
            referrerPolicy="no-referrer-when-downgrade"
            allowFullScreen
          />
        </Card>
      )}

      <div className="grid md:grid-cols-2 xl:grid-cols-4 gap-5">
        <Card className="p-5 space-y-2 text-sm">
          <h2 className="font-semibold text-slate-900 mb-3">Verified & Discovered Profile</h2>
          <div><span className="text-slate-500">Website:</span> {business.website_url ? <a href={business.website_url} target="_blank" rel="noreferrer" className="text-blue-600 hover:underline">{business.website_url}</a> : "None recorded"}</div>
          <div>
            <span className="text-slate-500">Google Maps:</span>{" "}
            <a
              href={googleMapsUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-blue-600 hover:underline font-medium"
            >
              Open Google Maps Profile <ExternalLink className="h-3 w-3" />
            </a>
          </div>
          <div>
            <span className="text-slate-500">Phone:</span>{" "}
            {formatPhoneForCountry(business.primary_phone, business.country) || "Not recorded"}
            {buildWhatsAppUrl(business.primary_phone) && (
              <a
                href={buildWhatsAppUrl(business.primary_phone) || undefined}
                target="_blank"
                rel="noreferrer"
                className="ml-2 text-xs font-semibold text-emerald-600 hover:underline"
              >
                WhatsApp
              </a>
            )}
          </div>
          <div><span className="text-slate-500">Email:</span> {business.primary_email || "Not recorded"}</div>
          <div><span className="text-slate-500">GBP Status:</span> <Badge tone={business.business_status === "OPERATIONAL" ? "success" : "warning"}>{business.business_status}</Badge></div>
          <div>
            <span className="text-slate-500">Established Year:</span>{" "}
            {business.established_year ? (
              <strong>{business.established_year}</strong>
            ) : (
              <span className="text-slate-400">Not listed (GBP API omits historical founding date)</span>
            )}
          </div>
          {business.google_rating !== null && business.google_rating !== undefined && (
            <div><span className="text-slate-500">Google Rating:</span> ★ {business.google_rating} ({business.google_review_count ?? 0} reviews)</div>
          )}
          <div>
            <span className="text-slate-500">Map Authenticity:</span>{" "}
            <Badge tone={business.authenticity_status === "suspicious_review" ? "danger" : business.authenticity_status === "verified_signals" ? "success" : "neutral"}>
              {business.authenticity_status}
            </Badge>
            {business.authenticity_signals?.length > 0 && (
              <ul className="mt-1 list-disc pl-4 text-xs text-rose-700">
                {business.authenticity_signals.map((s, i) => <li key={i}>{s}</li>)}
              </ul>
            )}
          </div>
          <div><span className="text-slate-500">Verification:</span> <Badge>{business.verification_status}</Badge></div>
          <div>
            <span className="text-slate-500">Sources:</span>{" "}
            {sources.map((s, idx) => (
              <span key={s.id}>
                {idx > 0 && ", "}
                {s.source_record_url ? (
                  <a
                    href={s.source_record_url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-blue-600 hover:underline"
                  >
                    {s.source_name}
                  </a>
                ) : (
                  s.source_name
                )}
              </span>
            ))}
          </div>
        </Card>

        <Card className="p-5">
          <h2 className="text-sm font-semibold text-slate-900 mb-3">Technical Website Health</h2>
          <div className="flex items-baseline gap-2">
            <span className="text-3xl font-bold text-slate-900">
              {scores ? `${Math.min(65, Math.round(scores.technical_health_score))}%` : "—"}
            </span>
            <span className="text-sm text-slate-500">/ 100%</span>
          </div>
          {scores && (
            <div className="mt-3 text-xs text-slate-600 space-y-1">
              <div>Availability: {String(scores.technical_breakdown.availability ?? 0)}</div>
              <div>Security / TLS: {String(scores.technical_breakdown.security ?? 0)}</div>
              <div>On-Page SEO: {String(scores.technical_breakdown.seo ?? 0)}</div>
              <p className="text-[11px] text-slate-400 pt-1">
                Note: Valid SSL/TLS alone does not imply full application security.
              </p>
            </div>
          )}
        </Card>

        <Card className="p-5">
          <h2 className="text-sm font-semibold text-slate-900 mb-3">
            Social &amp; Digital Presence
          </h2>
          <div className="flex items-baseline gap-2">
            <span className="text-3xl font-bold text-indigo-600">
              {detail.combined_summary?.social_score_display !== null &&
              detail.combined_summary?.social_score_display !== undefined
                ? `${Math.min(65, detail.combined_summary.social_score_display)}%`
                : "—"}
            </span>
            <span className="text-sm text-slate-500">/ 100%</span>
          </div>
          <div className="mt-3 text-xs text-slate-600 space-y-1.5">
            <div>
              Instagram:{" "}
              <Badge
                tone={
                  detail.combined_summary?.social_averages.instagram_status === "Active"
                    ? "success"
                    : "neutral"
                }
              >
                {detail.combined_summary?.social_averages.instagram_status ?? "Not Provided"}
              </Badge>
            </div>
            <div>
              Linked Profiles: <strong>{detail.combined_summary?.social_averages.profiles_count ?? 0}</strong>
              {detail.combined_summary?.social_averages.avg_completeness_pct !== null &&
                detail.combined_summary?.social_averages.avg_completeness_pct !== undefined && (
                  <span> · Avg Complete: {detail.combined_summary.social_averages.avg_completeness_pct}%</span>
                )}
            </div>
            {(detail.combined_summary?.social_averages.avg_posts_30d !== null &&
              detail.combined_summary?.social_averages.avg_posts_30d !== undefined) && (
              <div>
                Avg Posts: {detail.combined_summary.social_averages.avg_posts_30d} (30d) /{" "}
                {detail.combined_summary.social_averages.avg_posts_90d ?? "—"} (90d)
              </div>
            )}
          </div>
        </Card>

        <Card className="p-5">
          <h2 className="text-sm font-semibold text-slate-900 mb-3">Explainable Opportunity Score</h2>
          <div className="flex items-baseline gap-2">
            <span className="text-3xl font-bold text-blue-600">
              {scores ? `${Math.min(65, Math.round(scores.opportunity_score))}%` : "—"}
            </span>
            <span className="text-sm text-slate-500">/ 100%</span>
          </div>
          {scores ? (
            <ul className="mt-3 space-y-1 text-xs text-slate-600">
              {scores.opportunity_signals.slice(0, 4).map((sig) => (
                <li key={sig.signal_key} className="flex justify-between gap-2">
                  <span className="truncate">{sig.label}</span>
                  <span className="font-semibold text-slate-800">+{sig.weight}</span>
                </li>
              ))}
              {scores.opportunity_signals.length === 0 && (
                <li className="text-slate-400">No major improvement signals triggered.</li>
              )}
            </ul>
          ) : (
            <p className="mt-3 text-xs text-slate-400">Run an audit to compute signals.</p>
          )}
        </Card>
      </div>

      {/* SSL & SEO Snapshot */}
      {latest_audit && (
        <div className="grid lg:grid-cols-2 gap-6">
          <Card className="p-5">
            <div className="flex items-center gap-2 mb-3">
              <ShieldAlert className="h-4 w-4 text-blue-600" />
              <h2 className="text-sm font-semibold text-slate-900">SSL/TLS & Security Audit</h2>
            </div>
            {latest_audit.ssl_audit ? (
              <div className="text-xs space-y-1.5 text-slate-700">
                <div>HTTPS Enabled: <strong>{latest_audit.ssl_audit.has_https ? "Yes" : "No"}</strong></div>
                <div>Certificate Valid: <strong>{latest_audit.ssl_audit.certificate_valid ? "Yes" : "No"}</strong></div>
                <div>HTTP → HTTPS Redirect: <strong>{latest_audit.ssl_audit.http_to_https_redirect ? "Yes" : "No / Unverified"}</strong></div>
                {latest_audit.ssl_audit.issuer && <div>Issuer: {latest_audit.ssl_audit.issuer}</div>}
                {latest_audit.ssl_audit.days_until_expiry !== null && latest_audit.ssl_audit.days_until_expiry !== undefined && (
                  <div>Days Until Expiry: {latest_audit.ssl_audit.days_until_expiry}</div>
                )}
                {latest_audit.ssl_audit.verification_error && (
                  <div className="text-rose-600">Error: {latest_audit.ssl_audit.verification_error}</div>
                )}
              </div>
            ) : (
              <p className="text-xs text-slate-500">No SSL/TLS data recorded for this audit.</p>
            )}
          </Card>

          <Card className="p-5">
            <div className="flex items-center gap-2 mb-3">
              <Globe className="h-4 w-4 text-blue-600" />
              <h2 className="text-sm font-semibold text-slate-900">SEO & Content Extraction</h2>
            </div>
            {latest_audit.seo_audit ? (
              <div className="text-xs space-y-1.5 text-slate-700">
                <div>Title: <strong>{latest_audit.seo_audit.page_title || "Missing"}</strong></div>
                <div>Meta Description: <strong>{latest_audit.seo_audit.meta_description ? "Present" : "Missing"}</strong></div>
                <div>H1 Headings: <strong>{latest_audit.seo_audit.h1_count}</strong></div>
                <div>Mobile Viewport: <strong>{latest_audit.seo_audit.has_mobile_viewport ? "Configured" : "Missing"}</strong></div>
                <div>Robots.txt / Sitemap.xml: <strong>{latest_audit.seo_audit.has_robots_txt ? "Yes" : "No"} / {latest_audit.seo_audit.has_sitemap_xml ? "Yes" : "No"}</strong></div>
                <div>Contact / About / Services Pages: <strong>{latest_audit.seo_audit.has_contact_page ? "Contact" : "No Contact"}, {latest_audit.seo_audit.has_about_page ? "About" : "No About"}, {latest_audit.seo_audit.has_services_page ? "Services" : "No Services"}</strong></div>
                <div>Broken Sampled Links: <strong>{latest_audit.seo_audit.broken_links_count}</strong></div>
              </div>
            ) : (
              <p className="text-xs text-slate-500">No HTML content extracted for this audit.</p>
            )}
          </Card>
        </div>
      )}

      {/* Local Lighthouse Performance & Core Web Vitals History */}
      {business.website_url && (
        <Card className="p-5">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div className="flex items-center gap-2">
              <Globe className="h-4 w-4 text-blue-600" />
              <h2 className="text-sm font-semibold text-slate-900">
                Website Performance Reports (Google PageSpeed Insights & Lighthouse)
              </h2>
            </div>
            {!isViewer && (
              <div className="flex flex-wrap items-center gap-2">
                <Button size="sm" loading={runningPageSpeed} onClick={runPageSpeedAudit}>
                  Run PageSpeed (Mobile + Desktop)
                </Button>
                <Button size="sm" variant="secondary" loading={runningLighthouse} onClick={runLocalLighthouse}>
                  Run Local Lighthouse
                </Button>
              </div>
            )}
          </div>
          {(!detail.performance_reports || detail.performance_reports.length === 0) ? (
            <p className="text-xs text-slate-500">
              No Lighthouse reports recorded yet. {detail.lighthouse_cli_available
                ? 'Click "Run Local Lighthouse" to collect Performance, Accessibility, SEO, and Best Practices metrics locally.'
                : "Install Google Lighthouse CLI locally (npm i -g lighthouse) or enable LIGHTHOUSE_ENABLED=true in worker environment."}
            </p>
          ) : (
            <div className="space-y-3">
              {detail.performance_reports.slice(0, 5).map((pr) => (
                <div key={pr.id} className="rounded-lg border border-slate-200 p-3 text-xs space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="font-medium text-slate-900">
                      {pr.source} • {new Date(pr.collected_at).toLocaleString()}
                    </div>
                    <Badge tone={pr.verification_status === "verified" ? "success" : "warning"}>
                      {pr.verification_status}
                    </Badge>
                  </div>
                  {pr.verification_status === "verified" ? (
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-slate-700">
                      <div>Performance: <strong>{pr.performance_score ?? "N/A"}/100</strong></div>
                      <div>Accessibility: <strong>{pr.accessibility_score ?? "N/A"}/100</strong></div>
                      <div>SEO: <strong>{pr.seo_score ?? "N/A"}/100</strong></div>
                      <div>Best Practices: <strong>{pr.best_practices_score ?? "N/A"}/100</strong></div>
                      {pr.first_contentful_paint_ms != null && <div>FCP: <strong>{pr.first_contentful_paint_ms} ms</strong></div>}
                      {pr.largest_contentful_paint_ms != null && <div>LCP: <strong>{pr.largest_contentful_paint_ms} ms</strong></div>}
                      {pr.cumulative_layout_shift != null && <div>CLS: <strong>{pr.cumulative_layout_shift}</strong></div>}
                      {pr.total_blocking_time_ms != null && <div>TBT: <strong>{pr.total_blocking_time_ms} ms</strong></div>}
                    </div>
                  ) : (
                    <p className="text-slate-500">{pr.error_detail || "Report could not be verified."}</p>
                  )}
                </div>
              ))}
            </div>
          )}
        </Card>
      )}

      {/* Evidence-Backed Findings */}
      <Card className="p-5">
        <h2 className="text-sm font-semibold text-slate-900 mb-4">
          Evidence-Backed Findings ({latest_audit?.findings.length ?? 0})
        </h2>
        {!latest_audit || latest_audit.findings.length === 0 ? (
          <p className="text-xs text-slate-500">No findings recorded yet. Click "Run Audit" to inspect.</p>
        ) : (
          <div className="space-y-3">
            {latest_audit.findings.map((f) => (
              <div key={f.id} className="rounded-lg border border-slate-200 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2 mb-1.5">
                  <span className="text-sm font-semibold text-slate-900">{f.title}</span>
                  <div className="flex items-center gap-2">
                    <Badge>{f.category}</Badge>
                    <Badge tone={severityTone(f.severity)}>{f.severity}</Badge>
                  </div>
                </div>
                <p className="text-xs text-slate-600">{f.description}</p>
                <div className="mt-2 rounded bg-slate-50 px-3 py-2 text-xs text-slate-700">
                  <strong>Evidence:</strong> {f.evidence}
                </div>
                <p className="mt-2 text-xs text-blue-700">
                  <strong>Recommendation:</strong> {f.recommendation}
                </p>
              </div>
            ))}
          </div>
        )}
      </Card>

      {/* AI Business Intelligence Report */}
      <Card className="p-5">
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-2">
            <Bot className="h-5 w-5 text-blue-600" />
            <h2 className="text-sm font-semibold text-slate-900">AI Business Intelligence Report</h2>
          </div>
          {ai_report && (
            <Badge tone="info">
              {ai_report.provider} ({ai_report.confidence_level} confidence)
            </Badge>
          )}
        </div>
        {!ai_report ? (
          <p className="text-xs text-slate-500">
            Click "Generate AI Report" to synthesize verified company info, opportunities, suggested services, and a grounded follow-up draft.
          </p>
        ) : (
          <div className="space-y-4 text-sm">
            <div>
              <h3 className="text-xs font-semibold uppercase text-slate-500">Verified Overview</h3>
              <p className="mt-1 text-slate-700">{ai_report.business_overview}</p>
            </div>
            <div>
              <h3 className="text-xs font-semibold uppercase text-slate-500">Digital Presence & Health</h3>
              <p className="mt-1 text-slate-700">{ai_report.digital_presence_summary} {ai_report.website_health_summary}</p>
            </div>
            <div className="grid md:grid-cols-2 gap-4">
              <div className="rounded-lg bg-slate-50 p-4 border border-slate-200">
                <h3 className="text-xs font-semibold uppercase text-slate-500 mb-2">Suggested Services</h3>
                <ul className="space-y-2 text-xs text-slate-700">
                  {ai_report.suggested_services.map((s, idx) => (
                    <li key={idx}>
                      <strong>{s.service}:</strong> {s.reason}
                    </li>
                  ))}
                </ul>
              </div>
              <div className="rounded-lg bg-slate-50 p-4 border border-slate-200">
                <h3 className="text-xs font-semibold uppercase text-slate-500 mb-2">Follow-up Message Draft</h3>
                <pre className="whitespace-pre-wrap font-sans text-xs text-slate-700">
                  {ai_report.followup_message_draft}
                </pre>
              </div>
            </div>
          </div>
        )}
      </Card>

      {/* Remediation Checklist */}
      {recommendations.length > 0 && (
        <Card className="p-5">
          <div className="flex items-center gap-2 mb-4">
            <CheckCircle2 className="h-5 w-5 text-blue-600" />
            <h2 className="text-sm font-semibold text-slate-900">AI Remediation Assistant</h2>
          </div>
          <div className="space-y-3">
            {recommendations.map((rec) => (
              <div key={rec.id} className="rounded-lg border border-slate-200 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="text-sm font-semibold text-slate-900">{rec.title}</span>
                    <span className="ml-2 text-xs text-slate-500">Complexity: {rec.complexity}</span>
                  </div>
                  <select
                    value={rec.status}
                    onChange={(e) => updateRecStatus(rec.id, e.target.value)}
                    className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs"
                  >
                    <option value="New">New</option>
                    <option value="Reviewed">Reviewed</option>
                    <option value="In Progress">In Progress</option>
                    <option value="Completed">Completed</option>
                    <option value="Rejected">Rejected</option>
                  </select>
                </div>
                <p className="mt-1.5 text-xs text-slate-600">{rec.why_it_matters}</p>
                {rec.developer_example && (
                  <pre className="mt-2 rounded bg-slate-900 text-slate-100 p-2.5 text-[11px] overflow-x-auto">
                    {rec.developer_example}
                  </pre>
                )}
              </div>
            ))}
          </div>
        </Card>
      )}

      {/* Identity Comparison & Audit History */}
      <div className="grid lg:grid-cols-2 gap-6">
        <Card className="p-5">
          <h2 className="text-sm font-semibold text-slate-900 mb-3">Cross-Source Identity Comparison</h2>
          {identity_comparison.has_conflicts ? (
            <div className="space-y-2 text-xs">
              {identity_comparison.conflicts.map((c, idx) => (
                <div key={idx} className="rounded bg-amber-50 border border-amber-200 p-3 text-amber-900">
                  <strong>{c.field.toUpperCase()}:</strong> {c.issue}
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-slate-500">No conflicting values detected across recorded sources.</p>
          )}
        </Card>

        <Card className="p-5">
          <div className="flex items-center gap-2 mb-3">
            <History className="h-4 w-4 text-blue-600" />
            <h2 className="text-sm font-semibold text-slate-900">Historical Monitoring Log</h2>
          </div>
          {audit_history.length === 0 ? (
            <p className="text-xs text-slate-500">No audit snapshots recorded yet.</p>
          ) : (
            <div className="space-y-2 text-xs">
              {audit_history.map((h) => (
                <div key={h.id} className="flex items-center justify-between rounded border border-slate-200 px-3 py-2">
                  <div>
                    <strong>{h.current_classification}</strong>
                    {h.previous_classification && ` (was ${h.previous_classification})`}
                    <div className="text-slate-400">{new Date(h.recorded_at).toLocaleString()}</div>
                  </div>
                  <div className="text-right">
                    <span className="text-emerald-600">-{h.resolved_issues_count} resolved</span>{" "}
                    <span className="text-rose-600">+{h.new_issues_count} new</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      {showEmailModal && businessId && (
        <EmailClientModal
          businessId={businessId}
          businessName={business.name}
          onClose={() => setShowEmailModal(false)}
          onSent={() => void loadDetail()}
        />
      )}
      {business && (
        <ClientReachedModal
          businessId={business.id}
          businessName={business.name}
          isOpen={showClientReachedModal}
          onClose={() => setShowClientReachedModal(false)}
          onSaved={() => {
            notify("Client interaction recorded", "success");
            loadDetail();
          }}
        />
      )}
    </div>
  );
}
