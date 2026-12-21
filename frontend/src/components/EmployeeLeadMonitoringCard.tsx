import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Search, Users } from "lucide-react";
import { api } from "@/services/api";

interface MonitoredEmployee {
  user_id: string;
  name: string;
  email: string;
  employee_id: string;
  role: string;
}

interface EmployeeLeadItem {
  business_id: string;
  business_name: string;
  city?: string;
  category?: string;
  is_saved: boolean;
  lead_status: string;
  discovered_at?: string;
}

export const EmployeeLeadMonitoringCard: React.FC = () => {
  const [empSearch, setEmpSearch] = useState("");
  const [employees, setEmployees] = useState<MonitoredEmployee[]>([]);
  const [selectedEmpId, setSelectedEmpId] = useState("");
  const [savedFilter, setSavedFilter] = useState<"all" | "saved" | "unsaved">("all");
  const [statusFilter, setStatusFilter] = useState("");
  const [summary, setSummary] = useState({
    discovered: 0,
    saved: 0,
    assigned: 0,
    converted: 0,
    pending: 0,
  });
  const [leads, setLeads] = useState<EmployeeLeadItem[]>([]);

  useEffect(() => {
    api
      .get("/leads/monitoring/employees", { params: { search: empSearch || undefined } })
      .then((r) => {
        const list = r.data || [];
        setEmployees(list);
        if (!selectedEmpId && list.length > 0) {
          setSelectedEmpId(list[0].user_id);
        }
      })
      .catch(() => {});
  }, [empSearch]);

  useEffect(() => {
    if (!selectedEmpId) return;
    api
      .get(`/leads/monitoring/employee/${selectedEmpId}`, {
        params: {
          saved_filter: savedFilter,
          status_filter: statusFilter || undefined,
        },
      })
      .then((r) => {
        setSummary(
          r.data.summary || { discovered: 0, saved: 0, assigned: 0, converted: 0, pending: 0 }
        );
        setLeads(r.data.items || []);
      })
      .catch(() => {});
  }, [selectedEmpId, savedFilter, statusFilter]);

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Users className="h-5 w-5 text-orange-600" />
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              Employee-Wise Lead Monitoring
            </h2>
            <p className="text-xs text-slate-500">
              Search by employee name or 10-character Employee ID to inspect their leads.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
            <input
              type="text"
              value={empSearch}
              onChange={(e) => setEmpSearch(e.target.value)}
              placeholder="Search name or ID..."
              className="rounded-lg border border-slate-300 pl-8 pr-3 py-1.5 text-sm"
            />
          </div>
          <select
            value={selectedEmpId}
            onChange={(e) => setSelectedEmpId(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
          >
            {employees.map((e) => (
              <option key={e.user_id} value={e.user_id}>
                {e.name} {e.employee_id ? `(${e.employee_id})` : ""} — {e.role}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        <div className="rounded-xl border border-slate-100 bg-slate-50 p-3">
          <div className="text-xs text-slate-500">Discovered</div>
          <div className="text-xl font-bold text-slate-900">{summary.discovered}</div>
        </div>
        <div className="rounded-xl border border-slate-100 bg-slate-50 p-3">
          <div className="text-xs text-slate-500">Saved</div>
          <div className="text-xl font-bold text-emerald-600">{summary.saved}</div>
        </div>
        <div className="rounded-xl border border-slate-100 bg-slate-50 p-3">
          <div className="text-xs text-slate-500">Assigned</div>
          <div className="text-xl font-bold text-slate-900">{summary.assigned}</div>
        </div>
        <div className="rounded-xl border border-slate-100 bg-slate-50 p-3">
          <div className="text-xs text-slate-500">Converted</div>
          <div className="text-xl font-bold text-blue-600">{summary.converted}</div>
        </div>
        <div className="rounded-xl border border-slate-100 bg-slate-50 p-3">
          <div className="text-xs text-slate-500">Pending</div>
          <div className="text-xl font-bold text-orange-600">{summary.pending}</div>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <select
          value={savedFilter}
          onChange={(e) => setSavedFilter(e.target.value as "all" | "saved" | "unsaved")}
          className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
        >
          <option value="all">All Leads</option>
          <option value="saved">Saved Leads Only</option>
          <option value="unsaved">Unsaved Leads Only</option>
        </select>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
        >
          <option value="">All Statuses</option>
          <option value="New Lead">New Lead</option>
          <option value="Contact Attempted">Contact Attempted</option>
          <option value="Client Reached">Client Reached</option>
          <option value="Interested">Interested</option>
          <option value="Follow-Up Required">Follow-Up Required</option>
          <option value="Converted">Converted</option>
          <option value="Not Interested">Not Interested</option>
        </select>
      </div>

      <div className="overflow-x-auto">
        <table className="min-w-full divide-y divide-slate-200 text-xs">
          <thead className="bg-slate-50 text-left font-semibold uppercase text-slate-500">
            <tr>
              <th className="px-3 py-2">Business</th>
              <th className="px-3 py-2">City / Category</th>
              <th className="px-3 py-2">Saved</th>
              <th className="px-3 py-2">Lead Status</th>
              <th className="px-3 py-2">Discovered</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {leads.length === 0 ? (
              <tr>
                <td colSpan={5} className="px-3 py-6 text-center text-slate-500">
                  No leads match the selected filters.
                </td>
              </tr>
            ) : (
              leads.map((l) => (
                <tr key={l.business_id} className="hover:bg-slate-50">
                  <td className="px-3 py-2 font-medium">
                    <Link to={`/businesses/${l.business_id}`} className="text-orange-600 hover:underline">
                      {l.business_name}
                    </Link>
                  </td>
                  <td className="px-3 py-2 text-slate-600">
                    {l.city || "—"} · {l.category || "—"}
                  </td>
                  <td className="px-3 py-2">
                    <span className={l.is_saved ? "text-emerald-700 font-medium" : "text-slate-400"}>
                      {l.is_saved ? "Saved" : "Unsaved"}
                    </span>
                  </td>
                  <td className="px-3 py-2 text-slate-700">{l.lead_status}</td>
                  <td className="px-3 py-2 text-slate-500">
                    {l.discovered_at ? new Date(l.discovered_at).toLocaleDateString() : "—"}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};
