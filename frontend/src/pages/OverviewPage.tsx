import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Download, RefreshCw, Trash2, X } from "lucide-react";
import { api, getErrorMessage } from "@/services/api";
import { useAuth } from "@/hooks/useAuth";
import { useToast } from "@/hooks/useToast";
import type { DashboardSummary } from "@/types/api";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  PageSpinner,
  ScorePill,
  classificationTone,
} from "@/components/ui";

const PIE_COLORS = ["#10B981", "#F59E0B", "#3B82F6", "#EF4444", "#6366F1", "#64748B"];

export function OverviewPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin" || user?.role === "super_admin";
  const isViewer = user?.role === "viewer";
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState(false);
  const [selectedLeadIds, setSelectedLeadIds] = useState<string[]>([]);
  const [deleting, setDeleting] = useState(false);
  const { notify } = useToast();

  const loadSummary = async () => {
    setLoading(true);
    try {
      const res = await api.get<DashboardSummary>("/dashboard/summary");
      setData(res.data);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadSummary();
  }, []);

  const downloadExcel = async () => {
    setExporting(true);
    try {
      const res = await api.post("/reports/export/excel", {}, { responseType: "blob" });
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const a = document.createElement("a");
      a.href = url;
      a.download = "bizscope_overview_report.xlsx";
      a.click();
      window.URL.revokeObjectURL(url);
      notify("Excel report downloaded", "success");
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setExporting(false);
    }
  };

  const deleteSelectedLeads = async () => {
    if (selectedLeadIds.length === 0) return;
    if (!window.confirm(`Delete ${selectedLeadIds.length} selected business(es)?`)) return;
    setDeleting(true);
    try {
      const res = await api.post<{ deleted_count: number }>("/businesses/bulk-delete", {
        business_ids: selectedLeadIds,
      });
      notify(`Deleted ${res.data.deleted_count} business record(s)`, "success");
      setSelectedLeadIds([]);
      await loadSummary();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setDeleting(false);
    }
  };

  const clearDemoData = async () => {
    if (!window.confirm("Delete all [DEMO] sample businesses from your organization?")) return;
    setDeleting(true);
    try {
      const res = await api.delete<{ deleted_count: number }>("/admin/demo-data");
      notify(`Cleared ${res.data.deleted_count} demo record(s)`, "success");
      await loadSummary();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setDeleting(false);
    }
  };

  if (loading) return <PageSpinner label="Loading organization intelligence..." />;
  if (!data) return null;

  const k = data.kpis;
  const kpiCards = [
    { label: "Total Businesses", value: k.total_businesses },
    { label: "With Website", value: k.with_website },
    { label: "No Website", value: k.without_website },
    { label: "HTTPS Websites", value: k.https_websites },
    { label: "HTTP Only", value: k.http_only_websites },
    { label: "Unreachable / Errors", value: k.unreachable_websites },
    { label: "SSL / Security Issues", value: k.ssl_issues },
    { label: "SEO Issues", value: k.seo_issues },
    { label: "Missing Contact Info", value: k.missing_contact_info },
    { label: "High-Opportunity Leads", value: k.high_opportunity_businesses },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Executive Overview</h1>
          <p className="text-sm text-slate-500">
            Live digital presence metrics across your organization's discovered businesses
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {selectedLeadIds.length > 0 && !isViewer && (
            <>
              <Button size="sm" variant="danger" loading={deleting} onClick={deleteSelectedLeads}>
                <Trash2 className="h-3.5 w-3.5" /> Delete Selected ({selectedLeadIds.length})
              </Button>
              <Button size="sm" variant="outline" onClick={() => setSelectedLeadIds([])}>
                <X className="h-3.5 w-3.5" /> Clear Selection
              </Button>
            </>
          )}
          {isAdmin && (
            <Button variant="outline" size="sm" loading={deleting} onClick={clearDemoData}>
              <Trash2 className="h-3.5 w-3.5" /> Clear Demo Data
            </Button>
          )}
          <Button variant="outline" size="sm" onClick={loadSummary}>
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </Button>
          <Button size="sm" loading={exporting} onClick={downloadExcel}>
            <Download className="h-3.5 w-3.5" /> Export Excel
          </Button>
        </div>
      </div>

      {/* KPI Grid */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-4">
        {kpiCards.map((card) => (
          <Card key={card.label} className="p-4">
            <p className="text-xs font-medium text-slate-500">{card.label}</p>
            <p className="mt-1.5 text-2xl font-bold text-slate-900">{card.value}</p>
          </Card>
        ))}
      </div>

      {k.total_businesses === 0 ? (
        <EmptyState
          title="No businesses discovered yet"
          description="Search OpenStreetMap Overpass by city and category, or import a CSV/Excel file to start auditing digital presence."
          action={
            <Link
              to="/discover"
              className="inline-flex items-center rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700"
            >
              Go to Discover Businesses
            </Link>
          }
        />
      ) : (
        <>
          {/* Charts */}
          <div className="grid lg:grid-cols-2 gap-6">
            <Card className="p-5">
              <h2 className="text-sm font-semibold text-slate-900 mb-4">
                Website Classification Breakdown
              </h2>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={data.website_classification_chart}
                      dataKey="value"
                      nameKey="name"
                      cx="50%"
                      cy="50%"
                      outerRadius={85}
                      label
                    >
                      {data.website_classification_chart.map((_, idx) => (
                        <Cell key={idx} fill={PIE_COLORS[idx % PIE_COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip />
                  </PieChart>
                </ResponsiveContainer>
              </div>
            </Card>

            <Card className="p-5">
              <h2 className="text-sm font-semibold text-slate-900 mb-4">
                Audit Findings by Severity
              </h2>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.finding_severity_chart}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                    <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
                    <Tooltip />
                    <Bar dataKey="value" fill="#2563EB" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>
          </div>

          {/* Leads & Recent Audits */}
          <div className="grid lg:grid-cols-2 gap-6">
            <Card className="p-5">
              <div className="flex items-center justify-between mb-4">
                <h2 className="text-sm font-semibold text-slate-900">Top Opportunity Leads</h2>
                <Link to="/businesses" className="text-xs font-medium text-blue-600 hover:underline">
                  View all
                </Link>
              </div>
              {data.top_opportunity_leads.length === 0 ? (
                <p className="text-sm text-slate-500 py-6 text-center">
                  Run website audits to compute opportunity signals.
                </p>
              ) : (
                <div className="divide-y divide-slate-100">
                  {data.top_opportunity_leads.map((lead) => (
                    <div key={lead.business_id} className="py-3 flex items-center justify-between gap-3">
                      <div className="flex items-center gap-2.5 min-w-0">
                        {!isViewer && (
                          <input
                            type="checkbox"
                            aria-label={`Select ${lead.name}`}
                            checked={selectedLeadIds.includes(lead.business_id)}
                            onChange={() =>
                              setSelectedLeadIds((prev) =>
                                prev.includes(lead.business_id)
                                  ? prev.filter((id) => id !== lead.business_id)
                                  : [...prev, lead.business_id]
                              )
                            }
                          />
                        )}
                        <div className="min-w-0">
                          <Link
                            to={`/businesses/${lead.business_id}`}
                            className="text-sm font-semibold text-slate-900 hover:text-blue-600 truncate block"
                          >
                            {lead.name}
                          </Link>
                          <p className="text-xs text-slate-500">
                            {lead.category} {lead.city ? `• ${lead.city}` : ""}
                          </p>
                        </div>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        <Badge tone={classificationTone(lead.classification)}>
                          {lead.classification}
                        </Badge>
                        <ScorePill score={lead.opportunity_score} label="Opp" />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Card>

            <Card className="p-5">
              <div className="flex items-center justify-between mb-4">
                <h2 className="text-sm font-semibold text-slate-900">Recent Website Audits</h2>
                <Link to="/audit" className="text-xs font-medium text-blue-600 hover:underline">
                  Audit queue
                </Link>
              </div>
              {data.recent_audits.length === 0 ? (
                <p className="text-sm text-slate-500 py-6 text-center">No audits executed yet.</p>
              ) : (
                <div className="divide-y divide-slate-100">
                  {data.recent_audits.map((a) => (
                    <div key={a.audit_id} className="py-3 flex items-center justify-between gap-3">
                      <div className="min-w-0">
                        <Link
                          to={`/businesses/${a.business_id}`}
                          className="text-sm font-semibold text-slate-900 hover:text-blue-600 truncate block"
                        >
                          {a.business_name}
                        </Link>
                        <p className="text-xs text-slate-500">
                          {new Date(a.audited_at).toLocaleString()}
                          {a.response_time_ms ? ` • ${a.response_time_ms} ms` : ""}
                        </p>
                      </div>
                      <Badge tone={classificationTone(a.classification)}>{a.classification}</Badge>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
