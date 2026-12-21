import { useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Database,
  KeyRound,
  Lock,
  RefreshCw,
  ScanLine,
  ShieldAlert,
  ShieldCheck,
  Unlock,
} from "lucide-react";
import { api, getErrorMessage } from "@/services/api";
import { useToast } from "@/hooks/useToast";
import { Badge, Button, Card } from "@/components/ui";

interface SecurityCategoryScore {
  name: string;
  score: number;
  max_score: number;
}

interface SecurityOverviewData {
  security_health: {
    overall_score: number;
    max_score: number;
    categories: SecurityCategoryScore[];
    deductions: string[];
    recommendations: string[];
  };
  kpis: {
    overall_score: number;
    active_sessions: number;
    failed_logins: number;
    suspicious_activities: number;
    mfa_enabled_accounts: number;
    unresolved_alerts: number;
    api_configured_count: number;
    api_total_count: number;
    backup_status: string;
    last_backup_at?: string | null;
    vulnerable_dependencies: number;
    last_security_scan_at?: string | null;
  };
  emergency_lockdown: boolean;
  lockdown_reason?: string | null;
}

type SecurityTab =
  | "overview"
  | "logins"
  | "sessions"
  | "alerts"
  | "infra"
  | "audit";

export function SecurityAnalysisSection({ isRootAdmin }: { isRootAdmin: boolean }) {
  const { notify } = useToast();
  const [tab, setTab] = useState<SecurityTab>("overview");
  const [loading, setLoading] = useState(true);

  const [overview, setOverview] = useState<SecurityOverviewData | null>(null);
  const [loginRows, setLoginRows] = useState<any[]>([]);
  const [loginSearch, setLoginSearch] = useState("");
  const [loginStatusFilter, setLoginStatusFilter] = useState("");
  const [sessions, setSessions] = useState<any[]>([]);
  const [suspicious, setSuspicious] = useState<any[]>([]);
  const [alerts, setAlerts] = useState<any[]>([]);
  const [alertNoteDraft, setAlertNoteDraft] = useState<Record<string, string>>({});
  const [apiHealth, setApiHealth] = useState<{ integrations: any[]; recent_logs: any[] }>({
    integrations: [],
    recent_logs: [],
  });
  const [backups, setBackups] = useState<any[]>([]);
  const [vulns, setVulns] = useState<{ scans: any[]; findings: any[] }>({
    scans: [],
    findings: [],
  });
  const [auditLogs, setAuditLogs] = useState<any[]>([]);
  const [lockdownReason, setLockdownReason] = useState("");
  const [busyAction, setBusyAction] = useState(false);

  const loadAll = async () => {
    setLoading(true);
    try {
      const [ov, lh, sess, susp, al, ah, bk, vn, au] = await Promise.all([
        api.get<SecurityOverviewData>("/admin/security/overview"),
        api.get<any[]>("/admin/security/login-history", {
          params: {
            ...(loginSearch.trim() ? { employee: loginSearch.trim() } : {}),
            ...(loginStatusFilter ? { status_filter: loginStatusFilter } : {}),
          },
        }),
        api.get<any[]>("/admin/security/sessions"),
        api.get<any[]>("/admin/security/suspicious-activity"),
        api.get<any[]>("/admin/security/alerts"),
        api.get<{ integrations: any[]; recent_logs: any[] }>("/admin/security/api-health"),
        api.get<{ backups: any[] }>("/admin/security/database-backups"),
        api.get<{ scans: any[]; findings: any[] }>("/admin/security/vulnerabilities"),
        api.get<any[]>("/admin/security/audit-logs"),
      ]);
      setOverview(ov.data);
      setLoginRows(lh.data || []);
      setSessions(sess.data || []);
      setSuspicious(susp.data || []);
      setAlerts(al.data || []);
      setApiHealth(ah.data || { integrations: [], recent_logs: [] });
      setBackups(bk.data?.backups || []);
      setVulns(vn.data || { scans: [], findings: [] });
      setAuditLogs(au.data || []);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadAll();
  }, [loginStatusFilter]);

  const revokeSession = async (sessionId: string) => {
    try {
      await api.post(`/admin/security/sessions/${sessionId}/revoke`);
      notify("Session revoked on backend", "success");
      await loadAll();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const revokeAllForUser = async (userId: string) => {
    try {
      await api.post(`/admin/security/users/${userId}/revoke-sessions`);
      notify("All sessions revoked for user", "success");
      await loadAll();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const updateAlert = async (alertId: string, nextStatus: string) => {
    try {
      await api.patch(`/admin/security/alerts/${alertId}`, {
        status: nextStatus,
        investigation_notes: alertNoteDraft[alertId] || undefined,
      });
      notify(`Alert marked ${nextStatus}`, "success");
      await loadAll();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const triggerBackup = async () => {
    setBusyAction(true);
    try {
      await api.post("/admin/security/database-backups/run");
      notify("Encrypted backup created & restoration integrity verified", "success");
      await loadAll();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setBusyAction(false);
    }
  };

  const triggerScan = async () => {
    setBusyAction(true);
    try {
      await api.post("/admin/security/vulnerabilities/scan");
      notify("Application security & dependency scan completed", "success");
      await loadAll();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setBusyAction(false);
    }
  };

  const testApis = async () => {
    setBusyAction(true);
    try {
      await api.post("/admin/security/api-health/test");
      notify("API security health checks completed", "success");
      await loadAll();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setBusyAction(false);
    }
  };

  const toggleLockdown = async (activate: boolean) => {
    if (activate && lockdownReason.trim().length < 3) {
      notify("Enter a reason for activating Emergency Lockdown", "error");
      return;
    }
    setBusyAction(true);
    try {
      if (activate) {
        await api.post("/admin/security/lockdown/activate", { reason: lockdownReason.trim() });
        notify("Emergency Lockdown activated — non-Root sessions revoked", "info");
        setLockdownReason("");
      } else {
        await api.post("/admin/security/lockdown/deactivate");
        notify("Emergency Lockdown deactivated", "success");
      }
      await loadAll();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setBusyAction(false);
    }
  };

  const k = overview?.kpis;

  return (
    <Card className="p-5 space-y-5 border-slate-200">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="h-10 w-10 rounded-xl bg-orange-50 border border-orange-200 flex items-center justify-center text-orange-600 shrink-0">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-base font-bold text-slate-900">
              Security Analysis &amp; Monitoring Centre
            </h2>
            <p className="text-xs text-slate-500">
              Real-time authentication telemetry, active session control, vulnerability scanning, encrypted backups, and Root Admin lockdown
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {overview?.emergency_lockdown && (
            <Badge tone="danger">EMERGENCY LOCKDOWN ACTIVE</Badge>
          )}
          <Button size="sm" variant="outline" onClick={() => void loadAll()} loading={loading}>
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </Button>
        </div>
      </div>

      {/* Sub-navigation Tabs */}
      <div className="flex flex-wrap gap-1.5 border-b border-slate-200 pb-3">
        {[
          { id: "overview", label: "Overview & Health Score" },
          { id: "logins", label: `Login & Auth (${loginRows.length})` },
          { id: "sessions", label: `Active Sessions (${sessions.length})` },
          { id: "alerts", label: `Alerts & Threats (${alerts.length})` },
          { id: "infra", label: "API, Backups & Vulnerabilities" },
          { id: "audit", label: "Audit Logs & Lockdown" },
        ].map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id as SecurityTab)}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
              tab === t.id
                ? "bg-navy-900 text-white"
                : "bg-slate-100 text-slate-600 hover:bg-slate-200"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "overview" && overview && k && (
        <div className="space-y-5">
          <div className="grid sm:grid-cols-2 lg:grid-cols-5 gap-3">
            <div className="rounded-xl border border-orange-200 bg-orange-50/60 p-4">
              <p className="text-xs text-slate-600">Security Health Score</p>
              <p className="text-2xl font-bold text-orange-600 mt-1">
                {k.overall_score} <span className="text-sm text-slate-500">/ 100</span>
              </p>
            </div>
            <div className="rounded-xl border border-slate-200 p-4">
              <p className="text-xs text-slate-500">Active Sessions</p>
              <p className="text-2xl font-bold text-slate-900 mt-1">{k.active_sessions}</p>
            </div>
            <div className="rounded-xl border border-slate-200 p-4">
              <p className="text-xs text-slate-500">Failed Logins</p>
              <p className="text-2xl font-bold text-rose-600 mt-1">{k.failed_logins}</p>
            </div>
            <div className="rounded-xl border border-slate-200 p-4">
              <p className="text-xs text-slate-500">Suspicious Activities</p>
              <p className="text-2xl font-bold text-amber-600 mt-1">{k.suspicious_activities}</p>
            </div>
            <div className="rounded-xl border border-slate-200 p-4">
              <p className="text-xs text-slate-500">Unresolved Alerts</p>
              <p className="text-2xl font-bold text-slate-900 mt-1">{k.unresolved_alerts}</p>
            </div>
            <div className="rounded-xl border border-slate-200 p-4">
              <p className="text-xs text-slate-500">MFA Enabled Accounts</p>
              <p className="text-xl font-bold text-slate-900 mt-1">{k.mfa_enabled_accounts}</p>
            </div>
            <div className="rounded-xl border border-slate-200 p-4">
              <p className="text-xs text-slate-500">API Integrations</p>
              <p className="text-xl font-bold text-slate-900 mt-1">
                {k.api_configured_count} / {k.api_total_count}
              </p>
            </div>
            <div className="rounded-xl border border-slate-200 p-4">
              <p className="text-xs text-slate-500">Database Backup</p>
              <p className="text-base font-bold text-emerald-700 mt-1">{k.backup_status}</p>
            </div>
            <div className="rounded-xl border border-slate-200 p-4">
              <p className="text-xs text-slate-500">Open Vulnerabilities</p>
              <p className="text-xl font-bold text-slate-900 mt-1">{k.vulnerable_dependencies}</p>
            </div>
            <div className="rounded-xl border border-slate-200 p-4">
              <p className="text-xs text-slate-500">Last Security Scan</p>
              <p className="text-xs font-semibold text-slate-700 mt-1">
                {k.last_security_scan_at
                  ? new Date(k.last_security_scan_at).toLocaleString("en-IN", {
                      timeZone: "Asia/Kolkata",
                    })
                  : "Not Run Yet"}
              </p>
            </div>
          </div>

          <div className="grid lg:grid-cols-2 gap-4">
            <div className="rounded-xl border border-slate-200 p-4 space-y-3">
              <h3 className="text-sm font-semibold text-slate-900">
                Weighted Security Score Breakdown
              </h3>
              {overview.security_health.categories.map((c) => (
                <div key={c.name} className="space-y-1">
                  <div className="flex justify-between text-xs">
                    <span className="font-medium text-slate-700">{c.name}</span>
                    <span className="font-semibold text-slate-900">
                      {c.score} / {c.max_score}
                    </span>
                  </div>
                  <div className="h-2 rounded-full bg-slate-100 overflow-hidden">
                    <div
                      className="h-full bg-orange-500"
                      style={{ width: `${(c.score / Math.max(1, c.max_score)) * 100}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>

            <div className="rounded-xl border border-slate-200 p-4 space-y-3">
              <h3 className="text-sm font-semibold text-slate-900">
                Deductions &amp; Recommended Improvements
              </h3>
              {overview.security_health.deductions.length === 0 ? (
                <p className="text-xs text-emerald-700">All monitored controls are active (100/100).</p>
              ) : (
                <ul className="list-disc pl-4 space-y-1 text-xs text-rose-700">
                  {overview.security_health.deductions.map((d, i) => (
                    <li key={i}>{d}</li>
                  ))}
                </ul>
              )}
              {overview.security_health.recommendations.length > 0 && (
                <div className="pt-2 border-t border-slate-100">
                  <p className="text-xs font-semibold text-slate-700 mb-1">Recommended Actions:</p>
                  <ul className="list-disc pl-4 space-y-1 text-xs text-slate-600">
                    {overview.security_health.recommendations.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {tab === "logins" && (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-2">
            <input
              type="text"
              value={loginSearch}
              onChange={(e) => setLoginSearch(e.target.value)}
              placeholder="Filter by employee name or email..."
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs w-64"
            />
            <select
              value={loginStatusFilter}
              onChange={(e) => setLoginStatusFilter(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
            >
              <option value="">All Status</option>
              <option value="SUCCESS">SUCCESS</option>
              <option value="FAILED">FAILED</option>
            </select>
            <Button size="sm" variant="outline" onClick={() => void loadAll()}>
              Apply Filter
            </Button>
          </div>
          <div className="overflow-x-auto max-h-96">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-slate-500">
                <tr>
                  <th className="py-2 pr-3">User</th>
                  <th className="py-2 pr-3">Event &amp; Status</th>
                  <th className="py-2 pr-3">IP &amp; Device / Browser</th>
                  <th className="py-2 pr-3">Timezone &amp; MFA</th>
                  <th className="py-2">Time (IST)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {loginRows.map((r) => (
                  <tr key={r.id}>
                    <td className="py-2 pr-3">
                      <div className="font-medium text-slate-900">{r.user_name}</div>
                      <div className="text-[11px] text-slate-400">{r.user_email}</div>
                    </td>
                    <td className="py-2 pr-3">
                      <Badge tone={r.status === "SUCCESS" ? "success" : "danger"}>
                        {r.event_type} ({r.status})
                      </Badge>
                      {r.failure_reason && (
                        <div className="text-[11px] text-rose-600 mt-0.5">{r.failure_reason}</div>
                      )}
                    </td>
                    <td className="py-2 pr-3 text-slate-600">
                      <div>{r.ip_address || "—"}</div>
                      <div className="text-[11px] text-slate-400">
                        {r.device_info} • {r.browser_info}
                      </div>
                    </td>
                    <td className="py-2 pr-3 text-slate-600">
                      <div>{r.login_timezone}</div>
                      <div className="text-[11px] text-slate-400">
                        MFA: {r.mfa_verified ? "Verified" : "No"}
                      </div>
                    </td>
                    <td className="py-2 text-slate-500 whitespace-nowrap">
                      {r.created_at
                        ? new Date(r.created_at).toLocaleString("en-IN", {
                            timeZone: "Asia/Kolkata",
                          })
                        : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "sessions" && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 text-slate-500">
              <tr>
                <th className="py-2 pr-3">User &amp; Role</th>
                <th className="py-2 pr-3">Device / Browser</th>
                <th className="py-2 pr-3">IP Address</th>
                <th className="py-2 pr-3">Last Activity (IST)</th>
                <th className="py-2 pr-3">Expires (IST)</th>
                <th className="py-2 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {sessions.map((s) => (
                <tr key={s.id}>
                  <td className="py-2.5 pr-3">
                    <div className="font-semibold text-slate-900">{s.user_name}</div>
                    <div className="text-[11px] text-slate-400">{s.user_role}</div>
                  </td>
                  <td className="py-2.5 pr-3 text-slate-600">
                    {s.device_info} • {s.browser_info}
                  </td>
                  <td className="py-2.5 pr-3 text-slate-600">{s.ip_address || "—"}</td>
                  <td className="py-2.5 pr-3 text-slate-500">
                    {new Date(s.last_activity_at).toLocaleString("en-IN", {
                      timeZone: "Asia/Kolkata",
                    })}
                  </td>
                  <td className="py-2.5 pr-3 text-slate-500">
                    {new Date(s.expires_at).toLocaleString("en-IN", {
                      timeZone: "Asia/Kolkata",
                    })}
                  </td>
                  <td className="py-2.5 text-right space-x-1">
                    <Button size="sm" variant="outline" onClick={() => revokeSession(s.id)}>
                      Revoke
                    </Button>
                    <Button size="sm" variant="danger" onClick={() => revokeAllForUser(s.user_id)}>
                      Revoke All
                    </Button>
                  </td>
                </tr>
              ))}
              {sessions.length === 0 && (
                <tr>
                  <td colSpan={6} className="py-6 text-center text-slate-400">
                    No active tracked sessions yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {tab === "alerts" && (
        <div className="grid lg:grid-cols-2 gap-4">
          <div className="space-y-3">
            <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-1.5">
              <AlertTriangle className="h-4 w-4 text-orange-600" /> Security Alerts ({alerts.length})
            </h3>
            {alerts.length === 0 ? (
              <p className="text-xs text-slate-400">No security alerts generated.</p>
            ) : (
              alerts.map((a) => (
                <div key={a.id} className="rounded-lg border border-slate-200 p-3 text-xs space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">{a.title}</span>
                    <div className="flex gap-1.5">
                      <Badge
                        tone={
                          a.severity === "Critical" || a.severity === "High" ? "danger" : "warning"
                        }
                      >
                        {a.severity}
                      </Badge>
                      <Badge tone={a.status === "RESOLVED" ? "success" : "info"}>{a.status}</Badge>
                    </div>
                  </div>
                  <p className="text-slate-600">{a.description}</p>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <input
                      type="text"
                      placeholder="Investigation note..."
                      value={alertNoteDraft[a.id] ?? a.investigation_notes ?? ""}
                      onChange={(e) =>
                        setAlertNoteDraft((prev) => ({ ...prev, [a.id]: e.target.value }))
                      }
                      className="flex-1 rounded border border-slate-300 px-2 py-1 text-xs"
                    />
                    <Button size="sm" variant="outline" onClick={() => updateAlert(a.id, "ACKNOWLEDGED")}>
                      Acknowledge
                    </Button>
                    <Button size="sm" onClick={() => updateAlert(a.id, "RESOLVED")}>
                      Resolve
                    </Button>
                  </div>
                </div>
              ))
            )}
          </div>

          <div className="space-y-3">
            <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-1.5">
              <Activity className="h-4 w-4 text-rose-600" /> Suspicious Activity Events (
              {suspicious.length})
            </h3>
            <div className="divide-y divide-slate-100 max-h-96 overflow-y-auto rounded-lg border border-slate-200 p-3 text-xs">
              {suspicious.length === 0 ? (
                <p className="text-slate-400">No suspicious events detected.</p>
              ) : (
                suspicious.map((ev) => (
                  <div key={ev.id} className="py-2 flex items-center justify-between gap-2">
                    <div>
                      <span className="font-mono font-semibold text-slate-800">{ev.action}</span>
                      <div className="text-[11px] text-slate-500">
                        {ev.target_resource} • IP: {ev.ip_address || "—"} • Risk: {ev.risk_score}
                      </div>
                    </div>
                    <Badge tone={ev.severity === "High" || ev.severity === "Critical" ? "danger" : "warning"}>
                      {ev.severity}
                    </Badge>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {tab === "infra" && (
        <div className="space-y-5">
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="outline" loading={busyAction} onClick={testApis}>
              <KeyRound className="h-3.5 w-3.5" /> Test API Integrations
            </Button>
            <Button size="sm" variant="outline" loading={busyAction} onClick={triggerBackup}>
              <Database className="h-3.5 w-3.5" /> Run Encrypted Backup &amp; Restore Test
            </Button>
            <Button size="sm" loading={busyAction} onClick={triggerScan}>
              <ScanLine className="h-3.5 w-3.5" /> Run Vulnerability Scan
            </Button>
          </div>

          <div className="grid lg:grid-cols-3 gap-4">
            <div className="rounded-xl border border-slate-200 p-4 space-y-2 text-xs">
              <h3 className="font-semibold text-slate-900">API Keys &amp; Health</h3>
              {apiHealth.integrations.map((apiItem) => (
                <div key={apiItem.id} className="flex items-center justify-between py-1 border-b border-slate-100">
                  <div>
                    <div className="font-medium text-slate-800">{apiItem.name}</div>
                    <div className="font-mono text-[11px] text-slate-400">{apiItem.masked_key}</div>
                  </div>
                  <Badge tone={apiItem.status === "Connected" ? "success" : "neutral"}>
                    {apiItem.status}
                  </Badge>
                </div>
              ))}
            </div>

            <div className="rounded-xl border border-slate-200 p-4 space-y-2 text-xs">
              <h3 className="font-semibold text-slate-900">Encrypted Backups ({backups.length})</h3>
              {backups.length === 0 ? (
                <p className="text-slate-400">No backups triggered yet.</p>
              ) : (
                backups.slice(0, 6).map((b) => (
                  <div key={b.id} className="py-1.5 border-b border-slate-100 flex justify-between">
                    <div>
                      <div className="font-medium text-slate-800">{b.storage_location}</div>
                      <div className="text-[11px] text-slate-400">
                        Encrypted: {b.encrypted ? "Yes" : "No"} • Restore Tested:{" "}
                        {b.restoration_tested ? "Yes" : "No"}
                      </div>
                    </div>
                    <Badge tone={b.status === "SUCCESS" ? "success" : "danger"}>{b.status}</Badge>
                  </div>
                ))
              )}
            </div>

            <div className="rounded-xl border border-slate-200 p-4 space-y-2 text-xs">
              <h3 className="font-semibold text-slate-900">
                Vulnerability Findings ({vulns.findings.length})
              </h3>
              {vulns.findings.length === 0 ? (
                <p className="text-slate-400">No open vulnerabilities recorded.</p>
              ) : (
                vulns.findings.slice(0, 8).map((v) => (
                  <div key={v.id} className="py-1.5 border-b border-slate-100">
                    <div className="flex justify-between gap-2">
                      <span className="font-medium text-slate-800">{v.title}</span>
                      <Badge tone={v.severity === "Critical" || v.severity === "High" ? "danger" : "warning"}>
                        {v.severity}
                      </Badge>
                    </div>
                    <div className="text-[11px] text-slate-500">{v.remediation}</div>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {tab === "audit" && (
        <div className="space-y-4">
          {isRootAdmin && (
            <div className="rounded-xl border border-rose-200 bg-rose-50/70 p-4 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <ShieldAlert className="h-4 w-4 text-rose-600" />
                  <h3 className="text-sm font-semibold text-rose-900">
                    Root Admin Emergency Lockdown
                  </h3>
                </div>
                <Badge tone={overview?.emergency_lockdown ? "danger" : "success"}>
                  {overview?.emergency_lockdown ? "LOCKDOWN ACTIVE" : "Normal Operations"}
                </Badge>
              </div>
              {overview?.emergency_lockdown ? (
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span className="text-rose-800">
                    Reason: {overview.lockdown_reason || "Active"}
                  </span>
                  <Button
                    size="sm"
                    variant="secondary"
                    loading={busyAction}
                    onClick={() => toggleLockdown(false)}
                  >
                    <Unlock className="h-3.5 w-3.5" /> Deactivate Lockdown
                  </Button>
                </div>
              ) : (
                <div className="flex flex-wrap gap-2">
                  <input
                    type="text"
                    value={lockdownReason}
                    onChange={(e) => setLockdownReason(e.target.value)}
                    placeholder="Reason for emergency lockdown..."
                    className="flex-1 rounded-lg border border-rose-300 bg-white px-3 py-1.5 text-xs"
                  />
                  <Button
                    size="sm"
                    variant="danger"
                    loading={busyAction}
                    onClick={() => toggleLockdown(true)}
                  >
                    <Lock className="h-3.5 w-3.5" /> Activate Emergency Lockdown
                  </Button>
                </div>
              )}
            </div>
          )}

          <div className="overflow-x-auto max-h-80">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-slate-500">
                <tr>
                  <th className="py-2 pr-3">Time (IST)</th>
                  <th className="py-2 pr-3">Actor</th>
                  <th className="py-2 pr-3">Action</th>
                  <th className="py-2 pr-3">Target</th>
                  <th className="py-2">Reason</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {auditLogs.map((l) => (
                  <tr key={l.id}>
                    <td className="py-2 pr-3 text-slate-400 whitespace-nowrap">
                      {new Date(l.created_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })}
                    </td>
                    <td className="py-2 pr-3 font-medium">
                      {l.actor_name} ({l.actor_role})
                    </td>
                    <td className="py-2 pr-3 font-mono text-blue-700">{l.action}</td>
                    <td className="py-2 pr-3">{l.target_name || "—"}</td>
                    <td className="py-2 text-slate-500">{l.reason || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </Card>
  );
}
