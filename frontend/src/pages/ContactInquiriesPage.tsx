import { useCallback, useEffect, useState } from "react";
import { Download, RefreshCw } from "lucide-react";
import { Button, Card } from "@/components/ui";
import { useToast } from "@/hooks/useToast";
import { api, getErrorMessage } from "@/services/api";

interface ContactInquiry {
  id: string;
  created_at: string;
  name: string;
  email: string;
  phone?: string | null;
  organization?: string | null;
  topic: string;
  message: string;
}

interface ContactInquiryResponse {
  items: ContactInquiry[];
  chat_messages: ChatbotQuestion[];
  spreadsheet_synced: boolean;
  spreadsheet_name: string;
}

interface ChatbotQuestion {
  id: string;
  created_at: string;
  question: string;
}

export function ContactInquiriesPage() {
  const { notify } = useToast();
  const [items, setItems] = useState<ContactInquiry[]>([]);
  const [chatMessages, setChatMessages] = useState<ChatbotQuestion[]>([]);
  const [spreadsheetSynced, setSpreadsheetSynced] = useState(true);
  const [loading, setLoading] = useState(true);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState("");

  const loadInquiries = useCallback(async () => {
    try {
      const { data } = await api.get<ContactInquiryResponse>("/contact/inquiries");
      setItems(data.items);
      setChatMessages(data.chat_messages);
      setSpreadsheetSynced(data.spreadsheet_synced);
      setError("");
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadInquiries();
    const timer = window.setInterval(() => void loadInquiries(), 30_000);
    return () => window.clearInterval(timer);
  }, [loadInquiries]);

  const downloadWorkbook = async () => {
    setDownloading(true);
    try {
      const { data } = await api.get("/contact/inquiries/export", {
        responseType: "blob",
      });
      const url = window.URL.createObjectURL(data);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "contact_inquiries.xlsx";
      anchor.click();
      window.URL.revokeObjectURL(url);
    } catch (requestError) {
      notify(getErrorMessage(requestError), "error");
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Customer messages</h1>
          <p className="mt-1 text-sm text-slate-600">
            Contact form submissions and FAQ assistant questions are saved locally and
            mirrored to the monitoring workbook.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" onClick={() => void loadInquiries()} loading={loading}>
            <RefreshCw className="h-4 w-4" /> Refresh
          </Button>
          <Button onClick={() => void downloadWorkbook()} loading={downloading}>
            <Download className="h-4 w-4" /> Download Excel
          </Button>
        </div>
      </div>

      {error && (
        <p role="alert" className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800">
          Could not load customer messages: {error}
        </p>
      )}
      {!spreadsheetSynced && (
        <p role="status" className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
          Messages are visible here, but the local Excel workbook could not be updated. Check that the export folder is writable.
        </p>
      )}

      <Card className="overflow-hidden">
        <h2 className="border-b border-slate-200 px-5 py-4 font-semibold text-slate-900">
          Contact form submissions
        </h2>
        {loading && items.length === 0 ? (
          <p className="p-6 text-sm text-slate-500">Loading messages…</p>
        ) : items.length === 0 ? (
          <p className="p-6 text-sm text-slate-500">No customer messages have arrived yet.</p>
        ) : (
          <div className="divide-y divide-slate-200">
            {items.map((item) => (
              <article key={item.id} className="space-y-3 p-5">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <h2 className="font-semibold text-slate-900">{item.name}</h2>
                    <a className="text-sm text-blue-700 hover:underline" href={`mailto:${item.email}`}>
                      {item.email}
                    </a>
                    {(item.phone || item.organization) && (
                      <p className="mt-1 text-xs text-slate-500">
                        {[item.phone, item.organization].filter(Boolean).join(" · ")}
                      </p>
                    )}
                  </div>
                  <div className="text-right">
                    <span className="rounded-full bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-800">
                      {item.topic}
                    </span>
                    <p className="mt-2 text-xs text-slate-500">
                      {new Date(item.created_at).toLocaleString()}
                    </p>
                  </div>
                </div>
                <p className="whitespace-pre-wrap break-words text-sm leading-6 text-slate-700">
                  {item.message}
                </p>
              </article>
            ))}
          </div>
        )}
      </Card>
      <Card className="overflow-hidden">
        <div className="border-b border-slate-200 px-5 py-4">
          <h2 className="font-semibold text-slate-900">FAQ assistant questions</h2>
          <p className="mt-1 text-xs text-slate-500">
            Customer questions are saved locally; chatbot answers are generated in the browser.
          </p>
        </div>
        {loading && chatMessages.length === 0 ? (
          <p className="p-6 text-sm text-slate-500">Loading questions…</p>
        ) : chatMessages.length === 0 ? (
          <p className="p-6 text-sm text-slate-500">No FAQ assistant questions have arrived yet.</p>
        ) : (
          <div className="divide-y divide-slate-200">
            {chatMessages.map((message) => (
              <article key={message.id} className="flex flex-wrap items-start justify-between gap-3 p-5">
                <p className="min-w-0 flex-1 whitespace-pre-wrap break-words text-sm leading-6 text-slate-700">
                  {message.question}
                </p>
                <time className="text-xs text-slate-500">
                  {new Date(message.created_at).toLocaleString()}
                </time>
              </article>
            ))}
          </div>
        )}
      </Card>
      <p className="text-xs text-slate-500">
        Inbox refreshes every 30 seconds. Workbook file:{" "}
        <code>storage/exports/contact_inquiries.xlsx</code>
      </p>
    </div>
  );
}
