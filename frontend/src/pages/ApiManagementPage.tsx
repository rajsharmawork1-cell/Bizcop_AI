import React, { useEffect, useState } from "react";
import { Navigate } from "react-router-dom";
import { useAuth } from "@/hooks/useAuth";
import { api, getErrorMessage } from "@/services/api";
import { useToast } from "@/hooks/useToast";
import { BackButton } from "@/components/BackButton";
import { AdminApiKeysCard } from "@/components/AdminApiKeysCard";
import { Button, Card } from "@/components/ui";

interface ApiConnectionItem {
  id: string;
  name: string;
  status: string;
  env_vars: string[];
  message?: string;
  docs_url?: string;
  latency_ms?: number;
}

export const ApiManagementPage: React.FC = () => {
  const { user } = useAuth();
  const { notify } = useToast();
  const isRootAdmin = Boolean(user?.is_root_admin || user?.admin_level === "ROOT_ADMIN");
  const [apiConnections, setApiConnections] = useState<ApiConnectionItem[]>([]);
  const [testingApis, setTestingApis] = useState(false);

  useEffect(() => {
    if (!isRootAdmin) return;
    api
      .get("/admin/api-connections")
      .then((r) => setApiConnections(r.data || []))
      .catch(() => {});
  }, [isRootAdmin]);

  if (!isRootAdmin) {
    return <Navigate to="/dashboard" replace />;
  }

  return (
    <div className="space-y-6 p-6">
      <div className="flex items-center gap-3">
        <BackButton fallbackPath="/dashboard" />
        <div>
          <h1 className="text-2xl font-bold text-slate-900">API Management</h1>
          <p className="text-sm text-slate-500">
            Root Admin control center for all external API keys and integrations.
          </p>
        </div>
      </div>

      <AdminApiKeysCard />

      {apiConnections.length > 0 && (
        <Card className="p-5">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Official API Integrations & Live Connection Testing
              </h2>
              <p className="text-xs text-slate-500">
                Keys stay securely in backend environment variables and are never sent to the browser.
              </p>
            </div>
            <Button
              size="sm"
              loading={testingApis}
              onClick={async () => {
                setTestingApis(true);
                try {
                  const r = await api.post("/admin/api-connections/test");
                  setApiConnections(r.data || []);
                  notify("Completed API connection diagnostics", "success");
                } catch (err) {
                  notify(getErrorMessage(err), "error");
                } finally {
                  setTestingApis(false);
                }
              }}
            >
              Test All API Connections
            </Button>
          </div>
          <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-3">
            {apiConnections.map((conn) => {
              const badgeCls =
                conn.status === "OK"
                  ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                  : conn.status === "Configured"
                    ? "bg-blue-50 text-blue-700 border-blue-200"
                    : conn.status === "API Limit Reached"
                      ? "bg-amber-50 text-amber-800 border-amber-200"
                      : conn.status === "Permission Required"
                        ? "bg-red-50 text-red-700 border-red-200"
                        : "bg-slate-100 text-slate-700 border-slate-200";
              return (
                <div key={conn.id} className="rounded-lg border border-slate-200 p-3 text-xs space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">{conn.name}</span>
                    <span className={`rounded border px-2 py-0.5 text-[11px] font-medium ${badgeCls}`}>
                      {conn.status}
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-500">
                    Env: <code>{conn.env_vars.join(", ")}</code>
                  </div>
                  {conn.message && <p className="text-[11px] text-slate-600">{conn.message}</p>}
                  <div className="flex items-center justify-between pt-1">
                    {conn.docs_url ? (
                      <a
                        href={conn.docs_url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-[11px] text-blue-600 hover:underline"
                      >
                        API Console Docs ↗
                      </a>
                    ) : <span />}
                    <button
                      type="button"
                      className="text-[11px] font-medium text-slate-700 hover:text-blue-600"
                      onClick={async () => {
                        setTestingApis(true);
                        try {
                          const r = await api.post(`/admin/api-connections/test`, null, {
                            params: { provider_id: conn.id },
                          });
                          const updated = r.data?.[0];
                          if (updated) {
                            setApiConnections((prev) =>
                              prev.map((x) => (x.id === updated.id ? updated : x))
                            );
                          }
                        } catch (err) {
                          notify(getErrorMessage(err), "error");
                        } finally {
                          setTestingApis(false);
                        }
                      }}
                    >
                      Test {conn.latency_ms ? `(${conn.latency_ms}ms)` : ""}
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </Card>
      )}
    </div>
  );
};
