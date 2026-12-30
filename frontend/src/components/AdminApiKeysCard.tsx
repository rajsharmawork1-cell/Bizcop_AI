import React, { useEffect, useState } from "react";
import { KeyRound, Save } from "lucide-react";
import { api } from "@/services/api";

const API_FIELDS = [
  { key: "GOOGLE_PLACES_API_KEY", label: "Google Places API Key" },
  { key: "YOUTUBE_API_KEY", label: "YouTube Data API Key" },
  { key: "GOOGLE_CSE_API_KEY", label: "Google Custom Search API Key" },
  { key: "GOOGLE_CSE_CX", label: "Google Custom Search Engine ID (CX)" },
  { key: "META_AD_LIBRARY_ACCESS_TOKEN", label: "Meta Ad Library Access Token" },
  { key: "PAGESPEED_API_KEY", label: "Google PageSpeed Insights API Key" },
  { key: "JOBICY_API_KEY", label: "Jobicy API Key" },
  { key: "USAJOBS_API_KEY", label: "USAJOBS API Key" },
  { key: "USAJOBS_HOST_HEADER", label: "USAJOBS Host Header" },
  { key: "REED_PUBLIC_KEY", label: "Reed Public Key" },
] as const;

export const AdminApiKeysCard: React.FC = () => {
  const [statusMap, setStatusMap] = useState<Record<string, { configured: boolean; masked: string }>>({});
  const [inputs, setInputs] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const loadKeys = async () => {
    try {
      const res = await api.get("/admin/api-keys");
      setStatusMap(res.data.keys || {});
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    loadKeys();
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    const payload: Record<string, string> = {};
    for (const f of API_FIELDS) {
      const val = (inputs[f.key] || "").trim();
      if (val) payload[f.key] = val;
    }
    if (Object.keys(payload).length === 0) {
      setMessage("Enter at least one API key to update.");
      return;
    }
    setSaving(true);
    setMessage(null);
    try {
      await api.put("/admin/api-keys", payload);
      setInputs({});
      setMessage("API keys saved and applied immediately.");
      await loadKeys();
    } catch (err: any) {
      setMessage(err?.response?.data?.detail || "Failed to update API keys.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="mb-4 flex items-center gap-2">
        <KeyRound className="h-5 w-5 text-orange-600" />
        <div>
          <h3 className="text-base font-semibold text-slate-900">System API Keys Configuration</h3>
          <p className="text-xs text-slate-500">
            Update integration API keys directly from the Admin Panel. Existing keys are masked for security.
          </p>
        </div>
      </div>

      {message && (
        <div className="mb-4 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">
          {message}
        </div>
      )}

      <form onSubmit={handleSave} className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {API_FIELDS.map(({ key, label }) => {
          const info = statusMap[key];
          return (
            <div key={key}>
              <div className="mb-1 flex items-center justify-between text-xs">
                <label className="font-medium text-slate-700">{label}</label>
                <span className={info?.configured ? "text-emerald-600" : "text-slate-400"}>
                  {info?.configured ? `Configured (${info.masked})` : "Not configured"}
                </span>
              </div>
              <input
                type="password"
                value={inputs[key] || ""}
                onChange={(e) => setInputs((prev) => ({ ...prev, [key]: e.target.value }))}
                placeholder="Enter new key to update..."
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          );
        })}

        <div className="md:col-span-2 flex justify-end pt-2">
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-2 rounded-lg bg-orange-600 px-4 py-2 text-sm font-medium text-white hover:bg-orange-700 disabled:opacity-50"
          >
            <Save className="h-4 w-4" />
            {saving ? "Saving..." : "Save API Keys"}
          </button>
        </div>
      </form>
    </div>
  );
};
