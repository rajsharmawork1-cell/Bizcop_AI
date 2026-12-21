import React, { useEffect, useState } from "react";
import { Copy, Download, Mail, RefreshCw, Send, X } from "lucide-react";
import { api, getErrorMessage } from "@/services/api";
import { useToast } from "@/hooks/useToast";
import { Button, PageSpinner } from "@/components/ui";

interface EmailDraftResponse {
  business_id: string;
  business_name: string;
  smtp_configured: boolean;
  to_email: string;
  subject: string;
  body: string;
  highlights: string[];
}

interface SendEmailResponse {
  sent: boolean;
  mode: "smtp" | "download_and_mailto";
  message: string;
  attachment_export_id?: string | null;
  attachment_filename?: string | null;
}

export function EmailClientModal({
  businessId,
  businessName,
  onClose,
  onSent,
}: {
  businessId: string;
  businessName: string;
  onClose: () => void;
  onSent?: () => void;
}) {
  const { notify } = useToast();
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [smtpConfigured, setSmtpConfigured] = useState(false);
  const [toEmail, setToEmail] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [attachReport, setAttachReport] = useState(true);
  const [markContacted, setMarkContacted] = useState(true);
  const [preparedExport, setPreparedExport] = useState<{
    id: string;
    filename: string;
  } | null>(null);

  const loadDraft = async () => {
    setLoading(true);
    try {
      const res = await api.get<EmailDraftResponse>(`/ai/${businessId}/email-draft`);
      setSmtpConfigured(res.data.smtp_configured);
      setToEmail(res.data.to_email || "");
      setSubject(res.data.subject || "");
      setBody(res.data.body || "");
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadDraft();
  }, [businessId]);

  const downloadAttachment = async (exportId: string, filename: string) => {
    const res = await api.get(`/reports/download/${exportId}`, { responseType: "blob" });
    const url = window.URL.createObjectURL(new Blob([res.data]));
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    window.URL.revokeObjectURL(url);
  };

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!toEmail.trim()) {
      notify("Enter the client's email address.", "error");
      return;
    }
    setSending(true);
    try {
      const res = await api.post<SendEmailResponse>(`/ai/${businessId}/send-email`, {
        to_email: toEmail.trim(),
        subject: subject.trim(),
        body,
        attach_report: attachReport,
        mark_contacted: markContacted,
      });

      if (res.data.sent) {
        notify(res.data.message, "success");
        onSent?.();
        onClose();
      } else {
        if (res.data.attachment_export_id && res.data.attachment_filename) {
          setPreparedExport({
            id: res.data.attachment_export_id,
            filename: res.data.attachment_filename,
          });
          await downloadAttachment(
            res.data.attachment_export_id,
            res.data.attachment_filename
          );
        }
        notify(res.data.message, "info");
        const mailto = `mailto:${encodeURIComponent(toEmail.trim())}?subject=${encodeURIComponent(
          subject.trim()
        )}&body=${encodeURIComponent(body)}`;
        window.open(mailto, "_blank", "noopener,noreferrer");
      }
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setSending(false);
    }
  };

  const copyDraft = async () => {
    try {
      await navigator.clipboard.writeText(`Subject: ${subject}\n\n${body}`);
      notify("Email subject & body copied to clipboard", "success");
    } catch {
      notify("Could not copy automatically — select and copy text manually", "info");
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div className="w-full max-w-2xl rounded-2xl bg-white shadow-xl border border-slate-200 overflow-hidden max-h-[92vh] flex flex-col">
        <div className="flex items-center justify-between border-b border-slate-200 px-6 py-4">
          <div className="flex items-center gap-2">
            <Mail className="h-5 w-5 text-blue-600" />
            <div>
              <h2 className="text-base font-bold text-slate-900">
                Email Audit Report &amp; Ad Pitch — {businessName}
              </h2>
              <p className="text-xs text-slate-500">
                Tailored to their business category &amp; audit findings, with PDF report attached.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close email composer"
            className="text-slate-400 hover:text-slate-600"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {loading ? (
          <div className="p-8">
            <PageSpinner label="Drafting tailored client email..." />
          </div>
        ) : (
          <form onSubmit={handleSend} className="p-6 space-y-4 overflow-y-auto">
            {!smtpConfigured && (
              <div className="rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-800">
                <strong>Direct SMTP not configured yet:</strong> Clicking send will generate &amp; download the client&apos;s Audit Report PDF and open your default email app (`mailto:`) with this draft pre-filled so you can attach &amp; send immediately. (Add `SMTP_HOST` / `SMTP_USER` / `SMTP_PASSWORD` in `.env` for 1-click direct server sending.)
              </div>
            )}

            <div className="grid sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  Client Email (To) *
                </label>
                <input
                  type="email"
                  required
                  value={toEmail}
                  onChange={(e) => setToEmail(e.target.value)}
                  placeholder="client@business.com"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div className="flex items-end justify-end">
                <Button type="button" size="sm" variant="outline" onClick={loadDraft}>
                  <RefreshCw className="h-3.5 w-3.5" /> Regenerate Draft
                </Button>
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">
                Subject *
              </label>
              <input
                required
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">
                Email Message (Business &amp; Advertising Pitch) *
              </label>
              <textarea
                rows={11}
                required
                value={body}
                onChange={(e) => setBody(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm leading-relaxed"
              />
            </div>

            <div className="flex flex-wrap items-center gap-5 text-xs text-slate-700">
              <label className="inline-flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={attachReport}
                  onChange={(e) => setAttachReport(e.target.checked)}
                />
                Attach Client Audit Report PDF
              </label>
              {smtpConfigured && (
                <label className="inline-flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={markContacted}
                    onChange={(e) => setMarkContacted(e.target.checked)}
                  />
                  Mark Follow-up as Contacted
                </label>
              )}
            </div>

            {preparedExport && (
              <div className="flex items-center justify-between rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
                <span>Report ready: <strong>{preparedExport.filename}</strong></span>
                <button
                  type="button"
                  onClick={() => void downloadAttachment(preparedExport.id, preparedExport.filename)}
                  className="inline-flex items-center gap-1 font-semibold underline"
                >
                  <Download className="h-3.5 w-3.5" /> Re-download PDF
                </button>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100">
              <Button type="button" size="sm" variant="outline" onClick={copyDraft}>
                <Copy className="h-3.5 w-3.5" /> Copy Draft
              </Button>
              <div className="flex items-center gap-2">
                <Button type="button" size="sm" variant="outline" onClick={onClose}>
                  Close
                </Button>
                <Button type="submit" loading={sending}>
                  <Send className="h-3.5 w-3.5" />{" "}
                  {smtpConfigured
                    ? "Send Email + PDF Report"
                    : "Download PDF & Open Mail App"}
                </Button>
              </div>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
