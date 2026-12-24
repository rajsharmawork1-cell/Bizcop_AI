import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Download, Mail, Play, Search, Trash2, X } from "lucide-react";
import { api, getErrorMessage } from "@/services/api";
import { useAuth } from "@/hooks/useAuth";
import { useToast } from "@/hooks/useToast";
import type { BusinessSummary, PaginatedBusinesses } from "@/types/api";
import { BackButton } from "@/components/BackButton";
import { EmailClientModal } from "@/components/EmailClientModal";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  PageSpinner,
  ScorePill,
  classificationTone,
} from "@/components/ui";
import { formatPhoneForCountry } from "@/utils/contact";

interface BusinessesViewProps {
  title: string;
  subtitle: string;
  defaultSort?: string;
  defaultClassification?: string;
  minOpportunity?: number;
  auditedOnly?: boolean;
}

export function BusinessesPage({
  title = "All Businesses",
  subtitle = "Search, filter, audit, and export discovered businesses",
  defaultSort = "discovered_at",
  defaultClassification = "",
  minOpportunity,
  auditedOnly = false,
}: Partial<BusinessesViewProps>) {
  const { user } = useAuth();
  const { notify } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const isViewer = user?.role === "viewer";
  const [items, setItems] = useState<BusinessSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(() => {
    const p = Number(searchParams.get("page") || "1");
    return Number.isFinite(p) && p >= 1 ? p : 1;
  });
  const [search, setSearch] = useState(() => searchParams.get("q") || "");
  const [classification, setClassification] = useState(
    () => searchParams.get("cls") ?? defaultClassification
  );
  const [authenticityFilter, setAuthenticityFilter] = useState(
    () => searchParams.get("auth") || ""
  );
  const [assigneeFilter, setAssigneeFilter] = useState(
    () => searchParams.get("assignee") || ""
  );
  const [excludeClosed, setExcludeClosed] = useState(
    () => searchParams.get("closed") !== "0"
  );
  const [sortBy, setSortBy] = useState(() => searchParams.get("sort") || defaultSort);
  const [loading, setLoading] = useState(true);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [auditingId, setAuditingId] = useState<string | null>(null);
  const [auditProgress, setAuditProgress] = useState<{
    businessId: string;
    businessName: string;
    step: string;
    pagesDiscovered?: number;
    pagesProcessed?: number;
    socialsDetected?: number;
  } | null>(null);
  const [batchLoading, setBatchLoading] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [emailModalBiz, setEmailModalBiz] = useState<{ id: string; name: string } | null>(null);

  const loadBusinesses = async () => {
    setLoading(true);
    try {
      const res = await api.get<PaginatedBusinesses>("/businesses", {
        params: {
          search: search || undefined,
          classification: classification || undefined,
          authenticity_status: authenticityFilter || undefined,
          assigned_to_user_id: assigneeFilter || undefined,
          audited_only: auditedOnly ? true : undefined,
          exclude_closed: excludeClosed,
          sort_by: sortBy,
          sort_dir: sortBy === "name" ? "asc" : "desc",
          page,
          page_size: 20,
        },
      });
      let filtered = res.data.items;
      if (minOpportunity !== undefined) {
        filtered = filtered.filter((b) => (b.opportunity_score ?? 0) >= minOpportunity);
      }
      setItems(filtered);
      setTotal(res.data.total);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!searchParams.has("cls")) {
      setClassification(defaultClassification);
    }
    if (!searchParams.has("sort")) {
      setSortBy(defaultSort);
    }
    if (!searchParams.has("page")) {
      setPage(1);
    }
  }, [defaultClassification, defaultSort]);

  useEffect(() => {
    const next = new URLSearchParams();
    if (search) next.set("q", search);
    if (classification && classification !== defaultClassification) next.set("cls", classification);
    if (authenticityFilter) next.set("auth", authenticityFilter);
    if (assigneeFilter) next.set("assignee", assigneeFilter);
    if (!excludeClosed) next.set("closed", "0");
    if (sortBy && sortBy !== defaultSort) next.set("sort", sortBy);
    if (page > 1) next.set("page", String(page));
    setSearchParams(next, { replace: true });
  }, [search, classification, authenticityFilter, assigneeFilter, excludeClosed, sortBy, page, defaultClassification, defaultSort]);

  useEffect(() => {
    void loadBusinesses();
  }, [page, sortBy, classification, authenticityFilter, assigneeFilter, excludeClosed, auditedOnly]);

  const updateMonitoringStage = async (businessId: string, stage: string) => {
    try {
      await api.patch(`/businesses/${businessId}`, {
        monitoring_stage: stage,
      });
      notify(
        stage === "none"
          ? "Removed from Monitoring"
          : stage === "working"
          ? "Added to Monitoring (Currently Working)"
          : "Added to Monitoring (Selected for Future)",
        "success"
      );
      await loadBusinesses();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const handleAudit = async (businessId: string, businessName?: string) => {
    setAuditingId(businessId);
    setAuditProgress({
      businessId,
      businessName: businessName || "Business",
      step: "Queued",
    });
    try {
      const startRes = await api.post<{ job_id: string; status: string; current_step: string }>(
        `/audits/${businessId}/start`
      );
      const jobId = startRes.data.job_id;

      let finished = false;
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
        setAuditProgress({
          businessId,
          businessName: businessName || "Business",
          step: rs.current_step || jobRes.data.status,
          pagesDiscovered: rs.pages_discovered,
          pagesProcessed: rs.pages_processed,
          socialsDetected: rs.social_profiles_detected,
        });

        if (jobRes.data.status === "completed") {
          finished = true;
          notify(
            `Audit complete: ${rs.pages_processed ?? 0} page(s) analyzed, ${rs.social_profiles_detected ?? 0} social profile(s) detected`,
            "success"
          );
          break;
        }
        if (jobRes.data.status === "failed") {
          throw new Error(jobRes.data.error_message || "Audit failed");
        }
      }
      if (!finished) {
        notify("Audit is continuing in background; refresh shortly for final results.", "info");
      }
      await loadBusinesses();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setAuditingId(null);
    }
  };

  const handleBatchAudit = async () => {
    if (selectedIds.length === 0) return;
    setBatchLoading(true);
    try {
      const res = await api.post<{ job_id: string; total_items: number }>("/audits/batch", {
        business_ids: selectedIds,
      });
      notify(`Queued background audit job for ${res.data.total_items} business(es)`, "success");
      setSelectedIds([]);
      setTimeout(() => void loadBusinesses(), 3000);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setBatchLoading(false);
    }
  };

  const handleDeleteSelected = async () => {
    if (selectedIds.length === 0) return;
    if (!window.confirm(`Delete ${selectedIds.length} selected business record(s) and their audits?`)) {
      return;
    }
    setDeleting(true);
    try {
      const res = await api.post<{ deleted_count: number }>("/businesses/bulk-delete", {
        business_ids: selectedIds,
      });
      notify(`Deleted ${res.data.deleted_count} business record(s)`, "success");
      setSelectedIds([]);
      await loadBusinesses();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setDeleting(false);
    }
  };

  const handleClearFiltersAndSelection = () => {
    setSearch("");
    setClassification(defaultClassification);
    setAuthenticityFilter("");
    setAssigneeFilter("");
    setSelectedIds([]);
    setPage(1);
  };

  const exportExcel = async () => {
    try {
      const res = await api.post(
        "/reports/export/excel",
        {
          search: search || undefined,
          classification: classification || undefined,
          min_opportunity_score: minOpportunity,
        },
        { responseType: "blob" }
      );
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const a = document.createElement("a");
      a.href = url;
      a.download = "bizscope_businesses_export.xlsx";
      a.click();
      window.URL.revokeObjectURL(url);
      notify("Excel workbook exported", "success");
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-start gap-3">
          <BackButton fallbackPath="/dashboard" className="mt-1" />
          <div>
            <h1 className="text-2xl font-bold text-slate-900">{title}</h1>
            <p className="text-sm text-slate-500">{subtitle}</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {selectedIds.length > 0 && !isViewer && (
            <>
              <Button size="sm" variant="secondary" loading={batchLoading} onClick={handleBatchAudit}>
                <Play className="h-3.5 w-3.5" /> Audit Selected ({selectedIds.length})
              </Button>
              <Button size="sm" variant="danger" loading={deleting} onClick={handleDeleteSelected}>
                <Trash2 className="h-3.5 w-3.5" /> Delete Selected ({selectedIds.length})
              </Button>
            </>
          )}
          <Button size="sm" variant="outline" onClick={handleClearFiltersAndSelection}>
            <X className="h-3.5 w-3.5" /> Clear {selectedIds.length > 0 ? "Selection / Filters" : "Filters"}
          </Button>
          <Button size="sm" variant="outline" onClick={exportExcel}>
            <Download className="h-3.5 w-3.5" /> Export Excel
          </Button>
        </div>
      </div>

      {/* Real-time Website Crawl & Social Discovery Progress */}
      {auditProgress && (
        <Card className="p-3.5 border-blue-200 bg-blue-50/70">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-semibold text-slate-900">{auditProgress.businessName}:</span>
              <Badge tone={auditProgress.step === "Completed" ? "success" : "info"}>
                {auditProgress.step}
              </Badge>
              {auditProgress.pagesDiscovered !== undefined && (
                <span className="text-slate-600">
                  Pages: {auditProgress.pagesProcessed ?? 0}/{auditProgress.pagesDiscovered}
                </span>
              )}
              {auditProgress.socialsDetected !== undefined && (
                <span className="text-slate-600">
                  Social Profiles Detected: {auditProgress.socialsDetected}
                </span>
              )}
            </div>
            <div className="flex items-center gap-2">
              <Link
                to={`/social/${auditProgress.businessId}`}
                className="rounded border border-blue-300 bg-white px-2.5 py-1 font-medium text-blue-700 hover:bg-blue-50"
              >
                Open Social Media & Ads Audit
              </Link>
              <button
                type="button"
                onClick={() => setAuditProgress(null)}
                className="text-slate-400 hover:text-slate-700"
                aria-label="Dismiss progress"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>
        </Card>
      )}

      {/* Filters */}
      <Card className="p-4">
        <div className="grid sm:grid-cols-2 lg:grid-cols-5 gap-3 items-center">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              setPage(1);
              void loadBusinesses();
            }}
            className="sm:col-span-2 flex gap-2"
          >
            <div className="relative flex-1">
              <Search className="h-4 w-4 text-slate-400 absolute left-3 top-2.5" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search name, city, category, website..."
                className="w-full rounded-lg border border-slate-300 pl-9 pr-3 py-2 text-sm"
              />
            </div>
            <Button type="submit" variant="outline" size="md">
              Filter
            </Button>
          </form>

          <select
            value={classification}
            onChange={(e) => {
              setClassification(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
          >
            <option value="">All Website Classifications</option>
            <option value="No Website">No Website</option>
            <option value="HTTPS Website">HTTPS Website</option>
            <option value="HTTP Only">HTTP Only</option>
            <option value="Website Unreachable">Website Unreachable</option>
            <option value="DNS Error">DNS Error</option>
            <option value="Server Error">Server Error</option>
            <option value="Pending Audit">Pending Audit</option>
          </select>

          <select
            value={authenticityFilter}
            onChange={(e) => {
              setAuthenticityFilter(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
          >
            <option value="">All Map Authenticity</option>
            <option value="verified_signals">Verified Map Signals</option>
            <option value="suspicious_review">Suspicious / Fake-Risk</option>
            <option value="unverified">Unverified</option>
          </select>

          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
          >
            <option value="discovered_at">Sort: Most Recent</option>
            <option value="last_audited_at">Sort: Last Audited</option>
            <option value="opportunity_score">Sort: Highest Opportunity</option>
            <option value="technical_health_score">Sort: Technical Health</option>
            <option value="name">Sort: Name (A–Z)</option>
          </select>
        </div>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3 text-xs text-slate-600">
          <label className="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={excludeClosed}
              onChange={(e) => {
                setExcludeClosed(e.target.checked);
                setPage(1);
              }}
            />
            Hide Temporarily & Permanently Closed Businesses
          </label>
          <select
            value={assigneeFilter}
            onChange={(e) => {
              setAssigneeFilter(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-slate-300 px-2.5 py-1 text-xs bg-white"
          >
            <option value="">All Assignees</option>
            <option value="me">Assigned to Me</option>
            <option value="unassigned">Unassigned Only</option>
          </select>
        </div>
      </Card>

      {loading ? (
        <PageSpinner label="Loading businesses..." />
      ) : items.length === 0 ? (
        <EmptyState
          title="No matching businesses"
          description="Try clearing your search filter or discover new businesses from OpenStreetMap or CSV/Excel."
          action={
            <Link
              to="/discover"
              className="inline-flex items-center rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700"
            >
              Discover Businesses
            </Link>
          }
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
                <tr>
                  <th className="py-3 px-4 w-8">
                    <input
                      type="checkbox"
                      checked={selectedIds.length === items.length && items.length > 0}
                      onChange={(e) =>
                        setSelectedIds(e.target.checked ? items.map((i) => i.id) : [])
                      }
                    />
                  </th>
                  <th className="py-3 px-4">Company & Bio</th>
                  <th className="py-3 px-4">Contact & Location</th>
                  <th className="py-3 px-4">Website & Activity</th>
                  <th className="py-3 px-4">SSL Certified</th>
                  <th className="py-3 px-4">Accuracy & Changes Needed</th>
                  <th className="py-3 px-4">Extra Details (Tips & Contact)</th>
                  <th className="py-3 px-4">Opportunity</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {items.map((b) => (
                  <tr key={b.id} className="hover:bg-slate-50/70">
                    <td className="py-3 px-4">
                      <input
                        type="checkbox"
                        checked={selectedIds.includes(b.id)}
                        onChange={() => toggleSelect(b.id)}
                      />
                    </td>
                    <td className="py-3 px-4 max-w-[220px]">
                      <Link
                        to={`/businesses/${b.id}`}
                        className="font-semibold text-slate-900 hover:text-blue-600"
                      >
                        {b.name}
                      </Link>
                      <div className="text-xs text-slate-500 flex items-center gap-1.5 flex-wrap mt-0.5">
                        <span>{b.category}</span>
                        {b.established_year && <Badge tone="neutral">Est. {b.established_year}</Badge>}
                        {b.authenticity_status === "suspicious_review" && (
                          <Badge tone="danger">Suspicious Map Pin</Badge>
                        )}
                        {b.authenticity_status === "verified_signals" && (
                          <Badge tone="success">Verified Signals</Badge>
                        )}
                        {b.assigned_to_name && <Badge tone="neutral">Lead: {b.assigned_to_name}</Badge>}
                        {b.is_demo_data && <Badge tone="info">Demo Sample</Badge>}
                      </div>
                      {b.google_rating !== null && b.google_rating !== undefined && (
                        <div className="text-[11px] text-amber-700 mt-0.5">
                          Google: ★ {b.google_rating} ({b.google_review_count ?? 0} reviews)
                        </div>
                      )}
                      <p className="text-[11px] text-slate-500 line-clamp-2 mt-1">
                        {b.company_bio}
                      </p>
                    </td>
                    <td className="py-3 px-4 text-xs text-slate-600 max-w-[190px]">
                      <div className="font-medium text-slate-800">
                        {formatPhoneForCountry(b.primary_phone, b.country) || "No phone"}
                      </div>
                      <div className="truncate text-slate-500">{b.primary_email || "No email"}</div>
                      <div className="text-[11px] text-slate-400 mt-0.5 truncate">
                        {[b.address, b.city, b.country].filter(Boolean).join(", ") || "—"}
                      </div>
                    </td>
                    <td className="py-3 px-4 max-w-[190px]">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <Badge tone={b.has_website === "Yes" ? "info" : "neutral"}>
                          {b.has_website === "Yes" ? "Has Website" : "No Website"}
                        </Badge>
                        <Badge tone={classificationTone(b.website_classification)}>
                          {b.website_classification}
                        </Badge>
                      </div>
                      <div className="text-[11px] text-slate-500 mt-1">{b.website_activity}</div>
                      {b.last_audited_at && (
                        <div className="text-[10px] text-slate-400 mt-0.5">
                          Audited: {new Date(b.last_audited_at).toLocaleString()}
                        </div>
                      )}
                      {b.website_url && (
                        <div className="text-[11px] text-blue-600 truncate max-w-[180px] mt-0.5">
                          {b.website_url}
                        </div>
                      )}
                    </td>
                    <td className="py-3 px-4 text-xs">
                      <Badge
                        tone={
                          b.ssl_certified.startsWith("Yes")
                            ? "success"
                            : b.ssl_certified.startsWith("No")
                            ? "danger"
                            : "neutral"
                        }
                      >
                        {b.ssl_certified}
                      </Badge>
                    </td>
                    <td className="py-3 px-4 max-w-[250px]">
                      <ScorePill
                        score={b.website_accuracy ?? b.technical_health_score}
                        label="Tech"
                      />
                      {b.social_averages && (b.social_averages.profiles_count > 0 || b.social_score_display !== null) && (
                        <div className="text-[11px] text-slate-600 mt-1">
                          Social: {b.social_score_display !== null && b.social_score_display !== undefined ? `${Math.min(65, b.social_score_display)}% / 100%` : `${b.social_averages.profiles_count} linked`} · IG: {b.social_averages.instagram_status}
                          {b.social_averages.avg_completeness_pct !== null && b.social_averages.avg_completeness_pct !== undefined
                            ? ` · ${b.social_averages.avg_completeness_pct}% complete`
                            : ""}
                        </div>
                      )}
                      <p className="text-[11px] text-slate-600 line-clamp-2 mt-1">
                        {b.changes_needed}
                      </p>
                    </td>
                    <td className="py-3 px-4 max-w-[240px]">
                      <p className="text-[11px] text-slate-600 line-clamp-3">
                        {b.extra_details_tips}
                      </p>
                    </td>
                    <td className="py-3 px-4">
                      <ScorePill score={b.opportunity_score} />
                    </td>
                    <td className="py-3 px-4 text-right space-x-2 whitespace-nowrap">
                      {!isViewer && (
                        <>
                          <select
                            aria-label={`Monitoring status for ${b.name}`}
                            value={b.is_monitored ? b.monitoring_stage || "working" : "none"}
                            onChange={(e) => updateMonitoringStage(b.id, e.target.value)}
                            className="rounded-lg border border-slate-300 bg-white px-2 py-1 text-xs font-medium text-slate-700"
                          >
                            <option value="none">Monitor: Off</option>
                            <option value="working">Monitor: Working</option>
                            <option value="selected_future">Monitor: Future</option>
                          </select>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => setEmailModalBiz({ id: b.id, name: b.name })}
                          >
                            <Mail className="h-3.5 w-3.5" /> Email
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            loading={auditingId === b.id}
                            onClick={() => handleAudit(b.id, b.name)}
                          >
                            Audit
                          </Button>
                        </>
                      )}
                      <Link
                        to={`/social/${b.id}`}
                        className="inline-flex items-center rounded-lg border border-blue-200 bg-blue-50 px-2.5 py-1.5 text-xs font-medium text-blue-700 hover:bg-blue-100"
                      >
                        View Social
                      </Link>
                      <Link
                        to={`/businesses/${b.id}`}
                        className="inline-flex items-center rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        Profile
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex items-center justify-between border-t border-slate-200 px-4 py-3 text-xs text-slate-500">
            <span>
              Page {page} • Total {total} record(s)
            </span>
            <div className="flex gap-2">
              <Button
                size="sm"
                variant="outline"
                disabled={page <= 1}
                onClick={() => setPage((p) => p - 1)}
              >
                Previous
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={page * 20 >= total}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </Button>
            </div>
          </div>
        </Card>
      )}

      {emailModalBiz && (
        <EmailClientModal
          businessId={emailModalBiz.id}
          businessName={emailModalBiz.name}
          onClose={() => setEmailModalBiz(null)}
          onSent={() => void loadBusinesses()}
        />
      )}
    </div>
  );
}
