import React, { useEffect, useState } from "react";
import { Calendar, CheckCircle2, Clock, List, RefreshCw } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "@/services/api";

interface FollowupItem {
  id: string;
  business_id: string;
  business_name: string;
  assigned_to_user_id: string;
  assigned_to_name: string;
  scheduled_at: string;
  next_action: string;
  notes?: string;
  status: string;
  bucket: string;
  completed_at?: string;
  completion_result?: string;
}

interface LeadAnalytics {
  total_owned_leads: number;
  total_assigned_leads: number;
  clients_contacted: number;
  successful_connections: number;
  interested_clients: number;
  pending_followups: number;
  overdue_followups: number;
  converted_leads: number;
  not_interested_leads: number;
  employee_breakdown?: {
    user_id: string;
    name: string;
    owned_leads: number;
    clients_contacted: number;
    successful_connections: number;
    pending_followups: number;
    converted_leads: number;
  }[];
}

export const FollowUpsPage: React.FC = () => {
  const [bucket, setBucket] = useState<"today" | "upcoming" | "overdue" | "completed">("today");
  const [viewMode, setViewMode] = useState<"table" | "calendar">("table");
  const [items, setItems] = useState<FollowupItem[]>([]);
  const [counts, setCounts] = useState({ today: 0, upcoming: 0, overdue: 0, completed: 0 });
  const [analytics, setAnalytics] = useState<LeadAnalytics | null>(null);
  const [loading, setLoading] = useState(true);

  const loadData = async () => {
    setLoading(true);
    try {
      const [fuRes, anRes] = await Promise.all([
        api.get(`/leads/followups?bucket=${bucket}`),
        api.get("/leads/analytics"),
      ]);
      setItems(fuRes.data.items || []);
      setCounts(fuRes.data.counts || { today: 0, upcoming: 0, overdue: 0, completed: 0 });
      setAnalytics(anRes.data);
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [bucket]);

  const handleComplete = async (id: string) => {
    const result = window.prompt("Enter completion result / outcome:", "Completed successfully");
    if (result === null) return;
    await api.patch(`/leads/followups/${id}`, {
      action: "complete",
      completion_result: result || "Completed",
    });
    loadData();
  };

  const handleReschedule = async (id: string) => {
    const nextDt = window.prompt("Enter new date/time (YYYY-MM-DDTHH:MM):", "");
    if (!nextDt) return;
    await api.patch(`/leads/followups/${id}`, {
      action: "reschedule",
      scheduled_at: new Date(nextDt).toISOString(),
    });
    loadData();
  };

  const groupedByDate = items.reduce<Record<string, FollowupItem[]>>((acc, item) => {
    const d = new Date(item.scheduled_at).toLocaleDateString();
    acc[d] = acc[d] || [];
    acc[d].push(item);
    return acc;
  }, {});

  return (
    <div className="space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Follow-Up Management</h1>
          <p className="text-sm text-slate-500">
            Track client follow-ups, overdue reminders, and lead conversion progress.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setViewMode("table")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium ${
              viewMode === "table"
                ? "bg-slate-900 text-white"
                : "border border-slate-300 bg-white text-slate-700"
            }`}
          >
            <List className="h-4 w-4" /> Table
          </button>
          <button
            type="button"
            onClick={() => setViewMode("calendar")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium ${
              viewMode === "calendar"
                ? "bg-slate-900 text-white"
                : "border border-slate-300 bg-white text-slate-700"
            }`}
          >
            <Calendar className="h-4 w-4" /> Calendar
          </button>
          <button
            type="button"
            onClick={loadData}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-4 w-4" /> Refresh
          </button>
        </div>
      </div>

      {analytics && (
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5">
          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="text-xs text-slate-500">Owned Leads</div>
            <div className="mt-1 text-2xl font-bold text-slate-900">{analytics.total_owned_leads}</div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="text-xs text-slate-500">Clients Contacted</div>
            <div className="mt-1 text-2xl font-bold text-slate-900">{analytics.clients_contacted}</div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="text-xs text-slate-500">Interested Clients</div>
            <div className="mt-1 text-2xl font-bold text-emerald-600">{analytics.interested_clients}</div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="text-xs text-slate-500">Pending Follow-Ups</div>
            <div className="mt-1 text-2xl font-bold text-orange-600">{analytics.pending_followups}</div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="text-xs text-slate-500">Overdue Follow-Ups</div>
            <div className="mt-1 text-2xl font-bold text-red-600">{analytics.overdue_followups}</div>
          </div>
        </div>
      )}

      {analytics?.employee_breakdown && analytics.employee_breakdown.length > 0 && (
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <h2 className="mb-3 text-sm font-semibold text-slate-900">Employee Work Breakdown</h2>
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-xs">
              <thead className="bg-slate-50 text-left font-semibold uppercase text-slate-500">
                <tr>
                  <th className="px-3 py-2">Employee</th>
                  <th className="px-3 py-2">Owned Leads</th>
                  <th className="px-3 py-2">Contacted</th>
                  <th className="px-3 py-2">Connected</th>
                  <th className="px-3 py-2">Pending Follow-Ups</th>
                  <th className="px-3 py-2">Converted</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {analytics.employee_breakdown.map((emp) => (
                  <tr key={emp.user_id}>
                    <td className="px-3 py-2 font-medium text-slate-900">{emp.name}</td>
                    <td className="px-3 py-2 text-slate-700">{emp.owned_leads}</td>
                    <td className="px-3 py-2 text-slate-700">{emp.clients_contacted}</td>
                    <td className="px-3 py-2 text-emerald-700">{emp.successful_connections}</td>
                    <td className="px-3 py-2 text-orange-700">{emp.pending_followups}</td>
                    <td className="px-3 py-2 font-semibold text-slate-900">{emp.converted_leads}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-3">
        {(
          [
            ["today", "Today's Follow-Ups", counts.today],
            ["upcoming", "Upcoming Follow-Ups", counts.upcoming],
            ["overdue", "Overdue Follow-Ups", counts.overdue],
            ["completed", "Completed Follow-Ups", counts.completed],
          ] as const
        ).map(([key, label, count]) => (
          <button
            key={key}
            type="button"
            onClick={() => setBucket(key)}
            className={`rounded-lg px-4 py-2 text-sm font-medium transition ${
              bucket === key
                ? "bg-orange-600 text-white"
                : "bg-slate-100 text-slate-700 hover:bg-slate-200"
            }`}
          >
            {label} ({count})
          </button>
        ))}
      </div>

      {loading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          Loading follow-ups...
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          No follow-ups in this section.
        </div>
      ) : viewMode === "table" ? (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Business</th>
                <th className="px-4 py-3">Responsible</th>
                <th className="px-4 py-3">Scheduled</th>
                <th className="px-4 py-3">Next Action</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {items.map((item) => (
                <tr key={item.id} className="hover:bg-slate-50">
                  <td className="px-4 py-3 font-medium text-slate-900">
                    <Link to={`/businesses/${item.business_id}`} className="text-orange-600 hover:underline">
                      {item.business_name}
                    </Link>
                  </td>
                  <td className="px-4 py-3 text-slate-700">{item.assigned_to_name}</td>
                  <td className="px-4 py-3 text-slate-700">
                    {new Date(item.scheduled_at).toLocaleString()}
                  </td>
                  <td className="px-4 py-3 text-slate-700">{item.next_action}</td>
                  <td className="px-4 py-3">
                    <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
                      {item.status}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-right space-x-2">
                    {item.status === "Pending" && (
                      <>
                        <button
                          type="button"
                          onClick={() => handleComplete(item.id)}
                          className="inline-flex items-center gap-1 rounded-md bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-700 hover:bg-emerald-100"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" /> Complete
                        </button>
                        <button
                          type="button"
                          onClick={() => handleReschedule(item.id)}
                          className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-200"
                        >
                          <Clock className="h-3.5 w-3.5" /> Reschedule
                        </button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="space-y-4">
          {Object.entries(groupedByDate).map(([dateLabel, dayItems]) => (
            <div key={dateLabel} className="rounded-xl border border-slate-200 bg-white p-4">
              <h3 className="mb-3 text-sm font-semibold text-slate-900">{dateLabel}</h3>
              <div className="space-y-2">
                {dayItems.map((item) => (
                  <div
                    key={item.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-100 bg-slate-50 p-3 text-sm"
                  >
                    <div>
                      <Link to={`/businesses/${item.business_id}`} className="font-medium text-orange-600 hover:underline">
                        {item.business_name}
                      </Link>
                      <span className="ml-2 text-xs text-slate-500">
                        {new Date(item.scheduled_at).toLocaleTimeString()} · {item.next_action}
                      </span>
                    </div>
                    <span className="text-xs text-slate-600">{item.assigned_to_name}</span>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
