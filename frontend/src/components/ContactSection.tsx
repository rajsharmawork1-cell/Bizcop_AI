import { useState } from "react";
import { api, getErrorMessage } from "@/services/api";

type ContactForm = {
  name: string;
  email: string;
  phone: string;
  organization: string;
  topic: string;
  message: string;
  privacy_notice_acknowledged: boolean;
};

const initialForm: ContactForm = {
  name: "",
  email: "",
  phone: "",
  organization: "",
  topic: "Product question",
  message: "",
  privacy_notice_acknowledged: false,
};

const fieldClass =
  "mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-100";

export function ContactSection() {
  const [form, setForm] = useState(initialForm);
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: "success" | "error"; text: string } | null>(
    null
  );

  const update = (key: keyof ContactForm, value: string | boolean) =>
    setForm((current) => ({ ...current, [key]: value }));

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSubmitting(true);
    setFeedback(null);
    try {
      const { data } = await api.post<{
        message: string;
        spreadsheet_synced: boolean;
      }>("/contact", form);
      setFeedback({
        kind: "success",
        text: data.spreadsheet_synced
          ? data.message
          : `${data.message} The monitoring workbook will be synchronized from the admin inbox.`,
      });
      setForm(initialForm);
    } catch (error) {
      setFeedback({ kind: "error", text: getErrorMessage(error) });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section id="contact" className="bg-white py-16 sm:py-20">
      <div className="mx-auto grid max-w-6xl gap-10 px-4 sm:px-6 lg:grid-cols-[0.8fr_1.2fr] lg:gap-16">
        <div>
          <p className="text-sm font-semibold text-blue-700">Contact</p>
          <h2 className="mt-3 text-3xl font-semibold tracking-tight text-slate-900">
            Tell us what you’re working on.
          </h2>
          <p className="mt-4 leading-7 text-slate-600">
            Questions about finding leads, reviewing websites, or setting up your team? Send a
            note and we’ll get back to you.
          </p>
          <p className="mt-4 text-sm leading-6 text-slate-500">
            Your message is saved in this installation’s configured database so the team can
            respond. We don’t send your details to a chatbot.
          </p>
        </div>

        <form onSubmit={submit} className="space-y-5 rounded-2xl border border-slate-200 p-5 sm:p-7">
          <div className="grid gap-5 sm:grid-cols-2">
            <label className="text-sm font-medium text-slate-700">
              Your name
              <input
                className={fieldClass}
                autoComplete="name"
                required
                minLength={2}
                maxLength={120}
                value={form.name}
                onChange={(event) => update("name", event.target.value)}
              />
            </label>
            <label className="text-sm font-medium text-slate-700">
              Work email
              <input
                className={fieldClass}
                type="email"
                autoComplete="email"
                required
                maxLength={254}
                value={form.email}
                onChange={(event) => update("email", event.target.value)}
              />
            </label>
            <label className="text-sm font-medium text-slate-700">
              Phone <span className="font-normal text-slate-400">(optional)</span>
              <input
                className={fieldClass}
                type="tel"
                autoComplete="tel"
                maxLength={40}
                value={form.phone}
                onChange={(event) => update("phone", event.target.value)}
              />
            </label>
            <label className="text-sm font-medium text-slate-700">
              Organization <span className="font-normal text-slate-400">(optional)</span>
              <input
                className={fieldClass}
                autoComplete="organization"
                maxLength={160}
                value={form.organization}
                onChange={(event) => update("organization", event.target.value)}
              />
            </label>
          </div>
          <label className="block text-sm font-medium text-slate-700">
            What can we help with?
            <select
              className={fieldClass}
              value={form.topic}
              onChange={(event) => update("topic", event.target.value)}
            >
              <option>Product question</option>
              <option>Setup and integrations</option>
              <option>Data or privacy question</option>
              <option>Something else</option>
            </select>
          </label>
          <label className="block text-sm font-medium text-slate-700">
            Message
            <textarea
              className={fieldClass}
              required
              minLength={10}
              maxLength={3000}
              rows={5}
              value={form.message}
              onChange={(event) => update("message", event.target.value)}
            />
          </label>
          <label className="flex items-start gap-2.5 text-sm leading-6 text-slate-600">
            <input
              className="mt-1 h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-600"
              type="checkbox"
              required
              checked={form.privacy_notice_acknowledged}
              onChange={(event) =>
                update("privacy_notice_acknowledged", event.target.checked)
              }
            />
            <span>
              I’ve read the{" "}
              <a className="font-medium text-blue-700 underline" href="/terms">
                terms and privacy notice
              </a>
              , and understand my details will be used to respond to this request.
            </span>
          </label>
          {feedback && (
            <p
              role="status"
              className={`text-sm ${feedback.kind === "success" ? "text-emerald-700" : "text-red-700"}`}
            >
              {feedback.text}
            </p>
          )}
          <button
            className="rounded-lg bg-blue-700 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-blue-800 disabled:cursor-not-allowed disabled:opacity-60"
            type="submit"
            disabled={submitting}
          >
            {submitting ? "Sending…" : "Send message"}
          </button>
        </form>
      </div>
    </section>
  );
}
