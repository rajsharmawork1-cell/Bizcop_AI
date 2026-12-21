import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Download, FileSpreadsheet, FileText, Trash2, X } from "lucide-react";
import { api, getErrorMessage } from "@/services/api";
import { useAuth } from "@/hooks/useAuth";
import { useToast } from "@/hooks/useToast";
import { BackButton } from "@/components/BackButton";
import { Badge, Button, Card, PageSpinner } from "@/components/ui";

interface ExportHistoryItem {
  id: string;
  export_type: string;
  file_name: string;
  row_count: number;
  created_at: string;
}

export function ReportsPage() {
  const { user } = useAuth();
  const isViewer = user?.role === "viewer";
  const { notify } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const [history, setHistory] = useState<ExportHistoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState<string | null>(null);
  const [classification, setClassification] = useState(() => searchParams.get("cls") || "");
  const [category, setCategory] = useState(() => searchParams.get("cat") || "");
  const [minOpp, setMinOpp] = useState(() => searchParams.get("min_opp") || "");

  useEffect(() => {
    const next = new URLSearchParams();
    if (classification) next.set("cls", classification);
    if (category) next.set("cat", category);
    if (minOpp) next.set("min_opp", minOpp);
    setSearchParams(next, { replace: true });
  }, [classification, category, minOpp]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [deleting, setDeleting] = useState(false);

  const deleteSelectedExports = async () => {
    if (selectedIds.length === 0) return;
    if (!window.confirm(`Delete ${selectedIds.length} selected report export(s)?`)) return;
    setDeleting(true);
    try {
      const res = await api.post<{ deleted_count: number }>("/reports/bulk-delete", {
        export_ids: selectedIds,
      });
      notify(`Deleted ${res.data.deleted_count} report(s)`, "success");
      setSelectedIds([]);
      await loadHistory();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setDeleting(false);
    }
  };

  const loadHistory = async () => {
    setLoading(true);
    try {
      const res = await api.get<ExportHistoryItem[]>("/reports/history");
      setHistory(res.data);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadHistory();
  }, []);

  const exportFile = async (type: "excel" | "pdf") => {
    setGenerating(type);
    try {
      const res = await api.post(
        `/reports/export/${type}`,
        {
          classification: classification || undefined,
          category: category || undefined,
          min_opportunity_score: minOpp ? Number(minOpp) : undefined,
        },
        { responseType: "blob" }
      );
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const a = document.createElement("a");
      a.href = url;
      a.download = type === "excel" ? "bizscope_workbook.xlsx" : "bizscope_report.pdf";
      a.click();
      window.URL.revokeObjectURL(url);
      notify(`${type.toUpperCase()} report generated`, "success");
      await loadHistory();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setGenerating(null);
    }
  };

  const redownload = async (item: ExportHistoryItem) => {
    try {
      const res = await api.get(`/reports/download/${item.id}`, { responseType: "blob" });
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const a = document.createElement("a");
      a.href = url;
      a.download = item.file_name;
      a.click();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-start gap-3">
        <BackButton fallbackPath="/dashboard" className="mt-1" />
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Reports & Exports</h1>
          <p className="text-sm text-slate-500">
            Generate 11-sheet Excel intelligence workbooks or client-ready PDF audit dossiers.
          </p>
        </div>
      </div>

      <Card className="p-6">
        <h2 className="text-sm font-semibold text-slate-900 mb-4">Filter & Generate Report</h2>
        <div className="grid sm:grid-cols-3 gap-4 mb-5">
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Category Filter</label>
            <input
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              placeholder="e.g. Waterproofing"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Website Status</label>
            <select
              value={classification}
              onChange={(e) => setClassification(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
            >
              <option value="">All Classifications</option>
              <option value="No Website">No Website</option>
              <option value="HTTPS Website">HTTPS Website</option>
              <option value="HTTP Only">HTTP Only</option>
              <option value="Website Unreachable">Website Unreachable</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">
              Min Opportunity Score
            </label>
            <input
              type="number"
              min={0}
              max={100}
              value={minOpp}
              onChange={(e) => setMinOpp(e.target.value)}
              placeholder="e.g. 40"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
        </div>
        <div className="flex flex-wrap gap-3">
          <Button loading={generating === "excel"} onClick={() => exportFile("excel")}>
            <FileSpreadsheet className="h-4 w-4" /> Export 11-Sheet Excel
          </Button>
          <Button variant="secondary" loading={generating === "pdf"} onClick={() => exportFile("pdf")}>
            <FileText className="h-4 w-4" /> Export Agency PDF
          </Button>
          <Button
            variant="outline"
            onClick={() => {
              setCategory("");
              setClassification("");
              setMinOpp("");
            }}
          >
            <X className="h-4 w-4" /> Clear Filters
          </Button>
        </div>
      </Card>

      <Card className="p-6">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
          <div className="flex items-center gap-3">
            {history.length > 0 && (
              <input
                type="checkbox"
                aria-label="Select all exported reports"
                checked={selectedIds.length === history.length && history.length > 0}
                onChange={(e) =>
                  setSelectedIds(e.target.checked ? history.map((h) => h.id) : [])
                }
              />
            )}
            <h2 className="text-sm font-semibold text-slate-900">Export History</h2>
          </div>
          {selectedIds.length > 0 && (
            <div className="flex items-center gap-2">
              {!isViewer && (
                <Button size="sm" variant="danger" loading={deleting} onClick={deleteSelectedExports}>
                  <Trash2 className="h-3.5 w-3.5" /> Delete Selected ({selectedIds.length})
                </Button>
              )}
              <Button size="sm" variant="outline" onClick={() => setSelectedIds([])}>
                <X className="h-3.5 w-3.5" /> Clear Selection
              </Button>
            </div>
          )}
        </div>
        {loading ? (
          <PageSpinner label="Loading export history..." />
        ) : history.length === 0 ? (
          <p className="text-sm text-slate-500">No reports generated yet.</p>
        ) : (
          <div className="divide-y divide-slate-100">
            {history.map((item) => (
              <div key={item.id} className="py-3 flex items-center justify-between gap-4">
                <div className="flex items-center gap-3">
                  <input
                    type="checkbox"
                    aria-label={`Select ${item.file_name}`}
                    checked={selectedIds.includes(item.id)}
                    onChange={() =>
                      setSelectedIds((prev) =>
                        prev.includes(item.id)
                          ? prev.filter((id) => id !== item.id)
                          : [...prev, item.id]
                      )
                    }
                  />
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium text-slate-900">{item.file_name}</span>
                      <Badge tone={item.export_type === "excel" ? "success" : "info"}>
                        {item.export_type.toUpperCase()}
                      </Badge>
                    </div>
                    <p className="text-xs text-slate-500">
                      {item.row_count} record(s) • {new Date(item.created_at).toLocaleString()}
                    </p>
                  </div>
                </div>
                <Button size="sm" variant="outline" onClick={() => redownload(item)}>
                  <Download className="h-3.5 w-3.5" /> Download
                </Button>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
