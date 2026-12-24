import React, { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { CalendarClock, Play, Plus, RefreshCw, Trash2, X } from "lucide-react";
import { api, getErrorMessage } from "@/services/api";
import { useAuth } from "@/hooks/useAuth";
import { EmployeeLeadMonitoringCard } from "@/components/EmployeeLeadMonitoringCard";
import { useToast } from "@/hooks/useToast";
import type { BusinessSummary, PaginatedBusinesses } from "@/types/api";
import { BackButton } from "@/components/BackButton";
import { formatPhoneForCountry } from "@/utils/contact";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  PageSpinner,
  ScorePill,
  classificationTone,
} from "@/components/ui";

function toLocalDatetimeValue(isoOrNow?: string | null): string {
  const dt = isoOrNow ? new Date(isoOrNow) : new Date();
  if (Number.isNaN(dt.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())}T${pad(dt.getHours())}:${pad(dt.getMinutes())}`;
}

export function MonitoringPage() {
  const { user } = useAuth();
  const { notify } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const isViewer = user?.role === "viewer";

  const [items, setItems] = useState<BusinessSummary[]>([]);
  const [allBusinesses, setAllBusinesses] = useState<BusinessSummary[]>([]);
  const [stageFilter, setStageFilter] = useState<string>(
    () => searchParams.get("stage") || ""
  );

  useEffect(() => {
    const next = new URLSearchParams();
    if (stageFilter) next.set("stage", stageFilter);
    setSearchParams(next, { replace: true });
  }, [stageFilter]);
  const [loading, setLoading] = useState(true);
  const [auditingId, setAuditingId] = useState<string | null>(null);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [bulkBusy, setBulkBusy] = useState(false);

  // Add client to monitoring state
  const [selectedBizId, setSelectedBizId] = useState("");
  const [newStage, setNewStage] = useState<"working" | "selected_future">("working");
  const [newMonitoredAt, setNewMonitoredAt] = useState(() => toLocalDatetimeValue());
  const [savingAdd, setSavingAdd] = useState(false);

  // Inline date/time edit state
  const [editingTimeId, setEditingTimeId] = useState<string | null>(null);
  const [editingTimeValue, setEditingTimeValue] = useState("");

  const loadMonitored = async () => {
    setLoading(true);
    try {
      const [monRes, allRes] = await Promise.all([
        api.get<PaginatedBusinesses>("/businesses", {
          params: {
            monitored_only: true,
            monitoring_stage: stageFilter || undefined,
            sort_by: "monitored_at",
            sort_dir: "desc",
            page: 1,
            page_size: 100,
          },
        }),
        api.get<PaginatedBusinesses>("/businesses", {
          params: {
            sort_by: "last_audited_at",
            sort_dir: "desc",
            page: 1,
            page_size: 100,
          },
        }),
      ]);
      setItems(monRes.data.items);
      setAllBusinesses(allRes.data.items);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadMonitored();
  }, [stageFilter]);

  const handleAddMonitoring = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedBizId) {
      notify("Select a business to add to monitoring.", "error");
      return;
    }
    setSavingAdd(true);
    try {
      await api.patch(`/businesses/${selectedBizId}`, {
        is_monitored: true,
        monitoring_stage: newStage,
        monitored_at: newMonitoredAt ? new Date(newMonitoredAt).toISOString() : undefined,
      });
      notify("Client added to monitoring schedule", "success");
      setSelectedBizId("");
      setNewMonitoredAt(toLocalDatetimeValue());
      await loadMonitored();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setSavingAdd(false);
    }
  };

  const handleStageChange = async (businessId: string, stage: string) => {
    try {
      await api.patch(`/businesses/${businessId}`, { monitoring_stage: stage });
      notify(
        stage === "none" ? "Removed from monitoring" : "Monitoring status updated",
        "success"
      );
      await loadMonitored();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const handleSaveTime = async (businessId: string) => {
    if (!editingTimeValue) return;
    try {
      await api.patch(`/businesses/${businessId}`, {
        monitored_at: new Date(editingTimeValue).toISOString(),
      });
      notify("Monitoring date & time updated", "success");
      setEditingTimeId(null);
      await loadMonitored();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const handleReaudit = async (businessId: string) => {
    setAuditingId(businessId);
    try {
      await api.post(`/audits/${businessId}/run`);
      notify("Re-audit completed & history updated", "success");
      await loadMonitored();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setAuditingId(null);
    }
  };

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const handleRemoveSelectedFromMonitoring = async () => {
    if (selectedIds.length === 0) return;
    setBulkBusy(true);
    try {
      await Promise.all(
        selectedIds.map((id) => api.patch(`/businesses/${id}`, { monitoring_stage: "none" }))
      );
      notify(`Removed ${selectedIds.length} client(s) from monitoring`, "success");
      setSelectedIds([]);
      await loadMonitored();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setBulkBusy(false);
    }
  };

  const handleDeleteSelected = async () => {
    if (selectedIds.length === 0) return;
    if (!window.confirm(`Delete ${selectedIds.length} selected client record(s) permanently?`)) {
      return;
    }
    setBulkBusy(true);
    try {
      const res = await api.post<{ deleted_count: number }>("/businesses/bulk-delete", {
        business_ids: selectedIds,
      });
      notify(`Deleted ${res.data.deleted_count} business record(s)`, "success");
      setSelectedIds([]);
      await loadMonitored();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setBulkBusy(false);
    }
  };

  const availableToAdd = allBusinesses.filter((b) => !b.is_monitored);

  return (
    <div className="space-y-6">
      {(user?.role === "admin" || user?.role === "root_admin" || user?.role === "manager" || user?.is_root_admin) && (
        <EmployeeLeadMonitoringCard />
      )}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-start gap-3">
          <BackButton fallbackPath="/dashboard" className="mt-1" />
          <div>
            <h1 className="text-2xl font-bold text-slate-900">Client &amp; Project Monitoring</h1>
            <p className="text-sm text-slate-500">
              Track clients you are currently working on or selected for future work, with exact monitoring date &amp; time.
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {selectedIds.length > 0 && !isViewer && (
            <>
              <Button size="sm" variant="outline" loading={bulkBusy} onClick={handleRemoveSelectedFromMonitoring}>
                Remove Selected ({selectedIds.length})
              </Button>
              <Button size="sm" variant="danger" loading={bulkBusy} onClick={handleDeleteSelected}>
                <Trash2 className="h-3.5 w-3.5" /> Delete Selected ({selectedIds.length})
              </Button>
            </>
          )}
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              setSelectedIds([]);
              setStageFilter("");
            }}
          >
            <X className="h-3.5 w-3.5" /> Clear {selectedIds.length > 0 ? "Selection / Filter" : "Filter"}
          </Button>
          <Button variant="outline" size="sm" onClick={loadMonitored}>
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </Button>
        </div>
      </div>

      {!isViewer && (
        <Card className="p-5">
          <div className="flex items-center gap-2 mb-3">
            <Plus className="h-4 w-4 text-blue-600" />
            <h2 className="text-sm font-semibold text-slate-900">
              Select Client for Active or Future Monitoring
            </h2>
          </div>
          <form onSubmit={handleAddMonitoring} className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3 items-end">
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">
                Business / Client
              </label>
              <select
                value={selectedBizId}
                onChange={(e) => setSelectedBizId(e.target.value)}
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                <option value="">-- Select business --</option>
                {availableToAdd.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name} {b.city ? `(${b.city})` : ""}{" "}
                    {b.last_audited_at ? "• Audited" : ""}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">
                Work Stage
              </label>
              <select
                value={newStage}
                onChange={(e) => setNewStage(e.target.value as "working" | "selected_future")}
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                <option value="working">Currently Working</option>
                <option value="selected_future">Selected for Future Work</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">
                Monitoring Date &amp; Time
              </label>
              <input
                type="datetime-local"
                value={newMonitoredAt}
                onChange={(e) => setNewMonitoredAt(e.target.value)}
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              />
            </div>
            <Button type="submit" loading={savingAdd}>
              <CalendarClock className="h-4 w-4" /> Add to Monitoring
            </Button>
          </form>
        </Card>
      )}

      {/* Filter Tabs */}
      <div className="flex flex-wrap gap-2">
        {[
          { key: "", label: "All Monitored Clients" },
          { key: "working", label: "Currently Working" },
          { key: "selected_future", label: "Selected for Future Work" },
        ].map((tab) => (
          <button
            key={tab.key || "all"}
            type="button"
            onClick={() => setStageFilter(tab.key)}
            className={`rounded-lg px-3.5 py-2 text-xs font-semibold transition-colors border ${
              stageFilter === tab.key
                ? "bg-blue-600 text-white border-blue-600"
                : "bg-white text-slate-700 border-slate-300 hover:bg-slate-50"
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {loading ? (
        <PageSpinner label="Loading monitored clients..." />
      ) : items.length === 0 ? (
        <EmptyState
          title="No clients in monitoring yet"
          description="Select an audited business above (or from the Website Audits page) to mark it as Currently Working or Selected for Future Work."
          action={
            <Link
              to="/audit"
              className="inline-flex items-center rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700"
            >
              Go to Website Audits
            </Link>
          }
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-600">
                <tr>
                  <th className="py-3 px-4">
                    <input
                      type="checkbox"
                      aria-label="Select all monitored clients"
                      checked={items.length > 0 && selectedIds.length === items.length}
                      onChange={(e) =>
                        setSelectedIds(e.target.checked ? items.map((i) => i.id) : [])
                      }
                    />
                  </th>
                  <th className="py-3 px-4">Client &amp; Website</th>
                  <th className="py-3 px-4">Work Status</th>
                  <th className="py-3 px-4">Monitoring Date &amp; Time</th>
                  <th className="py-3 px-4">Last Audit &amp; Scores</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {items.map((b) => (
                  <tr key={b.id} className="hover:bg-slate-50/70">
                    <td className="py-3 px-4">
                      <input
                        type="checkbox"
                        aria-label={`Select ${b.name}`}
                        checked={selectedIds.includes(b.id)}
                        onChange={() => toggleSelect(b.id)}
                      />
                    </td>
                    <td className="py-3 px-4 max-w-[260px]">
                      <Link
                        to={`/businesses/${b.id}`}
                        className="font-semibold text-slate-900 hover:text-blue-600"
                      >
                        {b.name}
                      </Link>
                      <div className="text-xs text-slate-500">
                        {b.category}
                        {b.city ? ` • ${b.city}` : ""}
                      </div>
                      <div className="text-[11px] text-slate-500 mt-0.5 truncate">
                        {formatPhoneForCountry(b.primary_phone, b.country) || b.primary_email || "No phone/email"}
                      </div>
                      {b.website_url && (
                        <div className="text-[11px] text-blue-600 truncate mt-0.5">
                          {b.website_url}
                        </div>
                      )}
                    </td>
                    <td className="py-3 px-4">
                      {!isViewer ? (
                        <select
                          value={b.monitoring_stage || "working"}
                          onChange={(e) => handleStageChange(b.id, e.target.value)}
                          className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium"
                        >
                          <option value="working">Currently Working</option>
                          <option value="selected_future">Selected for Future</option>
                        </select>
                      ) : (
                        <Badge tone={b.monitoring_stage === "working" ? "success" : "info"}>
                          {b.monitoring_stage === "working"
                            ? "Currently Working"
                            : "Selected for Future"}
                        </Badge>
                      )}
                    </td>
                    <td className="py-3 px-4 text-xs text-slate-700">
                      {editingTimeId === b.id ? (
                        <div className="flex items-center gap-1.5">
                          <input
                            type="datetime-local"
                            value={editingTimeValue}
                            onChange={(e) => setEditingTimeValue(e.target.value)}
                            className="rounded border border-slate-300 px-2 py-1 text-xs"
                          />
                          <Button size="sm" onClick={() => handleSaveTime(b.id)}>
                            Save
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => setEditingTimeId(null)}
                          >
                            Cancel
                          </Button>
                        </div>
                      ) : (
                        <div className="space-y-1">
                          <div className="font-medium text-slate-900">
                            {b.monitored_at
                              ? new Date(b.monitored_at).toLocaleString()
                              : "Not set"}
                          </div>
                          {!isViewer && (
                            <button
                              type="button"
                              onClick={() => {
                                setEditingTimeId(b.id);
                                setEditingTimeValue(toLocalDatetimeValue(b.monitored_at));
                              }}
                              className="text-[11px] text-blue-600 hover:underline"
                            >
                              Change Date / Time
                            </button>
                          )}
                        </div>
                      )}
                    </td>
                    <td className="py-3 px-4">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge tone={classificationTone(b.website_classification)}>
                          {b.website_classification}
                        </Badge>
                        <ScorePill score={b.technical_health_score} label="Tech" />
                        <ScorePill score={b.opportunity_score} label="Opp" />
                      </div>
                      <div className="text-[11px] text-slate-500 mt-1">
                        {b.last_audited_at
                          ? `Last Audit: ${new Date(b.last_audited_at).toLocaleString()}`
                          : "Not audited yet"}
                      </div>
                    </td>
                    <td className="py-3 px-4 text-right space-x-2 whitespace-nowrap">
                      {!isViewer && (
                        <>
                          <Button
                            size="sm"
                            variant="outline"
                            loading={auditingId === b.id}
                            onClick={() => handleReaudit(b.id)}
                          >
                            <Play className="h-3 w-3" /> Re-audit
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => handleStageChange(b.id, "none")}
                          >
                            <Trash2 className="h-3 w-3" /> Remove
                          </Button>
                        </>
                      )}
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
        </Card>
      )}
    </div>
  );
}
