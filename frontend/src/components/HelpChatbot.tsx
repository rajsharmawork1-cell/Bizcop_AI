import { useState } from "react";
import { Bot, X } from "lucide-react";
import { Link } from "react-router-dom";
import { api, getErrorMessage } from "@/services/api";

const answers: Array<{ keywords: string[]; answer: string }> = [
  {
    keywords: ["what", "bizscope", "do", "platform", "tool"],
    answer:
      "BizScope helps teams find and review local businesses. You can import records or search available providers, then inspect website, security, SEO and social signals in one place.",
  },
  {
    keywords: ["find", "search", "lead", "business", "google", "maps", "location"],
    answer:
      "Open Discover to search by area and business category. Google Places requires an operator-configured API key; without it, discovery can use OpenStreetMap or an uploaded CSV. Results depend on each provider’s coverage.",
  },
  {
    keywords: ["score", "65", "rating"],
    answer:
      "Scores summarize observed signals, not a guarantee of business quality or sales potential. The displayed technical and digital-presence scores are capped at 65 out of 100.",
  },
  {
    keywords: ["https", "ssl", "security", "website", "audit", "seo"],
    answer:
      "A website audit checks reachability, HTTPS and certificate details, selected security headers, and basic SEO signals. Each result is an automated snapshot; review the evidence before acting on it.",
  },
  {
    keywords: ["email", "contact", "outreach", "send"],
    answer:
      "BizScope can prepare a personalized outreach draft from recorded audit details. Check the recipient, facts and message yourself before sending; email delivery depends on your configured email setup.",
  },
  {
    keywords: ["data", "privacy", "database", "storage"],
    answer:
      "The default setup stores application data in a local SQLite database. Questions sent to this FAQ assistant are recorded for platform administrators. Administrators can configure other database providers, so check with your workspace administrator about where your installation stores data.",
  },
  {
    keywords: ["account", "employee", "admin", "team", "access", "login"],
    answer:
      "Workspace access is managed by your administrator. They can create accounts, assign roles and permissions, and suspend access. If you’re locked out, contact your organization administrator.",
  },
  {
    keywords: ["price", "pricing", "payment", "plan"],
    answer:
      "Plan and payment details depend on how your organization has deployed BizScope. Contact the team through the form on this page for current information.",
  },
  {
    keywords: ["law", "terms", "legal", "contract", "dpdp"],
    answer:
      "The Terms page contains an India-focused draft covering electronic records, data handling and use of the service. It is informational and should be reviewed by qualified Indian counsel before production use.",
  },
];

function answerQuestion(question: string): string {
  const normalized = question.toLowerCase();
  const match = answers.find(({ keywords }) => keywords.some((word) => normalized.includes(word)));
  return (
    match?.answer ??
    "I can help with discovery, scores, website audits, outreach drafts, accounts, and data handling. For a person’s help, use the contact form on this page."
  );
}

export function HelpChatbot() {
  const [open, setOpen] = useState(false);
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState<Array<{ question: string; answer: string }>>([]);
  const [savingQuestion, setSavingQuestion] = useState(false);
  const [saveStatus, setSaveStatus] = useState("");

  const ask = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const text = question.trim();
    if (!text || savingQuestion) return;
    setMessages((current) => [...current, { question: text, answer: answerQuestion(text) }]);
    setQuestion("");
    setSavingQuestion(true);
    setSaveStatus("");
    try {
      const { data } = await api.post<{ spreadsheet_synced: boolean }>(
        "/contact/chat-messages",
        { question: text }
      );
      if (!data.spreadsheet_synced) {
        setSaveStatus(
          "Your question was recorded, but the monitoring workbook could not be updated yet."
        );
      }
    } catch (error) {
      setSaveStatus(
        `Your answer is shown, but the question could not be saved: ${getErrorMessage(error)}`
      );
    } finally {
      setSavingQuestion(false);
    }
  };

  return (
    <aside className="fixed bottom-4 right-4 z-40 sm:bottom-6 sm:right-6" aria-label="Help chat">
      {open && (
        <section
          className="mb-3 flex h-[min(34rem,calc(100vh-7rem))] w-[min(23rem,calc(100vw-2rem))] flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl"
          aria-labelledby="help-chat-title"
        >
          <header className="flex items-start justify-between border-b border-slate-200 p-4">
            <div>
              <h2 id="help-chat-title" className="font-semibold text-slate-900">
                BizScope assistant
              </h2>
              <p className="mt-1 text-xs text-slate-500">
                Questions are saved for platform administrators and mirrored to a local workbook.
                Don’t include sensitive information.{" "}
                <Link className="text-blue-700 underline" to="/terms">
                  Terms and privacy notice
                </Link>
              </p>
            </div>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="rounded-md p-1 text-slate-500 hover:bg-slate-100"
              aria-label="Close help chat"
            >
              <X className="h-4 w-4" />
            </button>
          </header>
          <div className="flex-1 space-y-4 overflow-y-auto p-4" aria-live="polite">
            <p className="max-w-[90%] rounded-xl bg-slate-100 p-3 text-sm leading-6 text-slate-700">
              Hi. Ask me about finding businesses, scores, website checks, or using your workspace.
              I’m an FAQ helper, so I won’t make changes to your account.
            </p>
            {messages.map((message, index) => (
              <div key={`${index}-${message.question}`} className="space-y-3">
                <p className="ml-auto max-w-[90%] rounded-xl bg-blue-700 p-3 text-sm leading-6 text-white">
                  {message.question}
                </p>
                <p className="max-w-[90%] rounded-xl bg-slate-100 p-3 text-sm leading-6 text-slate-700">
                  {message.answer}
                </p>
              </div>
            ))}
          </div>
          <form onSubmit={ask} className="flex gap-2 border-t border-slate-200 p-3">
            <label className="sr-only" htmlFor="help-chat-question">
              Ask a question
            </label>
            <input
              id="help-chat-question"
              className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-blue-600"
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              placeholder="Type a question"
              maxLength={300}
              disabled={savingQuestion}
            />
            <button
              type="submit"
              className="rounded-lg bg-blue-700 px-3 py-2 text-sm font-medium text-white hover:bg-blue-800"
              disabled={savingQuestion}
            >
              {savingQuestion ? "Saving…" : "Ask"}
            </button>
          </form>
          {saveStatus && (
            <p role="status" className="border-t border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
              {saveStatus}
            </p>
          )}
        </section>
      )}
      <button
        type="button"
        onClick={() => setOpen((current) => !current)}
        className="ml-auto flex h-14 w-14 items-center justify-center rounded-full bg-blue-700 text-white shadow-lg transition hover:bg-blue-800 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-700"
        aria-expanded={open}
        aria-label={open ? "Close BizScope assistant" : "Open BizScope assistant"}
        title="BizScope assistant"
      >
        {open ? <X className="h-6 w-6" /> : <Bot className="h-7 w-7" />}
      </button>
    </aside>
  );
}
