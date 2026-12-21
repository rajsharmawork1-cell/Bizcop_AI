import React, { useState } from "react";
import { PhoneCall, X } from "lucide-react";
import { api } from "@/services/api";

interface ClientReachedModalProps {
  businessId: string;
  businessName: string;
  isOpen: boolean;
  onClose: () => void;
  onSaved?: () => void;
}

const CONTACT_METHODS = ["Phone Call", "WhatsApp", "Email", "In Person", "Other"];
const CONTACT_OUTCOMES = [
  "Connected",
  "No Answer",
  "Call Back Requested",
  "Interested",
  "Not Interested",
  "Wrong Contact",
];

export const ClientReachedModal: React.FC<ClientReachedModalProps> = ({
  businessId,
  businessName,
  isOpen,
  onClose,
  onSaved,
}) => {
  const [contactMethod, setContactMethod] = useState("Phone Call");
  const [contactOutcome, setContactOutcome] = useState("");
  const [contactedAt, setContactedAt] = useState(() => {
    const now = new Date();
    now.setMinutes(now.getMinutes() - now.getTimezoneOffset());
    return now.toISOString().slice(0, 16);
  });
  const [contactNotes, setContactNotes] = useState("");
  const [followUpDate, setFollowUpDate] = useState("");
  const [nextAction, setNextAction] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!isOpen) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!contactOutcome) {
      setError("Please select a valid contact outcome.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await api.post(`/leads/businesses/${businessId}/interactions`, {
        contact_method: contactMethod,
        contact_outcome: contactOutcome,
        contacted_at: contactedAt ? new Date(contactedAt).toISOString() : undefined,
        contact_notes: contactNotes.trim() || undefined,
        follow_up_date: followUpDate ? new Date(followUpDate).toISOString() : undefined,
        next_action: nextAction.trim() || undefined,
      });
      onSaved?.();
      onClose();
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Failed to record client interaction.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white p-6 shadow-xl">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <PhoneCall className="h-5 w-5 text-orange-600" />
            <h3 className="text-lg font-semibold text-slate-900">
              Client Reached — {businessName}
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {error && (
          <div className="mb-4 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Contact Method
              </label>
              <select
                value={contactMethod}
                onChange={(e) => setContactMethod(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                {CONTACT_METHODS.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Contact Outcome *
              </label>
              <select
                value={contactOutcome}
                onChange={(e) => setContactOutcome(e.target.value)}
                required
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                <option value="">Select outcome...</option>
                {CONTACT_OUTCOMES.map((o) => (
                  <option key={o} value={o}>
                    {o}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              Contact Date & Time
            </label>
            <input
              type="datetime-local"
              value={contactedAt}
              onChange={(e) => setContactedAt(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              Discussion Notes
            </label>
            <textarea
              rows={3}
              value={contactNotes}
              onChange={(e) => setContactNotes(e.target.value)}
              placeholder="Summary of conversation, client requirements, objections..."
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Next Follow-Up Date
              </label>
              <input
                type="datetime-local"
                value={followUpDate}
                onChange={(e) => setFollowUpDate(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Next Action
              </label>
              <input
                type="text"
                value={nextAction}
                onChange={(e) => setNextAction(e.target.value)}
                placeholder="e.g., Send proposal, Call back"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="rounded-lg bg-orange-600 px-4 py-2 text-sm font-medium text-white hover:bg-orange-700 disabled:opacity-50"
            >
              {saving ? "Saving..." : "Save Interaction"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
