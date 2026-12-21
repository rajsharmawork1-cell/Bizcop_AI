import { ArrowLeft } from "lucide-react";
import { useLocation, useNavigate } from "react-router-dom";

const HISTORY_STORAGE_KEY = "bizscope_in_app_history";

export function recordInAppNavigation(routeKey: string, navType: "POP" | "PUSH" | "REPLACE"): void {
  try {
    const raw = sessionStorage.getItem(HISTORY_STORAGE_KEY);
    const stack: string[] = raw ? (JSON.parse(raw) as string[]) : [];
    if (navType === "POP") {
      if (stack.length > 1 && stack[stack.length - 2] === routeKey) {
        stack.pop();
      } else if (stack[stack.length - 1] !== routeKey) {
        stack.push(routeKey);
      }
    } else if (navType === "REPLACE") {
      if (stack.length > 0) {
        stack[stack.length - 1] = routeKey;
      } else {
        stack.push(routeKey);
      }
    } else {
      if (stack[stack.length - 1] !== routeKey) {
        stack.push(routeKey);
      }
    }
    sessionStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(stack.slice(-40)));
  } catch {
    // Ignore storage unavailability
  }
}

export function clearInAppNavigation(): void {
  try {
    sessionStorage.removeItem(HISTORY_STORAGE_KEY);
  } catch {
    // Ignore storage unavailability
  }
}

export function hasPreviousInAppRoute(): boolean {
  try {
    const raw = sessionStorage.getItem(HISTORY_STORAGE_KEY);
    const stack: string[] = raw ? (JSON.parse(raw) as string[]) : [];
    if (stack.length > 1) return true;
  } catch {
    // Fallback to browser router index check
  }
  const idx = (window.history.state as { idx?: number } | null)?.idx;
  return typeof idx === "number" && idx > 0;
}

export function BackButton({
  fallbackPath = "/dashboard",
  label = "Go Back",
  className = "",
}: {
  fallbackPath?: string;
  label?: string;
  className?: string;
}) {
  const navigate = useNavigate();
  const location = useLocation();

  const handleBack = () => {
    if (hasPreviousInAppRoute()) {
      navigate(-1);
      return;
    }
    if (location.pathname !== fallbackPath) {
      navigate(fallbackPath);
      return;
    }
    navigate("/dashboard");
  };

  return (
    <button
      type="button"
      onClick={handleBack}
      title={label}
      aria-label={label}
      className={`group relative inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-300 bg-white text-slate-700 hover:bg-slate-100 hover:text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500 transition-colors shrink-0 ${className}`}
    >
      <ArrowLeft className="h-4 w-4" aria-hidden="true" />
      <span
        role="tooltip"
        className="pointer-events-none absolute -top-8 left-1/2 -translate-x-1/2 whitespace-nowrap rounded bg-slate-900 px-2 py-0.5 text-[11px] font-medium text-white opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100"
      >
        {label}
      </span>
    </button>
  );
}
