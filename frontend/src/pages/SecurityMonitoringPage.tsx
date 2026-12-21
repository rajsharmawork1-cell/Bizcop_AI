import { ShieldAlert } from "lucide-react";
import { useAuth } from "@/hooks/useAuth";
import { BackButton } from "@/components/BackButton";
import { SecurityAnalysisSection } from "@/components/SecurityAnalysisSection";
import { Card } from "@/components/ui";

export function SecurityMonitoringPage() {
  const { user } = useAuth();
  const isAdmin =
    user?.role === "admin" || user?.role === "super_admin" || Boolean(user?.is_root_admin);
  const isRootAdmin = Boolean(user?.is_root_admin);

  if (!isAdmin) {
    return (
      <div className="space-y-6">
        <div className="flex items-start gap-3">
          <BackButton fallbackPath="/dashboard" className="mt-1" />
          <div>
            <h1 className="text-2xl font-bold text-slate-900">Security Monitoring</h1>
            <p className="text-sm text-slate-500">Administrator-only security centre</p>
          </div>
        </div>
        <Card className="p-8 text-center">
          <ShieldAlert className="h-10 w-10 text-rose-600 mx-auto mb-3" />
          <h2 className="text-lg font-semibold text-slate-900">Admin Access Required</h2>
          <p className="text-sm text-slate-500 mt-1 max-w-md mx-auto">
            The Security Analysis &amp; Monitoring Centre is restricted exclusively to Administrators and the Root Admin.
          </p>
        </Card>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-start gap-3">
        <BackButton fallbackPath="/admin" className="mt-1" />
        <div>
          <h1 className="text-2xl font-bold text-slate-900">
            Security Analysis &amp; Monitoring Centre
          </h1>
          <p className="text-sm text-slate-500">
            Admin-only platform security health, login monitoring, active sessions, vulnerability scans, encrypted backups, and emergency lockdown
          </p>
        </div>
      </div>

      <SecurityAnalysisSection isRootAdmin={isRootAdmin} />
    </div>
  );
}
