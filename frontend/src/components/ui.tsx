import React from "react";
import { clsx } from "clsx";
import { Loader2 } from "lucide-react";

export function Card({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={clsx("rounded-lg border border-slate-200 bg-white", className)}>
      {children}
    </div>
  );
}

export function Button({
  children,
  variant = "primary",
  size = "md",
  loading = false,
  className,
  disabled,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "outline" | "danger" | "ghost";
  size?: "sm" | "md" | "lg";
  loading?: boolean;
}) {
  const variants = {
    primary: "bg-blue-600 text-white hover:bg-blue-700 border-transparent",
    secondary: "bg-slate-900 text-white hover:bg-slate-800 border-transparent",
    outline: "bg-white text-slate-700 hover:bg-slate-50 border-slate-300",
    danger: "bg-rose-600 text-white hover:bg-rose-700 border-transparent",
    ghost: "bg-transparent text-slate-600 hover:bg-slate-100 border-transparent",
  };
  const sizes = {
    sm: "px-3 py-1.5 text-xs",
    md: "px-4 py-2 text-sm",
    lg: "px-5 py-2.5 text-sm",
  };
  return (
    <button
      disabled={disabled || loading}
      className={clsx(
        "inline-flex items-center justify-center gap-2 rounded-lg border font-medium transition-colors disabled:opacity-50 disabled:cursor-not-allowed",
        variants[variant],
        sizes[size],
        className
      )}
      {...props}
    >
      {loading && <Loader2 className="h-4 w-4 animate-spin" />}
      {children}
    </button>
  );
}

export function Badge({
  children,
  tone = "neutral",
}: {
  children: React.ReactNode;
  tone?: "neutral" | "success" | "warning" | "danger" | "info";
}) {
  const tones = {
    neutral: "bg-slate-100 text-slate-700 border-slate-200",
    success: "bg-emerald-50 text-emerald-700 border-emerald-200",
    warning: "bg-amber-50 text-amber-800 border-amber-200",
    danger: "bg-rose-50 text-rose-700 border-rose-200",
    info: "bg-blue-50 text-blue-700 border-blue-200",
  };
  return (
    <span
      className={clsx(
        "inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium",
        tones[tone]
      )}
    >
      {children}
    </span>
  );
}

export function classificationTone(cls: string): "success" | "warning" | "danger" | "info" | "neutral" {
  if (cls === "HTTPS Website") return "success";
  if (cls === "HTTP Only") return "warning";
  if (cls === "No Website") return "info";
  if (["Website Unreachable", "DNS Error", "Server Error", "Redirect Error"].includes(cls)) return "danger";
  return "neutral";
}

export function severityTone(sev: string): "success" | "warning" | "danger" | "info" | "neutral" {
  if (sev === "Critical" || sev === "High") return "danger";
  if (sev === "Medium") return "warning";
  if (sev === "Low") return "info";
  return "neutral";
}

export function ScorePill({ score, label }: { score?: number | null; label?: string }) {
  if (score === undefined || score === null) {
    return <span className="text-xs text-slate-400">—</span>;
  }
  const capped = Math.max(0, Math.min(65, Math.round(score)));
  const color =
    capped >= 50
      ? "bg-emerald-50 text-emerald-700 border-emerald-200"
      : capped >= 30
      ? "bg-amber-50 text-amber-800 border-amber-200"
      : "bg-rose-50 text-rose-700 border-rose-200";
  return (
    <span className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-semibold ${color}`}>
      {label ? `${label}: ` : ""}
      {capped}% / 100%
    </span>
  );
}

export function PageSpinner({ label = "Loading..." }: { label?: string }) {
  return (
    <div className="flex flex-col items-center justify-center py-16 text-slate-500">
      <Loader2 className="h-7 w-7 animate-spin text-blue-600 mb-3" />
      <p className="text-sm">{label}</p>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <Card className="p-10 text-center">
      <h3 className="text-base font-semibold text-slate-900">{title}</h3>
      <p className="mt-1.5 text-sm text-slate-500 max-w-md mx-auto">{description}</p>
      {action && <div className="mt-5">{action}</div>}
    </Card>
  );
}
