import { Fragment, useEffect, useState } from "react";
import { useLocation, useSearchParams } from "react-router-dom";
import { api, getErrorMessage } from "@/services/api";
import { useAuth } from "@/hooks/useAuth";
import { useToast } from "@/hooks/useToast";
import { BackButton } from "@/components/BackButton";
import { EmployeeManagementSection } from "@/components/EmployeeManagementSection";
import { ProfileImageControls, UserAvatar } from "@/components/UserAvatar";
import { Badge, Button, Card, PageSpinner } from "@/components/ui";

interface TeamProfileRow {
  id: string;
  email: string;
  full_name: string;
  job_title?: string;
  department?: string;
  location?: string;
  role: string;
  profile_image_url?: string | null;
  can_change_profile_image?: boolean;
}

export function SettingsPage() {
  const { user, refreshUser } = useAuth();
  const { notify } = useToast();
  const [fullName, setFullName] = useState(user?.full_name || "");
  const [phone, setPhone] = useState(user?.phone || "");
  const [jobTitle, setJobTitle] = useState(user?.job_title || "");
  const [department, setDepartment] = useState(user?.department || "");
  const [location, setLocation] = useState(user?.location || "");
  const [bio, setBio] = useState(user?.bio || "");
  const [savingProfile, setSavingProfile] = useState(false);
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [changingPassword, setChangingPassword] = useState(false);
  const [weights, setWeights] = useState<Record<string, number>>({});
  const [teamProfiles, setTeamProfiles] = useState<TeamProfileRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const isAdmin = user?.role === "admin" || user?.role === "super_admin";

  useEffect(() => {
    if (user) {
      setFullName(user.full_name || "");
      setPhone(user.phone || "");
      setJobTitle(user.job_title || "");
      setDepartment(user.department || "");
      setLocation(user.location || "");
      setBio(user.bio || "");
    }
  }, [user]);

  const loadTeamProfiles = async () => {
    try {
      const res = await api.get<TeamProfileRow[]>("/users/team-profiles");
      setTeamProfiles(res.data || []);
    } catch {
      // Optional section for supervisors/admins
    }
  };

  useEffect(() => {
    const load = async () => {
      try {
        const [weightsRes] = await Promise.all([
          api.get<{ weights: Record<string, number> }>("/settings/scoring"),
          loadTeamProfiles(),
        ]);
        setWeights(weightsRes.data.weights);
      } catch (err) {
        notify(getErrorMessage(err), "error");
      } finally {
        setLoading(false);
      }
    };
    void load();
  }, []);

  const saveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingProfile(true);
    try {
      await api.patch("/auth/me", {
        full_name: fullName,
        phone,
        job_title: jobTitle,
        department,
        location,
        bio,
      });
      await refreshUser();
      notify("Profile encoded in database & reflected on website", "success");
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setSavingProfile(false);
    }
  };

  const changeOwnPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (newPassword !== confirmPassword) {
      notify("New password and confirmation do not match", "error");
      return;
    }
    setChangingPassword(true);
    try {
      const res = await api.post<{ message: string }>("/auth/change-password", {
        current_password: currentPassword,
        new_password: newPassword,
      });
      notify(res.data.message || "Password updated securely", "success");
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setChangingPassword(false);
    }
  };

  const saveWeights = async () => {
    setSaving(true);
    try {
      await api.put("/settings/scoring", { weights });
      notify("Opportunity scoring weights saved", "success");
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <PageSpinner label="Loading settings..." />;

  return (
    <div className="space-y-6">
      <div className="flex items-start gap-3">
        <BackButton fallbackPath="/dashboard" className="mt-1" />
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Profile & Settings</h1>
          <p className="text-sm text-slate-500">
            Fill your profile details (encrypted/encoded at rest in SQL, automatically decoded on the website)
          </p>
        </div>
      </div>

      <Card className="p-6 w-full">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
          <h2 className="text-sm font-semibold text-slate-900">My Profile Details</h2>
          <Badge tone={user?.is_profile_encoded_in_db ? "success" : "neutral"}>
            {user?.is_profile_encoded_in_db
              ? "Fernet Encoded in DB • Decoded in UI"
              : "Standard Profile"}
          </Badge>
        </div>

        <div className="mb-5 flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-200 bg-slate-50/70 p-4">
          <div className="flex items-center gap-4 min-w-0">
            <UserAvatar
              name={user?.full_name}
              imageUrl={user?.profile_image_url}
              size="xl"
            />
            <div className="min-w-0">
              <p className="text-base font-semibold text-slate-900 truncate">
                {user?.full_name}
              </p>
              <p className="text-xs text-slate-500 truncate">
                {user?.job_title || user?.role?.replace("_", " ")}
                {user?.department ? ` • ${user.department}` : ""}
              </p>
              <p className="text-[11px] text-slate-400 mt-0.5">
                {user?.can_change_profile_image
                  ? "PNG, JPEG, or WebP up to 2 MB"
                  : "Profile image is managed by your Administrator or higher-level Reporting Manager."}
              </p>
            </div>
          </div>
          {user?.id && user?.can_change_profile_image && (
            <ProfileImageControls
              userId={user.id}
              userName={user.full_name}
              hasImage={Boolean(user.profile_image_url)}
              onUpdated={async () => {
                await refreshUser();
                await loadTeamProfiles();
              }}
              onNotify={notify}
            />
          )}
        </div>
        <form onSubmit={saveProfile} className="grid sm:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Full Name *</label>
            <input
              required
              minLength={2}
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Enter your full name"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Phone Number</label>
            <input
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="+91-XXXXXXXXXX"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Job Title / Designation</label>
            <input
              value={jobTitle}
              onChange={(e) => setJobTitle(e.target.value)}
              placeholder="e.g. Sales Manager, Lead Auditor"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Department</label>
            <input
              value={department}
              onChange={(e) => setDepartment(e.target.value)}
              placeholder="e.g. Sales, Operations, Engineering"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="sm:col-span-2">
            <label className="block text-xs font-medium text-slate-600 mb-1">City / Location</label>
            <input
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              placeholder="e.g. Baner, Pune, India"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="sm:col-span-2">
            <label className="block text-xs font-medium text-slate-600 mb-1">Profile Bio / Notes</label>
            <textarea
              rows={3}
              value={bio}
              onChange={(e) => setBio(e.target.value)}
              placeholder="Short bio or role summary..."
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="sm:col-span-2 flex flex-wrap items-center justify-between gap-2 pt-1">
            <span className="text-xs text-slate-500">
              Email: {user?.email} • Role: {user?.role}
            </span>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => {
                  setPhone("");
                  setJobTitle("");
                  setDepartment("");
                  setLocation("");
                  setBio("");
                }}
              >
                Clear Optional Fields
              </Button>
              <Button type="submit" size="sm" loading={savingProfile}>
                Save Profile Details
              </Button>
            </div>
          </div>
        </form>
      </Card>

      {teamProfiles.some((tp) => tp.id !== user?.id && tp.can_change_profile_image) && (
        <Card className="p-6">
          <div className="mb-4">
            <h2 className="text-sm font-semibold text-slate-900">
              Team &amp; Direct Reports Profile Images
            </h2>
            <p className="text-xs text-slate-500">
              As an Administrator or higher-level Reporting Manager, you can upload or update profile images for team members under your supervision.
            </p>
          </div>
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {teamProfiles
              .filter((tp) => tp.id !== user?.id && tp.can_change_profile_image)
              .map((tp) => (
                <div
                  key={tp.id}
                  className="flex items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white p-3"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <UserAvatar name={tp.full_name} imageUrl={tp.profile_image_url} size="md" />
                    <div className="min-w-0">
                      <p className="text-xs font-semibold text-slate-900 truncate">{tp.full_name}</p>
                      <p className="text-[11px] text-slate-500 truncate">
                        {tp.job_title || tp.role.replace("_", " ")}
                      </p>
                      <p className="text-[11px] text-slate-400 truncate">{tp.email}</p>
                    </div>
                  </div>
                  <ProfileImageControls
                    userId={tp.id}
                    userName={tp.full_name}
                    hasImage={Boolean(tp.profile_image_url)}
                    compact
                    onUpdated={loadTeamProfiles}
                    onNotify={notify}
                  />
                </div>
              ))}
          </div>
        </Card>
      )}

      <Card className="p-6">
        <div className="mb-4">
          <h2 className="text-sm font-semibold text-slate-900">Change Account Password</h2>
          <p className="text-xs text-slate-500">
            Passwords are salted, hashed with bcrypt, and stored in Fernet-encoded format (enc:) decoded only at login verification.
          </p>
        </div>
        <form onSubmit={changeOwnPassword} className="grid sm:grid-cols-3 gap-3">
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Current Password</label>
            <input
              type="password"
              required
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">
              New Password (upper, lower, number, symbol)
            </label>
            <input
              type="password"
              required
              minLength={8}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="e.g. Secure@2026!"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Confirm New Password</label>
            <input
              type="password"
              required
              minLength={8}
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="sm:col-span-3 flex justify-end">
            <Button type="submit" size="sm" loading={changingPassword}>
              Update Password
            </Button>
          </div>
        </form>
      </Card>

      <Card className="p-6">
        <div className="flex items-center justify-between mb-4">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">
              Business Opportunity Score Signal Weights
            </h2>
            <p className="text-xs text-slate-500">
              Used strictly as an explainable signal sum (capped at 100), separate from Technical Website Health.
            </p>
          </div>
          {isAdmin && (
            <Button size="sm" loading={saving} onClick={saveWeights}>
              Save Weights
            </Button>
          )}
        </div>
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {Object.entries(weights).map(([key, val]) => (
            <div key={key} className="rounded-lg border border-slate-200 p-3">
              <label className="block text-xs font-medium text-slate-700 mb-1">
                {key.replace(/_/g, " ")}
              </label>
              <input
                type="number"
                min={0}
                max={100}
                disabled={!isAdmin}
                value={val}
                onChange={(e) =>
                  setWeights((prev) => ({ ...prev, [key]: Number(e.target.value) }))
                }
                className="w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm disabled:bg-slate-100"
              />
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}

interface RoleInfo {
  label: string;
  description: string;
  permissions: string[];
}

interface UsageQuotas {
  period_month: string;
  plan_name: string;
  status: string;
  limits: {
    monthly_audit_limit: number;
    monthly_discovery_limit: number;
  };
  used: {
    website_audit: number;
    discovery_search: number;
    csv_import: number;
    ai_report: number;
  };
}

interface BrandingConfig {
  organization_name: string;
  brand_name: string;
  brand_email: string;
  brand_phone: string;
  brand_footer: string;
}

interface AdminUserRow {
  id: string;
  email: string;
  full_name: string;
  phone?: string;
  job_title?: string;
  department?: string;
  location?: string;
  profile_image_url?: string | null;
  can_change_profile_image?: boolean;
  role: string;
  permissions?: string[];
  has_custom_permissions?: boolean;
  account_status?: string;
  is_root_admin?: boolean;
  admin_level?: string | null;
  reporting_manager_id?: string | null;
  reporting_manager_name?: string | null;
  mfa_enabled?: boolean;
  is_active: boolean;
  organization_name: string;
}

interface TeamLoginRow {
  id: string;
  user_id?: string | null;
  user_name?: string;
  user_email?: string | null;
  user_role?: string | null;
  action: string;
  ip_address?: string | null;
  created_at: string;
  saved_timezone?: string;
  ist_time?: string;
  login_timezone?: string;
  login_local_time?: string;
}

interface RoleChangeRow {
  id: string;
  actor_name: string;
  actor_role: string;
  target_user_id?: string | null;
  target_name?: string | null;
  action_type: string;
  previous_value?: Record<string, unknown> | null;
  new_value?: Record<string, unknown> | null;
  reason?: string | null;
  created_at: string;
}

interface SecuritySettingsState {
  require_root_mfa: boolean;
  require_login_captcha: boolean;
  session_timeout_minutes: number;
  password_min_length: number;
  retention_days: number;
}

interface AdminAuditEventRow {
  id: string;
  actor_name: string;
  actor_role: string;
  target_name?: string | null;
  action_type: string;
  reason?: string | null;
  created_at: string;
}

interface AccountStatusRow {
  id: string;
  user_id: string;
  previous_status: string;
  new_status: string;
  reason?: string | null;
  created_at: string;
}

interface LoginHistoryRow {
  id: string;
  user_id?: string | null;
  action: string;
  ip_address?: string | null;
  created_at: string;
  saved_timezone?: string;
  ist_time?: string;
  login_timezone?: string;
  login_local_time?: string;
}

export function AdminPage() {
  const { pathname } = useLocation();
  const isEmployeesRoute = pathname.startsWith("/employees");
  const isLoginManagementRoute = pathname.startsWith("/admin/login-management");
  const { user, refreshUser } = useAuth();
  const { notify } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const isAdmin = user?.role === "admin" || user?.role === "super_admin";
  const isManagerOrAdmin = isAdmin || user?.role === "manager";
  const isRootAdmin = Boolean(user?.is_root_admin);

  const [users, setUsers] = useState<AdminUserRow[]>([]);
  const [logs, setLogs] = useState<{ id: string; action: string; user_id?: string; resource_type?: string; created_at: string }[]>([]);
  const [actionFilter, setActionFilter] = useState(() => searchParams.get("action") || "");

  useEffect(() => {
    const next = new URLSearchParams();
    if (actionFilter) next.set("action", actionFilter);
    setSearchParams(next, { replace: true });
  }, [actionFilter]);
  const [health, setHealth] = useState<Record<string, unknown> | null>(null);
  const [usage, setUsage] = useState<UsageQuotas | null>(null);
  const [branding, setBranding] = useState<BrandingConfig>({
    organization_name: "",
    brand_name: "",
    brand_email: "",
    brand_phone: "",
    brand_footer: "",
  });
  const [savingBranding, setSavingBranding] = useState(false);
  const [clearingDemo, setClearingDemo] = useState(false);
  const [selectedLogIds, setSelectedLogIds] = useState<string[]>([]);
  const [deletingLogs, setDeletingLogs] = useState(false);
  const [roles, setRoles] = useState<Record<string, RoleInfo>>({});
  const [loading, setLoading] = useState(true);

  // Add new team profile state
  const [newName, setNewName] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newPhone, setNewPhone] = useState("");
  const [newRole, setNewRole] = useState("employee");
  const [newJobTitle, setNewJobTitle] = useState("");
  const [newDepartment, setNewDepartment] = useState("");
  const [newManagerId, setNewManagerId] = useState("");
  const [creating, setCreating] = useState(false);

  // Reset password modal-free inline state
  const [resetUserId, setResetUserId] = useState<string | null>(null);
  const [resetPasswordVal, setResetPasswordVal] = useState("");

  // Inline profile edit (employee info / designation / department / manager)
  const [editUserId, setEditUserId] = useState<string | null>(null);
  const [editFullName, setEditFullName] = useState("");
  const [editPhone, setEditPhone] = useState("");
  const [editJobTitle, setEditJobTitle] = useState("");
  const [editDepartment, setEditDepartment] = useState("");
  const [editLocation, setEditLocation] = useState("");
  const [editManagerId, setEditManagerId] = useState("");

  // Granular permissions & Admin team audit/login trackers
  const [permissionCatalog, setPermissionCatalog] = useState<{ key: string; label: string }[]>([]);
  const [permUserId, setPermUserId] = useState<string | null>(null);
  const [permDraft, setPermDraft] = useState<string[]>([]);
  const [savingPerms, setSavingPerms] = useState(false);
  const [teamLoginHistory, setTeamLoginHistory] = useState<TeamLoginRow[]>([]);
  const [roleChangeHistory, setRoleChangeHistory] = useState<RoleChangeRow[]>([]);

  // Root Admin governance states
  const [securityCfg, setSecurityCfg] = useState<SecuritySettingsState>({
    require_root_mfa: false,
    require_login_captcha: true,
    session_timeout_minutes: 1440,
    password_min_length: 8,
    retention_days: 365,
  });
  const [savingSecurity, setSavingSecurity] = useState(false);
  const [auditEvents, setAuditEvents] = useState<AdminAuditEventRow[]>([]);
  const [statusHistory, setStatusHistory] = useState<AccountStatusRow[]>([]);
  const [loginHistory, setLoginHistory] = useState<LoginHistoryRow[]>([]);
  const [mfaSetupSecret, setMfaSetupSecret] = useState("");
  const [mfaSetupUri, setMfaSetupUri] = useState("");
  const [mfaCodeInput, setMfaCodeInput] = useState("");
  const [transferTargetId, setTransferTargetId] = useState("");
  const [transferPassword, setTransferPassword] = useState("");
  const [transferMfaCode, setTransferMfaCode] = useState("");
  const [transferReason, setTransferReason] = useState("");
  const [apiConnections, setApiConnections] = useState<{
    id: string;
    name: string;
    env_vars: string[];
    configured: boolean;
    status: string;
    latency_ms?: number | null;
    message?: string;
    docs_url?: string;
    purpose?: string;
  }[]>([]);
  const [testingApis, setTestingApis] = useState(false);

  const loadAdmin = async (filterAction = actionFilter) => {
    setLoading(true);
    try {
      const requests: Promise<any>[] = [
        api.get("/admin/users"),
        api.get("/admin/activity", { params: { action: filterAction || undefined, limit: 50 } }),
        api.get("/auth/roles"),
        api.get("/admin/usage"),
        api.get("/admin/branding"),
      ];
      if (isAdmin) {
        requests.push(api.get("/admin/system-health"));
        requests.push(api.get("/admin/security-settings"));
        requests.push(api.get("/admin/api-connections"));
        requests.push(api.get("/admin/permissions/catalog"));
        requests.push(api.get("/admin/team-login-history", { params: { limit: 100 } }));
        requests.push(api.get("/admin/role-changes", { params: { limit: 100 } }));
      }
      if (isRootAdmin) {
        requests.push(api.get("/admin/audit-history", { params: { limit: 100 } }));
        requests.push(api.get("/admin/login-history", { params: { limit: 100 } }));
      }
      const results = await Promise.all(requests);
      setUsers(results[0].data);
      setLogs(results[1].data);
      setRoles(results[2].data);
      setUsage(results[3].data);
      setBranding(results[4].data);
      let idx = 5;
      if (isAdmin) {
        if (results[idx]) setHealth(results[idx].data);
        idx += 1;
        if (results[idx]) {
          setSecurityCfg({
            require_root_mfa: Boolean(results[idx].data.require_root_mfa),
            require_login_captcha: Boolean(results[idx].data.require_login_captcha),
            session_timeout_minutes: Number(results[idx].data.session_timeout_minutes || 1440),
            password_min_length: Number(results[idx].data.password_min_length || 8),
            retention_days: Number(results[idx].data.retention_days || 365),
          });
        }
        idx += 1;
        if (results[idx]) setApiConnections(results[idx].data || []);
        idx += 1;
        if (results[idx]) setPermissionCatalog(results[idx].data?.catalog || []);
        idx += 1;
        if (results[idx]) setTeamLoginHistory(results[idx].data || []);
        idx += 1;
        if (results[idx]) setRoleChangeHistory(results[idx].data || []);
        idx += 1;
      }
      if (isRootAdmin) {
        if (results[idx]) {
          setAuditEvents(results[idx].data.audit_events || []);
          setStatusHistory(results[idx].data.account_status_history || []);
        }
        idx += 1;
        if (results[idx]) {
          setLoginHistory(results[idx].data || []);
        }
      }
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadAdmin();
  }, [isRootAdmin]);

  const createMember = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    try {
      await api.post("/admin/users", {
        full_name: newName,
        email: newEmail,
        password: newPassword,
        role: newRole,
        phone: newPhone.trim() || undefined,
        job_title: newJobTitle.trim() || undefined,
        department: newDepartment.trim() || undefined,
        reporting_manager_id: newManagerId || undefined,
      });
      notify(`Created ${newRole} profile for ${newEmail}`, "success");
      setNewName("");
      setNewEmail("");
      setNewPassword("");
      setNewPhone("");
      setNewRole("employee");
      setNewJobTitle("");
      setNewDepartment("");
      setNewManagerId("");
      await loadAdmin();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setCreating(false);
    }
  };

  const changeRole = async (userId: string, role: string) => {
    try {
      await api.patch(`/admin/users/${userId}/role`, { role });
      notify("User profile role updated", "success");
      await loadAdmin();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const toggleBlockStatus = async (row: AdminUserRow) => {
    const isBlocked = row.account_status === "BLOCKED" || !row.is_active;
    const reason = window.prompt(
      isBlocked
        ? `Reason to unblock ${row.full_name} (optional):`
        : `Reason to block ${row.full_name} and revoke active sessions:`,
      isBlocked ? "Access restored by administrator" : "Administrative security block"
    );
    if (reason === null) return;
    try {
      await api.post(
        `/admin/users/${row.id}/${isBlocked ? "unblock" : "block"}`,
        { reason }
      );
      notify(
        isBlocked ? `${row.full_name} unblocked` : `${row.full_name} blocked and sessions revoked`,
        "success"
      );
      await loadAdmin();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const revokeSessions = async (row: AdminUserRow) => {
    try {
      await api.post(`/admin/users/${row.id}/revoke-sessions`);
      notify(`All active sessions revoked for ${row.full_name}`, "success");
      await loadAdmin();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const deleteUserAccount = async (row: AdminUserRow) => {
    if (
      !window.confirm(
        `Delete ${row.full_name} (${row.email})? Historical administrative audit records remain immutable.`
      )
    ) {
      return;
    }
    try {
      await api.delete(`/admin/users/${row.id}`);
      notify(`Removed ${row.email}`, "success");
      await loadAdmin();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const toggleActivateStatus = async (row: AdminUserRow) => {
    const isDeactivated = row.account_status === "DEACTIVATED" || !row.is_active;
    const actionWord = isDeactivated ? "activate" : "deactivate";
    const reason = window.prompt(
      isDeactivated
        ? `Reason to activate ${row.full_name} (optional):`
        : `Reason to deactivate ${row.full_name} (terminates active sessions):`,
      isDeactivated ? "Account activated by Admin" : "Account deactivated by Admin"
    );
    if (reason === null) return;
    try {
      await api.post(`/admin/users/${row.id}/${actionWord}`, { reason });
      notify(
        isDeactivated ? `${row.full_name} activated` : `${row.full_name} deactivated`,
        "success"
      );
      await loadAdmin();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const savePermissions = async (userId: string, resetToDefault = false) => {
    setSavingPerms(true);
    try {
      await api.patch(`/admin/users/${userId}/permissions`, {
        permissions: resetToDefault ? null : permDraft,
        reason: resetToDefault ? "Reset to role default permissions" : "Custom permissions updated by Admin",
      });
      notify(
        resetToDefault ? "Permissions reset to role defaults" : "User permissions updated",
        "success"
      );
      setPermUserId(null);
      await loadAdmin();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setSavingPerms(false);
    }
  };

  const saveMemberDetails = async (userId: string) => {
    try {
      await api.patch(`/admin/users/${userId}`, {
        full_name: editFullName.trim() || undefined,
        phone: editPhone.trim(),
        job_title: editJobTitle.trim(),
        department: editDepartment.trim(),
        location: editLocation.trim(),
        reporting_manager_id: editManagerId || null,
      });
      notify("Updated employee profile, designation, and reporting manager", "success");
      setEditUserId(null);
      await loadAdmin();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const saveSecuritySettings = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingSecurity(true);
    try {
      await api.put("/admin/security-settings", {
        ...securityCfg,
        reason: "Updated from Root Admin Security Console",
      });
      notify("Platform security settings updated", "success");
      await loadAdmin();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setSavingSecurity(false);
    }
  };

  const setupRootMfa = async () => {
    try {
      const res = await api.post<{ secret: string; otpauth_uri: string }>("/admin/root/mfa/setup");
      setMfaSetupSecret(res.data.secret);
      setMfaSetupUri(res.data.otpauth_uri);
      notify("TOTP secret generated — enter 6-digit code from your authenticator app to enable MFA", "info");
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const verifyRootMfa = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.post("/admin/root/mfa/verify", { code: mfaCodeInput.trim() });
      notify("Root Admin MFA enabled", "success");
      setMfaSetupSecret("");
      setMfaSetupUri("");
      setMfaCodeInput("");
      await refreshUser();
      await loadAdmin();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const transferRootOwnership = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!transferTargetId) {
      notify("Select a target active Admin account", "error");
      return;
    }
    if (!window.confirm("Transfer Root Admin ownership to the selected Admin? You will become an Additional Admin.")) {
      return;
    }
    try {
      await api.post("/admin/root/transfer", {
        target_user_id: transferTargetId,
        password: transferPassword,
        mfa_code: transferMfaCode.trim() || undefined,
        reason: transferReason.trim() || "Authorized Root Admin transfer",
      });
      notify("Root Admin ownership transferred", "success");
      setTransferTargetId("");
      setTransferPassword("");
      setTransferMfaCode("");
      setTransferReason("");
      await refreshUser();
      await loadAdmin();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const submitPasswordReset = async (userId: string) => {
    if (resetPasswordVal.length < 8) {
      notify("Password must be at least 8 characters", "error");
      return;
    }
    try {
      await api.post(`/admin/users/${userId}/reset-password`, {
        new_password: resetPasswordVal,
      });
      notify("User password updated", "success");
      setResetUserId(null);
      setResetPasswordVal("");
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const saveBranding = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingBranding(true);
    try {
      const res = await api.put<BrandingConfig>("/admin/branding", {
        brand_name: branding.brand_name,
        brand_email: branding.brand_email,
        brand_phone: branding.brand_phone,
        brand_footer: branding.brand_footer,
      });
      setBranding(res.data);
      notify("White-label report branding saved", "success");
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setSavingBranding(false);
    }
  };

  const clearDemoData = async () => {
    setClearingDemo(true);
    try {
      const res = await api.delete<{ deleted_count: number }>("/admin/demo-data");
      notify(`Removed ${res.data.deleted_count} demo sample record(s)`, "success");
      await loadAdmin();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setClearingDemo(false);
    }
  };

  if (loading) return <PageSpinner label="Loading team & admin console..." />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-start gap-3">
          <BackButton fallbackPath="/dashboard" className="mt-1" />
          <div>
            <h1 className="text-2xl font-bold text-slate-900">Team Profiles & Admin Console</h1>
            <p className="text-sm text-slate-500">
              Manage team profiles, monthly plan quotas, white-label report branding, and compliance logs
            </p>
          </div>
        </div>
        {isAdmin && (
          <Button size="sm" variant="outline" loading={clearingDemo} onClick={clearDemoData}>
            Clear [DEMO] Sample Data
          </Button>
        )}
      </div>

      {/* Plan Quotas & System Health */}
      <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {usage && (
          <>
            <Card className="p-4">
              <p className="text-xs text-slate-500">Plan ({usage.period_month})</p>
              <p className="mt-1 text-lg font-bold text-slate-900 uppercase">{usage.plan_name}</p>
              <p className="text-[11px] text-emerald-600 mt-0.5">Status: {usage.status}</p>
            </Card>
            <Card className="p-4">
              <p className="text-xs text-slate-500">Website Audits Used</p>
              <p className="mt-1 text-lg font-bold text-slate-900">
                {usage.used.website_audit} / {usage.limits.monthly_audit_limit}
              </p>
              <div className="mt-2 h-1.5 w-full rounded-full bg-slate-100 overflow-hidden">
                <div
                  className="h-full bg-blue-600"
                  style={{
                    width: `${Math.min(100, (usage.used.website_audit / Math.max(1, usage.limits.monthly_audit_limit)) * 100)}%`,
                  }}
                />
              </div>
            </Card>
            <Card className="p-4">
              <p className="text-xs text-slate-500">Discoveries Used</p>
              <p className="mt-1 text-lg font-bold text-slate-900">
                {usage.used.discovery_search + usage.used.csv_import} / {usage.limits.monthly_discovery_limit}
              </p>
              <div className="mt-2 h-1.5 w-full rounded-full bg-slate-100 overflow-hidden">
                <div
                  className="h-full bg-emerald-600"
                  style={{
                    width: `${Math.min(100, ((usage.used.discovery_search + usage.used.csv_import) / Math.max(1, usage.limits.monthly_discovery_limit)) * 100)}%`,
                  }}
                />
              </div>
            </Card>
          </>
        )}
        {health && (
          <Card className="p-4">
            <p className="text-xs text-slate-500">System Health & AI</p>
            <p className="mt-1 text-lg font-bold text-emerald-600">{String(health.status)}</p>
            <p className="text-[11px] text-slate-500 mt-0.5">
              AI: {String(health.ai_provider)} • Businesses: {String(health.organization_businesses)}
            </p>
          </Card>
        )}
      </div>

      {isAdmin && isEmployeesRoute && <EmployeeManagementSection />}

      {isAdmin && (
        <Card className="p-5">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <h2 className="text-sm font-semibold text-slate-900">
              Add Team Member Profile
            </h2>
            {!isRootAdmin && (
              <span className="text-xs text-slate-500">
                Additional Admins can create Manager, Employee, and Viewer accounts.
              </span>
            )}
          </div>
          <form onSubmit={createMember} className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <input
              required
              placeholder="Full Name *"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              type="email"
              required
              placeholder="Work Email *"
              value={newEmail}
              onChange={(e) => setNewEmail(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              type="password"
              required
              minLength={securityCfg.password_min_length || 8}
              placeholder={`Initial Password (${securityCfg.password_min_length || 8}+ chars) *`}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <select
              value={newRole}
              onChange={(e) => setNewRole(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              {isRootAdmin && <option value="admin">Admin (Additional Admin)</option>}
              <option value="manager">Manager</option>
              <option value="employee">Employee</option>
              <option value="viewer">Viewer (Read-Only)</option>
            </select>
            <input
              placeholder="Phone Number (Optional)"
              value={newPhone}
              onChange={(e) => setNewPhone(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              placeholder="Designation / Job Title"
              value={newJobTitle}
              onChange={(e) => setNewJobTitle(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              placeholder="Department"
              value={newDepartment}
              onChange={(e) => setNewDepartment(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <select
              value={newManagerId}
              onChange={(e) => setNewManagerId(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="">Reporting Manager (Optional)</option>
              {users
                .filter((u) => u.is_active && (u.role === "manager" || u.role === "admin"))
                .map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.full_name} ({m.role})
                  </option>
                ))}
            </select>
            <Button type="submit" loading={creating}>
              Add Team Profile
            </Button>
          </form>
        </Card>
      )}

      {isLoginManagementRoute && (
      <Card className="p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <h2 className="text-sm font-semibold text-slate-900">
            Organization Profiles & Administrative Hierarchy
          </h2>
          {isRootAdmin && (
            <Badge tone="info">Root Admin Authority Active (Cross-Org & Governance)</Badge>
          )}
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs text-slate-500">
              <tr>
                <th className="py-2 pr-4">Name & Authority</th>
                <th className="py-2 pr-4">Email</th>
                <th className="py-2 pr-4">Designation / Manager</th>
                <th className="py-2 pr-4">Status</th>
                <th className="py-2 pr-4">Profile Role</th>
                {isManagerOrAdmin && (
                  <th className="py-2 text-right">
                    {isAdmin ? "Governance & Photo Actions" : "Profile Photo Actions"}
                  </th>
                )}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {users.map((u) => {
                const targetIsRoot = Boolean(u.is_root_admin);
                const targetIsAdmin = targetIsRoot || u.admin_level === "ADMIN" || u.role === "admin" || u.role === "super_admin";
                const canManageTarget = isAdmin && (isRootAdmin || !targetIsAdmin);
                const acctStatus = u.account_status || (u.is_active ? "ACTIVE" : "DEACTIVATED");
                const isBlocked = acctStatus === "BLOCKED";
                const isDeactivated = acctStatus === "DEACTIVATED" || !u.is_active;
                return (
                  <Fragment key={u.id}>
                  <tr>
                    <td className="py-2.5 pr-4">
                      {editUserId === u.id ? (
                        <div className="space-y-1">
                          <input
                            placeholder="Full Name"
                            value={editFullName}
                            onChange={(e) => setEditFullName(e.target.value)}
                            className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
                          />
                          <input
                            placeholder="Phone"
                            value={editPhone}
                            onChange={(e) => setEditPhone(e.target.value)}
                            className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
                          />
                        </div>
                      ) : (
                        <div className="flex items-center gap-2.5">
                          <UserAvatar name={u.full_name} imageUrl={u.profile_image_url} size="sm" />
                          <div>
                            <div className="font-medium text-slate-900">{u.full_name}</div>
                            {u.phone && <div className="text-[11px] text-slate-500">{u.phone}</div>}
                          </div>
                        </div>
                      )}
                      <div className="flex flex-wrap items-center gap-1 mt-0.5">
                        {targetIsRoot && (
                          <span className="inline-block rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                            ROOT ADMIN (Protected)
                          </span>
                        )}
                        {!targetIsRoot && u.admin_level === "ADMIN" && (
                          <span className="inline-block rounded bg-blue-50 px-1.5 py-0.5 text-[10px] font-semibold text-blue-700">
                            ADDITIONAL ADMIN
                          </span>
                        )}
                        {u.has_custom_permissions && (
                          <span className="inline-block rounded bg-purple-50 px-1.5 py-0.5 text-[10px] font-semibold text-purple-700">
                            Custom Permissions ({u.permissions?.length ?? 0})
                          </span>
                        )}
                        <span className="text-[11px] text-slate-400">{u.organization_name}</span>
                      </div>
                    </td>
                    <td className="py-2.5 pr-4 text-xs text-slate-600">{u.email}</td>
                    <td className="py-2.5 pr-4 text-xs text-slate-600">
                      {editUserId === u.id ? (
                        <div className="space-y-1">
                          <input
                            placeholder="Designation"
                            value={editJobTitle}
                            onChange={(e) => setEditJobTitle(e.target.value)}
                            className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
                          />
                          <input
                            placeholder="Department"
                            value={editDepartment}
                            onChange={(e) => setEditDepartment(e.target.value)}
                            className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
                          />
                          <input
                            placeholder="Location"
                            value={editLocation}
                            onChange={(e) => setEditLocation(e.target.value)}
                            className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
                          />
                          <select
                            value={editManagerId}
                            onChange={(e) => setEditManagerId(e.target.value)}
                            className="w-full rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                          >
                            <option value="">No Manager</option>
                            {users
                              .filter((m) => m.id !== u.id && (m.role === "manager" || m.role === "admin"))
                              .map((m) => (
                                <option key={m.id} value={m.id}>
                                  {m.full_name}
                                </option>
                              ))}
                          </select>
                          <div className="flex gap-1">
                            <Button size="sm" onClick={() => saveMemberDetails(u.id)}>
                              Save
                            </Button>
                            <Button size="sm" variant="ghost" onClick={() => setEditUserId(null)}>
                              Cancel
                            </Button>
                          </div>
                        </div>
                      ) : (
                        <div>
                          <div>{u.job_title || "—"} {u.department ? `(${u.department})` : ""}</div>
                          {u.location && <div className="text-[11px] text-slate-400">{u.location}</div>}
                          {u.reporting_manager_name && (
                            <div className="text-[11px] text-slate-400">
                              Reports to: {u.reporting_manager_name}
                            </div>
                          )}
                        </div>
                      )}
                    </td>
                    <td className="py-2.5 pr-4">
                      <Badge tone={isBlocked ? "danger" : isDeactivated ? "warning" : "success"}>
                        {acctStatus}
                      </Badge>
                    </td>
                    <td className="py-2.5 pr-4">
                      <select
                        disabled={!canManageTarget || targetIsRoot}
                        value={u.role}
                        onChange={(e) => changeRole(u.id, e.target.value)}
                        className="rounded border border-slate-300 bg-white px-2 py-1 text-xs disabled:bg-slate-100"
                      >
                        {(isRootAdmin || u.role === "admin") && <option value="admin">Admin</option>}
                        <option value="manager">Manager</option>
                        <option value="employee">Employee</option>
                        <option value="viewer">Viewer</option>
                        <option value="standard_user">Standard User (Legacy)</option>
                        {u.role === "super_admin" && <option value="super_admin">Super Admin</option>}
                      </select>
                    </td>
                    {isManagerOrAdmin && (
                      <td className="py-2.5 text-right space-x-1 whitespace-nowrap">
                        {u.can_change_profile_image && resetUserId !== u.id && (
                          <ProfileImageControls
                            userId={u.id}
                            userName={u.full_name}
                            hasImage={Boolean(u.profile_image_url)}
                            compact
                            onUpdated={async () => {
                              await loadAdmin();
                              if (u.id === user?.id) await refreshUser();
                            }}
                            onNotify={notify}
                          />
                        )}
                        {isAdmin && (
                          resetUserId === u.id ? (
                          <span className="inline-flex items-center gap-1.5">
                            <input
                              type="password"
                              placeholder="New 8+ char pass"
                              value={resetPasswordVal}
                              onChange={(e) => setResetPasswordVal(e.target.value)}
                              className="rounded border border-slate-300 px-2 py-1 text-xs w-36"
                            />
                            <Button size="sm" onClick={() => submitPasswordReset(u.id)}>
                              Save
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => {
                                setResetUserId(null);
                                setResetPasswordVal("");
                              }}
                            >
                              Cancel
                            </Button>
                          </span>
                        ) : (
                          <>
                            {canManageTarget && (
                              <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => {
                                  setEditUserId(u.id);
                                  setEditFullName(u.full_name || "");
                                  setEditPhone(u.phone || "");
                                  setEditJobTitle(u.job_title || "");
                                  setEditDepartment(u.department || "");
                                  setEditLocation(u.location || "");
                                  setEditManagerId(u.reporting_manager_id || "");
                                }}
                              >
                                Edit Info
                              </Button>
                            )}
                            {canManageTarget && !targetIsRoot && (
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => {
                                  setPermUserId(permUserId === u.id ? null : u.id);
                                  setPermDraft(u.permissions || []);
                                }}
                              >
                                Permissions
                              </Button>
                            )}
                            {canManageTarget && !targetIsRoot && (
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => {
                                  setResetUserId(u.id);
                                  setResetPasswordVal("");
                                }}
                              >
                                Reset Password
                              </Button>
                            )}
                            {canManageTarget && !targetIsRoot && u.id !== user?.id && (
                              <Button
                                size="sm"
                                variant={isDeactivated ? "secondary" : "outline"}
                                onClick={() => toggleActivateStatus(u)}
                              >
                                {isDeactivated ? "Activate" : "Deactivate"}
                              </Button>
                            )}
                            {canManageTarget && !targetIsRoot && u.id !== user?.id && (
                              <Button
                                size="sm"
                                variant={isBlocked ? "outline" : "danger"}
                                onClick={() => toggleBlockStatus(u)}
                              >
                                {isBlocked ? "Unblock" : "Block"}
                              </Button>
                            )}
                            {isRootAdmin && !targetIsRoot && (
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => revokeSessions(u)}
                              >
                                Revoke Sessions
                              </Button>
                            )}
                            {canManageTarget && !targetIsRoot && u.id !== user?.id && (
                              <Button
                                size="sm"
                                variant="danger"
                                onClick={() => deleteUserAccount(u)}
                              >
                                Delete
                              </Button>
                            )}
                            {targetIsRoot && (
                              <span className="text-[11px] font-medium text-amber-700">
                                System Protected
                              </span>
                            )}
                          </>
                        ))}
                      </td>
                    )}
                  </tr>
                  {permUserId === u.id && canManageTarget && (
                    <tr className="bg-slate-50/90">
                      <td colSpan={6} className="px-4 py-3">
                        <div className="space-y-2">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="text-xs font-semibold text-slate-900">
                              Manage Permissions for {u.full_name} ({u.role})
                            </span>
                            <div className="flex items-center gap-2">
                              <Button
                                size="sm"
                                variant="secondary"
                                loading={savingPerms}
                                onClick={() => savePermissions(u.id, true)}
                              >
                                Reset to Role Defaults
                              </Button>
                              <Button
                                size="sm"
                                loading={savingPerms}
                                onClick={() => savePermissions(u.id, false)}
                              >
                                Save Permissions
                              </Button>
                              <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => setPermUserId(null)}
                              >
                                Close
                              </Button>
                            </div>
                          </div>
                          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-2 text-xs">
                            {permissionCatalog.map((perm) => {
                              const checked = permDraft.includes(perm.key);
                              return (
                                <label
                                  key={perm.key}
                                  className="flex items-center gap-2 rounded border border-slate-200 bg-white px-2.5 py-1.5 cursor-pointer"
                                >
                                  <input
                                    type="checkbox"
                                    checked={checked}
                                    onChange={(e) => {
                                      setPermDraft((prev) =>
                                        e.target.checked
                                          ? [...prev, perm.key]
                                          : prev.filter((k) => k !== perm.key)
                                      );
                                    }}
                                  />
                                  <span className="text-slate-700">{perm.label}</span>
                                </label>
                              );
                            })}
                          </div>
                        </div>
                      </td>
                    </tr>
                  )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>
      )}

      {isAdmin && isLoginManagementRoute && (
        <div className="grid lg:grid-cols-2 gap-6">
          <Card className="p-5">
            <h2 className="text-sm font-semibold text-slate-900 mb-3">
              Team Login & Logout History ({teamLoginHistory.length})
            </h2>
            {teamLoginHistory.length === 0 ? (
              <p className="text-xs text-slate-500">No team login/logout activity recorded yet.</p>
            ) : (
              <div className="overflow-x-auto max-h-72">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 text-slate-500">
                    <tr>
                      <th className="py-2 pr-3">User</th>
                      <th className="py-2 pr-3">Event</th>
                      <th className="py-2 pr-3">IP Address</th>
                      <th className="py-2 pr-3">Saved Time (IST)</th>
                      <th className="py-2">Login Location Timezone</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {teamLoginHistory.map((row) => (
                      <tr key={row.id}>
                        <td className="py-2 pr-3">
                          <div className="font-medium text-slate-800">{row.user_name || "Unknown"}</div>
                          <div className="text-[11px] text-slate-400">
                            {row.user_email} {row.user_role ? `(${row.user_role})` : ""}
                          </div>
                        </td>
                        <td className="py-2 pr-3">
                          <Badge tone={row.action === "user.logout" ? "neutral" : "success"}>
                            {row.action}
                          </Badge>
                        </td>
                        <td className="py-2 pr-3 text-slate-500">{row.ip_address || "—"}</td>
                        <td className="py-2 pr-3 text-slate-700 whitespace-nowrap">
                          {row.ist_time ||
                            new Date(row.created_at).toLocaleString("en-IN", {
                              timeZone: "Asia/Kolkata",
                            })}
                        </td>
                        <td className="py-2 text-slate-500">
                          <div className="font-medium text-slate-700">
                            {row.login_timezone || "Asia/Kolkata"}
                          </div>
                          {row.login_local_time && (
                            <div className="text-[11px] text-slate-400">{row.login_local_time}</div>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <Card className="p-5">
            <h2 className="text-sm font-semibold text-slate-900 mb-3">
              Job Role, Designation & Status Change Tracker ({roleChangeHistory.length})
            </h2>
            {roleChangeHistory.length === 0 ? (
              <p className="text-xs text-slate-500">No role, designation, or status changes recorded yet.</p>
            ) : (
              <div className="overflow-x-auto max-h-72">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 text-slate-500">
                    <tr>
                      <th className="py-2 pr-3">Action</th>
                      <th className="py-2 pr-3">Target User</th>
                      <th className="py-2 pr-3">By Admin</th>
                      <th className="py-2">Time</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {roleChangeHistory.map((ev) => (
                      <tr key={ev.id}>
                        <td className="py-2 pr-3">
                          <Badge tone={ev.action_type.includes("BLOCK") || ev.action_type.includes("DEACTIVAT") ? "danger" : "info"}>
                            {ev.action_type}
                          </Badge>
                        </td>
                        <td className="py-2 pr-3 text-slate-800">{ev.target_name || "—"}</td>
                        <td className="py-2 pr-3 text-slate-600">{ev.actor_name}</td>
                        <td className="py-2 text-slate-500">
                          {new Date(ev.created_at).toLocaleString()}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      )}

      {/* White-Label Report Branding */}
      {isAdmin && (
        <Card className="p-5">
          <h2 className="text-sm font-semibold text-slate-900 mb-1">
            White-Label PDF & Excel Report Branding
          </h2>
          <p className="text-xs text-slate-500 mb-4">
            Customize the agency name, contact info, and footer displayed on exported client PDF and Excel reports.
          </p>
          <form onSubmit={saveBranding} className="grid sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Agency / Brand Name</label>
              <input
                value={branding.brand_name}
                onChange={(e) => setBranding((b) => ({ ...b, brand_name: e.target.value }))}
                placeholder="e.g. Summit Digital Pune"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Brand Contact Email</label>
              <input
                value={branding.brand_email}
                onChange={(e) => setBranding((b) => ({ ...b, brand_email: e.target.value }))}
                placeholder="hello@agency.com"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Brand Contact Phone</label>
              <input
                value={branding.brand_phone}
                onChange={(e) => setBranding((b) => ({ ...b, brand_phone: e.target.value }))}
                placeholder="+91-20-XXXX-XXXX"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">PDF Report Footer Note</label>
              <input
                value={branding.brand_footer}
                onChange={(e) => setBranding((b) => ({ ...b, brand_footer: e.target.value }))}
                placeholder="Confidential audit prepared by Your Agency"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="sm:col-span-2">
              <Button type="submit" size="sm" loading={savingBranding}>
                Save White-Label Branding
              </Button>
            </div>
          </form>
        </Card>
      )}

      {/* Role Permissions Matrix */}
      <Card className="p-5">
        <h2 className="text-sm font-semibold text-slate-900 mb-3">Profile Roles & Permissions</h2>
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {Object.entries(roles)
            .filter(([k]) => k !== "standard_user")
            .map(([key, info]) => (
              <div key={key} className="rounded-lg border border-slate-200 p-4">
                <div className="flex items-center justify-between mb-1">
                  <span className="text-sm font-semibold text-slate-900">{info.label}</span>
                  <Badge tone={key === "viewer" ? "neutral" : "info"}>{key}</Badge>
                </div>
                <p className="text-xs text-slate-500 mb-2">{info.description}</p>
                <ul className="space-y-1 text-xs text-slate-700 list-disc pl-4">
                  {info.permissions.map((perm, idx) => (
                    <li key={idx}>{perm}</li>
                  ))}
                </ul>
              </div>
            ))}
        </div>
      </Card>

      <Card className="p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
          <div className="flex items-center gap-2.5">
            {isAdmin && logs.length > 0 && (
              <input
                type="checkbox"
                aria-label="Select all activity logs"
                checked={
                  logs.slice(0, 25).length > 0 &&
                  selectedLogIds.length === logs.slice(0, 25).length
                }
                onChange={(e) =>
                  setSelectedLogIds(
                    e.target.checked ? logs.slice(0, 25).map((l) => l.id) : []
                  )
                }
              />
            )}
            <h2 className="text-sm font-semibold text-slate-900">Recent User Activity Logs</h2>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {isAdmin && selectedLogIds.length > 0 && (
              <Button
                type="button"
                size="sm"
                variant="danger"
                loading={deletingLogs}
                onClick={async () => {
                  if (!window.confirm(`Delete ${selectedLogIds.length} selected log(s)?`)) return;
                  setDeletingLogs(true);
                  try {
                    const res = await api.post<{ deleted_count: number }>(
                      "/admin/activity/bulk-delete",
                      { log_ids: selectedLogIds }
                    );
                    notify(`Deleted ${res.data.deleted_count} log entry(s)`, "success");
                    setSelectedLogIds([]);
                    await loadAdmin(actionFilter);
                  } catch (err) {
                    notify(getErrorMessage(err), "error");
                  } finally {
                    setDeletingLogs(false);
                  }
                }}
              >
                Delete Selected ({selectedLogIds.length})
              </Button>
            )}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void loadAdmin(actionFilter);
              }}
              className="flex gap-2"
            >
              <input
                value={actionFilter}
                onChange={(e) => setActionFilter(e.target.value)}
                placeholder="Filter action (e.g. audit, admin)..."
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
              />
              <Button type="submit" size="sm" variant="outline">
                Filter
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => {
                  setActionFilter("");
                  setSelectedLogIds([]);
                  void loadAdmin("");
                }}
              >
                Clear
              </Button>
            </form>
          </div>
        </div>
        <div className="divide-y divide-slate-100 text-xs">
          {logs.slice(0, 25).map((log) => (
            <div key={log.id} className="py-2 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                {isAdmin && (
                  <input
                    type="checkbox"
                    aria-label={`Select log ${log.action}`}
                    checked={selectedLogIds.includes(log.id)}
                    onChange={() =>
                      setSelectedLogIds((prev) =>
                        prev.includes(log.id)
                          ? prev.filter((id) => id !== log.id)
                          : [...prev, log.id]
                      )
                    }
                  />
                )}
                <span className="font-medium text-slate-800">{log.action}</span>
              </div>
              <span className="text-slate-400">{new Date(log.created_at).toLocaleString()}</span>
            </div>
          ))}
        </div>
      </Card>

      {isRootAdmin && (
        <>
          <div className="grid lg:grid-cols-2 gap-6">
            <Card className="p-5">
              <h2 className="text-sm font-semibold text-slate-900 mb-3">
                Platform-Wide Security Settings (Root Admin Only)
              </h2>
              <form onSubmit={saveSecuritySettings} className="space-y-3 text-sm">
                <label className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={securityCfg.require_root_mfa}
                    onChange={(e) =>
                      setSecurityCfg({ ...securityCfg, require_root_mfa: e.target.checked })
                    }
                  />
                  <span>Require TOTP MFA policy flag for Root Admin security</span>
                </label>
                <label className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={securityCfg.require_login_captcha}
                    onChange={(e) =>
                      setSecurityCfg({ ...securityCfg, require_login_captcha: e.target.checked })
                    }
                  />
                  <span>Require built-in visual CAPTCHA verification on Sign-In, Registration &amp; Password Reset</span>
                </label>
                <div className="grid grid-cols-3 gap-3">
                  <div>
                    <label className="block text-xs font-medium text-slate-600 mb-1">
                      Session Timeout (min)
                    </label>
                    <input
                      type="number"
                      min={15}
                      max={43200}
                      value={securityCfg.session_timeout_minutes}
                      onChange={(e) =>
                        setSecurityCfg({
                          ...securityCfg,
                          session_timeout_minutes: Number(e.target.value),
                        })
                      }
                      className="w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-600 mb-1">
                      Min Password Length
                    </label>
                    <input
                      type="number"
                      min={8}
                      max={64}
                      value={securityCfg.password_min_length}
                      onChange={(e) =>
                        setSecurityCfg({
                          ...securityCfg,
                          password_min_length: Number(e.target.value),
                        })
                      }
                      className="w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-600 mb-1">
                      Retention (days)
                    </label>
                    <input
                      type="number"
                      min={30}
                      max={3650}
                      value={securityCfg.retention_days}
                      onChange={(e) =>
                        setSecurityCfg({
                          ...securityCfg,
                          retention_days: Number(e.target.value),
                        })
                      }
                      className="w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                    />
                  </div>
                </div>
                <Button type="submit" loading={savingSecurity}>
                  Save Security Settings
                </Button>
              </form>
            </Card>

            <Card className="p-5 space-y-4">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  Root Admin MFA & Ownership Transfer
                </h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  MFA Status: {user?.mfa_enabled ? "Enabled (TOTP Active)" : "Not yet enabled"}
                </p>
              </div>
              <div className="space-y-2 border-b border-slate-100 pb-4">
                <Button type="button" size="sm" variant="outline" onClick={setupRootMfa}>
                  {user?.mfa_enabled ? "Rotate TOTP MFA Secret" : "Setup Root Admin TOTP MFA"}
                </Button>
                {mfaSetupSecret && (
                  <form onSubmit={verifyRootMfa} className="space-y-2 rounded bg-slate-50 p-3 text-xs">
                    <p className="font-mono break-all text-slate-700">Secret: {mfaSetupSecret}</p>
                    <p className="font-mono break-all text-slate-500">{mfaSetupUri}</p>
                    <div className="flex gap-2">
                      <input
                        required
                        maxLength={6}
                        placeholder="Enter 6-digit TOTP code"
                        value={mfaCodeInput}
                        onChange={(e) => setMfaCodeInput(e.target.value)}
                        className="rounded border border-slate-300 px-2 py-1 text-xs"
                      />
                      <Button type="submit" size="sm">
                        Verify & Enable MFA
                      </Button>
                    </div>
                  </form>
                )}
              </div>

              <form onSubmit={transferRootOwnership} className="space-y-2 text-xs">
                <p className="font-semibold text-slate-700">Transfer Root Admin Ownership</p>
                <div className="grid sm:grid-cols-2 gap-2">
                  <select
                    value={transferTargetId}
                    onChange={(e) => setTransferTargetId(e.target.value)}
                    className="rounded border border-slate-300 bg-white px-2.5 py-1.5"
                  >
                    <option value="">Select target active Admin...</option>
                    {users
                      .filter((u) => !u.is_root_admin && u.admin_level === "ADMIN" && u.is_active)
                      .map((u) => (
                        <option key={u.id} value={u.id}>
                          {u.full_name} ({u.email})
                        </option>
                      ))}
                  </select>
                  <input
                    type="password"
                    required
                    placeholder="Confirm your password *"
                    value={transferPassword}
                    onChange={(e) => setTransferPassword(e.target.value)}
                    className="rounded border border-slate-300 px-2.5 py-1.5"
                  />
                  {user?.mfa_enabled && (
                    <input
                      required
                      maxLength={6}
                      placeholder="Current 6-digit MFA code *"
                      value={transferMfaCode}
                      onChange={(e) => setTransferMfaCode(e.target.value)}
                      className="rounded border border-slate-300 px-2.5 py-1.5"
                    />
                  )}
                  <input
                    placeholder="Transfer reason (optional)"
                    value={transferReason}
                    onChange={(e) => setTransferReason(e.target.value)}
                    className="rounded border border-slate-300 px-2.5 py-1.5"
                  />
                </div>
                <Button type="submit" size="sm" variant="danger">
                  Transfer Root Ownership
                </Button>
              </form>
            </Card>
          </div>

          <Card className="p-5">
            <h2 className="text-sm font-semibold text-slate-900 mb-3">
              Immutable Administrative Audit History (Append-Only, Root Admin Only)
            </h2>
            <div className="overflow-x-auto max-h-80 overflow-y-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 text-slate-500">
                  <tr>
                    <th className="py-2 pr-3">Timestamp</th>
                    <th className="py-2 pr-3">Actor</th>
                    <th className="py-2 pr-3">Action</th>
                    <th className="py-2 pr-3">Target</th>
                    <th className="py-2">Reason</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {auditEvents.map((ev) => (
                    <tr key={ev.id}>
                      <td className="py-2 pr-3 text-slate-400 whitespace-nowrap">
                        {new Date(ev.created_at).toLocaleString()}
                      </td>
                      <td className="py-2 pr-3 font-medium">
                        {ev.actor_name} <span className="text-slate-400">({ev.actor_role})</span>
                      </td>
                      <td className="py-2 pr-3 font-mono text-blue-700">{ev.action_type}</td>
                      <td className="py-2 pr-3">{ev.target_name || "—"}</td>
                      <td className="py-2 text-slate-600">{ev.reason || "—"}</td>
                    </tr>
                  ))}
                  {auditEvents.length === 0 && (
                    <tr>
                      <td colSpan={5} className="py-4 text-center text-slate-400">
                        No administrative audit events recorded yet.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </Card>

          <div className="grid lg:grid-cols-2 gap-6">
            <Card className="p-5">
              <h2 className="text-sm font-semibold text-slate-900 mb-3">
                Account Block / Unblock History
              </h2>
              <div className="divide-y divide-slate-100 text-xs max-h-60 overflow-y-auto">
                {statusHistory.map((st) => (
                  <div key={st.id} className="py-2 flex items-center justify-between gap-2">
                    <div>
                      <span className="font-mono font-semibold">{st.previous_status}</span>
                      {" -> "}
                      <span className="font-mono font-semibold">{st.new_status}</span>
                      {st.reason && <span className="text-slate-500"> · {st.reason}</span>}
                    </div>
                    <span className="text-slate-400">{new Date(st.created_at).toLocaleString()}</span>
                  </div>
                ))}
                {statusHistory.length === 0 && (
                  <p className="text-slate-400 py-3">No status transitions recorded.</p>
                )}
              </div>
            </Card>

            <Card className="p-5">
              <h2 className="text-sm font-semibold text-slate-900 mb-3">
                System-Wide Login / Logout Records (IST &amp; User Login Timezone)
              </h2>
              <div className="divide-y divide-slate-100 text-xs max-h-60 overflow-y-auto">
                {loginHistory.map((lh) => (
                  <div key={lh.id} className="py-2 flex items-center justify-between gap-2">
                    <div>
                      <span className="font-medium text-slate-800">{lh.action}</span>
                      {lh.ip_address && <span className="text-slate-400"> · {lh.ip_address}</span>}
                      {lh.login_timezone && (
                        <div className="text-[11px] text-slate-500">
                          Login zone: {lh.login_timezone}
                          {lh.login_local_time ? ` (${lh.login_local_time})` : ""}
                        </div>
                      )}
                    </div>
                    <span className="text-slate-600 text-right whitespace-nowrap">
                      {lh.ist_time ||
                        new Date(lh.created_at).toLocaleString("en-IN", {
                          timeZone: "Asia/Kolkata",
                        })}
                    </span>
                  </div>
                ))}
              </div>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
