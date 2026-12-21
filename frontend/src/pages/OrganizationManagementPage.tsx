import { Fragment, useEffect, useState } from "react";
import { Building2, Landmark, Plus, ShieldAlert, Trash2, Users } from "lucide-react";
import { api, getErrorMessage } from "@/services/api";
import { useAuth } from "@/hooks/useAuth";
import { useToast } from "@/hooks/useToast";
import { BackButton } from "@/components/BackButton";
import { Badge, Button, Card, PageSpinner } from "@/components/ui";

interface OrgAdminSummary {
  id: string;
  email: string;
  full_name: string;
  is_root_admin: boolean;
}

interface OrganizationRow {
  id: string;
  name: string;
  slug: string;
  brand_name?: string | null;
  brand_email?: string | null;
  brand_phone?: string | null;
  plan_name: string;
  subscription_status: string;
  monthly_audit_limit: number;
  monthly_discovery_limit: number;
  member_count: number;
  business_count: number;
  admins: OrgAdminSummary[];
  is_root_organization: boolean;
  created_at: string;
}

export function OrganizationManagementPage() {
  const { user } = useAuth();
  const { notify } = useToast();
  const isRootAdmin = Boolean(user?.is_root_admin);

  const [orgs, setOrgs] = useState<OrganizationRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);

  // Create form state
  const [orgName, setOrgName] = useState("");
  const [planName, setPlanName] = useState("starter");
  const [auditLimit, setAuditLimit] = useState(500);
  const [discoveryLimit, setDiscoveryLimit] = useState(1000);
  const [brandName, setBrandName] = useState("");
  const [brandEmail, setBrandEmail] = useState("");
  const [brandPhone, setBrandPhone] = useState("");
  const [adminFullName, setAdminFullName] = useState("");
  const [adminEmail, setAdminEmail] = useState("");
  const [adminPassword, setAdminPassword] = useState("");

  // Inline edit state
  const [editOrgId, setEditOrgId] = useState<string | null>(null);
  const [editName, setEditName] = useState("");
  const [editPlan, setEditPlan] = useState("starter");
  const [editStatus, setEditStatus] = useState("active");
  const [editAuditLimit, setEditAuditLimit] = useState(500);
  const [editDiscoveryLimit, setEditDiscoveryLimit] = useState(1000);
  const [editBrandName, setEditBrandName] = useState("");
  const [editBrandEmail, setEditBrandEmail] = useState("");
  const [editBrandPhone, setEditBrandPhone] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);

  const loadOrganizations = async () => {
    if (!isRootAdmin) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const res = await api.get<OrganizationRow[]>("/admin/organizations");
      setOrgs(res.data || []);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadOrganizations();
  }, [isRootAdmin]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    try {
      await api.post("/admin/organizations", {
        organization_name: orgName,
        admin_full_name: adminFullName,
        admin_email: adminEmail,
        admin_password: adminPassword,
        plan_name: planName,
        monthly_audit_limit: Number(auditLimit) || 500,
        monthly_discovery_limit: Number(discoveryLimit) || 1000,
        brand_name: brandName.trim() || undefined,
        brand_email: brandEmail.trim() || undefined,
        brand_phone: brandPhone.trim() || undefined,
      });
      notify(`Organization '${orgName}' and Admin account provisioned`, "success");
      setOrgName("");
      setPlanName("starter");
      setAuditLimit(500);
      setDiscoveryLimit(1000);
      setBrandName("");
      setBrandEmail("");
      setBrandPhone("");
      setAdminFullName("");
      setAdminEmail("");
      setAdminPassword("");
      await loadOrganizations();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setCreating(false);
    }
  };

  const startEdit = (o: OrganizationRow) => {
    setEditOrgId(o.id);
    setEditName(o.name);
    setEditPlan(o.plan_name || "starter");
    setEditStatus(o.subscription_status || "active");
    setEditAuditLimit(o.monthly_audit_limit || 500);
    setEditDiscoveryLimit(o.monthly_discovery_limit || 1000);
    setEditBrandName(o.brand_name || "");
    setEditBrandEmail(o.brand_email || "");
    setEditBrandPhone(o.brand_phone || "");
  };

  const saveEdit = async (orgId: string) => {
    setSavingEdit(true);
    try {
      await api.patch(`/admin/organizations/${orgId}`, {
        name: editName.trim() || undefined,
        plan_name: editPlan,
        subscription_status: editStatus,
        monthly_audit_limit: Number(editAuditLimit) || 500,
        monthly_discovery_limit: Number(editDiscoveryLimit) || 1000,
        brand_name: editBrandName.trim(),
        brand_email: editBrandEmail.trim(),
        brand_phone: editBrandPhone.trim(),
      });
      notify("Organization details & plan updated", "success");
      setEditOrgId(null);
      await loadOrganizations();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setSavingEdit(false);
    }
  };

  const deleteOrg = async (o: OrganizationRow) => {
    if (
      !window.confirm(
        `Permanently delete organization "${o.name}" and all of its isolated tenant data? This cannot be undone.`
      )
    ) {
      return;
    }
    try {
      await api.delete(`/admin/organizations/${o.id}`);
      notify(`Organization '${o.name}' deleted`, "info");
      await loadOrganizations();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  if (loading) return <PageSpinner label="Loading organization management..." />;

  if (!isRootAdmin) {
    return (
      <div className="space-y-6">
        <div className="flex items-start gap-3">
          <BackButton fallbackPath="/dashboard" className="mt-1" />
          <div>
            <h1 className="text-2xl font-bold text-slate-900">Organization Management</h1>
            <p className="text-sm text-slate-500">Root Admin governance console</p>
          </div>
        </div>
        <Card className="p-8 text-center">
          <ShieldAlert className="h-10 w-10 text-amber-600 mx-auto mb-3" />
          <h2 className="text-lg font-semibold text-slate-900">Root Admin Access Only</h2>
          <p className="text-sm text-slate-500 mt-1 max-w-md mx-auto">
            Creating and managing tenant organization accounts is strictly restricted to the platform Root Admin.
          </p>
        </Card>
      </div>
    );
  }

  const totalMembers = orgs.reduce((sum, o) => sum + o.member_count, 0);
  const totalBusinesses = orgs.reduce((sum, o) => sum + o.business_count, 0);
  const activeCount = orgs.filter((o) => o.subscription_status === "active").length;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-start gap-3">
          <BackButton fallbackPath="/dashboard" className="mt-1" />
          <div className="flex items-center gap-3">
            <div className="h-10 w-10 rounded-xl bg-amber-50 border border-amber-200 flex items-center justify-center text-amber-700 shrink-0">
              <Landmark className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-2xl font-bold text-slate-900">Organization Management</h1>
              <p className="text-sm text-slate-500">
                Exclusive Root Admin console to provision new organization accounts, assign primary Admins, and configure plans
              </p>
            </div>
          </div>
        </div>
        <Badge tone="warning">Root Admin Exclusive</Badge>
      </div>

      <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <Card className="p-4">
          <p className="text-xs text-slate-500 flex items-center gap-1.5">
            <Landmark className="h-3.5 w-3.5 text-amber-600" /> Total Organizations
          </p>
          <p className="mt-1 text-2xl font-bold text-slate-900">{orgs.length}</p>
        </Card>
        <Card className="p-4">
          <p className="text-xs text-slate-500">Active Subscriptions</p>
          <p className="mt-1 text-2xl font-bold text-emerald-600">{activeCount}</p>
        </Card>
        <Card className="p-4">
          <p className="text-xs text-slate-500 flex items-center gap-1.5">
            <Users className="h-3.5 w-3.5 text-blue-600" /> Total Users Across Orgs
          </p>
          <p className="mt-1 text-2xl font-bold text-slate-900">{totalMembers}</p>
        </Card>
        <Card className="p-4">
          <p className="text-xs text-slate-500 flex items-center gap-1.5">
            <Building2 className="h-3.5 w-3.5 text-indigo-600" /> Total Businesses Tracked
          </p>
          <p className="mt-1 text-2xl font-bold text-slate-900">{totalBusinesses}</p>
        </Card>
      </div>

      <Card className="p-6">
        <div className="flex items-center gap-2 mb-4">
          <Plus className="h-4 w-4 text-blue-600" />
          <h2 className="text-sm font-semibold text-slate-900">
            Create New Organization Account (Root Admin Only)
          </h2>
        </div>
        <form onSubmit={handleCreate} className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Organization Name *</label>
            <input
              required
              minLength={2}
              value={orgName}
              onChange={(e) => setOrgName(e.target.value)}
              placeholder="Acme Digital Agency"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Subscription Plan</label>
            <select
              value={planName}
              onChange={(e) => setPlanName(e.target.value)}
              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="starter">Starter</option>
              <option value="growth">Growth</option>
              <option value="pro">Pro</option>
              <option value="enterprise">Enterprise</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Monthly Audit Limit</label>
            <input
              type="number"
              min={10}
              value={auditLimit}
              onChange={(e) => setAuditLimit(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Monthly Discovery Limit</label>
            <input
              type="number"
              min={10}
              value={discoveryLimit}
              onChange={(e) => setDiscoveryLimit(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Initial Admin Name *</label>
            <input
              required
              minLength={2}
              value={adminFullName}
              onChange={(e) => setAdminFullName(e.target.value)}
              placeholder="Priya Sharma"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Initial Admin Email *</label>
            <input
              required
              type="email"
              value={adminEmail}
              onChange={(e) => setAdminEmail(e.target.value)}
              placeholder="admin@acmedigital.com"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Initial Admin Password *</label>
            <input
              required
              minLength={8}
              type="password"
              value={adminPassword}
              onChange={(e) => setAdminPassword(e.target.value)}
              placeholder="Min 8 characters"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Brand Phone (Optional)</label>
            <input
              value={brandPhone}
              onChange={(e) => setBrandPhone(e.target.value)}
              placeholder="+91-XXXXXXXXXX"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="sm:col-span-2">
            <label className="block text-xs font-medium text-slate-600 mb-1">Report Brand Name (Optional)</label>
            <input
              value={brandName}
              onChange={(e) => setBrandName(e.target.value)}
              placeholder="Defaults to Organization Name"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="sm:col-span-2 flex items-end gap-2">
            <div className="flex-1">
              <label className="block text-xs font-medium text-slate-600 mb-1">Brand Email (Optional)</label>
              <input
                type="email"
                value={brandEmail}
                onChange={(e) => setBrandEmail(e.target.value)}
                placeholder="Defaults to Admin Email"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <Button type="submit" loading={creating}>
              Create Organization
            </Button>
          </div>
        </form>
      </Card>

      <Card className="p-5">
        <h2 className="text-sm font-semibold text-slate-900 mb-3">
          Provisioned Organizations ({orgs.length})
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs text-slate-500">
              <tr>
                <th className="py-2 pr-4">Organization</th>
                <th className="py-2 pr-4">Plan &amp; Status</th>
                <th className="py-2 pr-4">Quotas (Audit / Discovery)</th>
                <th className="py-2 pr-4">Admins</th>
                <th className="py-2 pr-4">Usage</th>
                <th className="py-2 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {orgs.map((o) => (
                <Fragment key={o.id}>
                  <tr>
                    <td className="py-3 pr-4">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-slate-900">{o.name}</span>
                        {o.is_root_organization && (
                          <Badge tone="warning">Primary Root Org</Badge>
                        )}
                      </div>
                      <div className="text-[11px] text-slate-400">
                        slug: <span className="font-mono">{o.slug}</span> • Created{" "}
                        {new Date(o.created_at).toLocaleDateString()}
                      </div>
                      {(o.brand_name || o.brand_email) && (
                        <div className="text-[11px] text-slate-500 mt-0.5">
                          Brand: {o.brand_name || o.name} {o.brand_email ? `(${o.brand_email})` : ""}
                        </div>
                      )}
                    </td>
                    <td className="py-3 pr-4">
                      <div className="flex items-center gap-1.5">
                        <Badge tone="info">{o.plan_name.toUpperCase()}</Badge>
                        <Badge tone={o.subscription_status === "active" ? "success" : "danger"}>
                          {o.subscription_status}
                        </Badge>
                      </div>
                    </td>
                    <td className="py-3 pr-4 text-xs text-slate-600">
                      {o.monthly_audit_limit.toLocaleString()} audits / {o.monthly_discovery_limit.toLocaleString()} discoveries
                    </td>
                    <td className="py-3 pr-4 text-xs text-slate-600">
                      {o.admins.length === 0 ? (
                        <span className="text-slate-400">No admin</span>
                      ) : (
                        o.admins.map((a) => (
                          <div key={a.id}>
                            <span className="font-medium text-slate-800">{a.full_name}</span>{" "}
                            <span className="text-slate-400">({a.email})</span>
                          </div>
                        ))
                      )}
                    </td>
                    <td className="py-3 pr-4 text-xs text-slate-600">
                      <div>{o.member_count} user(s)</div>
                      <div className="text-slate-400">{o.business_count} business(es)</div>
                    </td>
                    <td className="py-3 text-right whitespace-nowrap space-x-1.5">
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => (editOrgId === o.id ? setEditOrgId(null) : startEdit(o))}
                      >
                        {editOrgId === o.id ? "Close" : "Edit Plan & Brand"}
                      </Button>
                      {!o.is_root_organization && (
                        <Button
                          size="sm"
                          variant="danger"
                          onClick={() => deleteOrg(o)}
                        >
                          <Trash2 className="h-3.5 w-3.5 mr-1" />
                          Delete
                        </Button>
                      )}
                    </td>
                  </tr>
                  {editOrgId === o.id && (
                    <tr className="bg-slate-50">
                      <td colSpan={6} className="p-4">
                        <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
                          <div>
                            <label className="block font-medium text-slate-600 mb-1">Organization Name</label>
                            <input
                              value={editName}
                              onChange={(e) => setEditName(e.target.value)}
                              className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5"
                            />
                          </div>
                          <div>
                            <label className="block font-medium text-slate-600 mb-1">Plan Tier</label>
                            <select
                              value={editPlan}
                              onChange={(e) => setEditPlan(e.target.value)}
                              className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5"
                            >
                              <option value="starter">Starter</option>
                              <option value="growth">Growth</option>
                              <option value="pro">Pro</option>
                              <option value="enterprise">Enterprise</option>
                            </select>
                          </div>
                          <div>
                            <label className="block font-medium text-slate-600 mb-1">Subscription Status</label>
                            <select
                              value={editStatus}
                              onChange={(e) => setEditStatus(e.target.value)}
                              className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5"
                            >
                              <option value="active">Active</option>
                              <option value="trial">Trial</option>
                              <option value="suspended">Suspended</option>
                              <option value="cancelled">Cancelled</option>
                            </select>
                          </div>
                          <div>
                            <label className="block font-medium text-slate-600 mb-1">Audit Limit / mo</label>
                            <input
                              type="number"
                              min={10}
                              value={editAuditLimit}
                              onChange={(e) => setEditAuditLimit(Number(e.target.value))}
                              className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5"
                            />
                          </div>
                          <div>
                            <label className="block font-medium text-slate-600 mb-1">Discovery Limit / mo</label>
                            <input
                              type="number"
                              min={10}
                              value={editDiscoveryLimit}
                              onChange={(e) => setEditDiscoveryLimit(Number(e.target.value))}
                              className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5"
                            />
                          </div>
                          <div>
                            <label className="block font-medium text-slate-600 mb-1">Brand Name</label>
                            <input
                              value={editBrandName}
                              onChange={(e) => setEditBrandName(e.target.value)}
                              className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5"
                            />
                          </div>
                          <div>
                            <label className="block font-medium text-slate-600 mb-1">Brand Email</label>
                            <input
                              value={editBrandEmail}
                              onChange={(e) => setEditBrandEmail(e.target.value)}
                              className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5"
                            />
                          </div>
                          <div>
                            <label className="block font-medium text-slate-600 mb-1">Brand Phone</label>
                            <input
                              value={editBrandPhone}
                              onChange={(e) => setEditBrandPhone(e.target.value)}
                              className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5"
                            />
                          </div>
                        </div>
                        <div className="mt-3 flex justify-end gap-2">
                          <Button size="sm" variant="ghost" onClick={() => setEditOrgId(null)}>
                            Cancel
                          </Button>
                          <Button size="sm" loading={savingEdit} onClick={() => saveEdit(o.id)}>
                            Save Organization Changes
                          </Button>
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
