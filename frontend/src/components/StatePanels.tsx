import React from "react";
import { AlertCircle, Inbox, Loader2 } from "lucide-react";

export const LoadingPanel: React.FC<{ label?: string }> = ({ label = "Loading verified campaign data..." }) => (
  <div
    role="status"
    aria-live="polite"
    className="flex flex-col items-center justify-center rounded-xl border border-slate-200 bg-white p-12 text-center shadow-sm"
  >
    <Loader2 className="h-7 w-7 animate-spin text-slate-600" aria-hidden="true" />
    <p className="mt-3 text-sm font-medium text-slate-700">{label}</p>
  </div>
);

export const ErrorBanner: React.FC<{
  title?: string;
  message: string;
  details?: string[];
  onRetry?: () => void;
}> = ({ title = "Unable to load data", message, details = [], onRetry }) => (
  <div
    role="alert"
    className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-rose-900 shadow-sm"
  >
    <div className="flex items-start gap-3">
      <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <h3 className="text-sm font-semibold">{title}</h3>
        <p className="mt-1 text-sm text-rose-800">{message}</p>
        {details.length > 0 && (
          <ul className="mt-2 list-disc space-y-1 pl-5 text-xs text-rose-800">
            {details.map((d, i) => (
              <li key={i}>{d}</li>
            ))}
          </ul>
        )}
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="mt-3 inline-flex items-center rounded-lg border border-rose-300 bg-white px-3 py-1.5 text-xs font-medium text-rose-800 hover:bg-rose-100 focus:outline-none focus:ring-2 focus:ring-rose-500"
          >
            Try again
          </button>
        )}
      </div>
    </div>
  </div>
);

export const EmptyPanel: React.FC<{
  title: string;
  description: string;
  action?: React.ReactNode;
}> = ({ title, description, action }) => (
  <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center">
    <Inbox className="h-8 w-8 text-slate-400" aria-hidden="true" />
    <h3 className="mt-3 text-sm font-semibold text-slate-900">{title}</h3>
    <p className="mt-1 max-w-md text-sm text-slate-500">{description}</p>
    {action && <div className="mt-4">{action}</div>}
  </div>
);

export const KpiCard: React.FC<{
  label: string;
  value: string;
  sublabel?: string;
  accent?: "default" | "emerald" | "rose" | "sky" | "violet";
}> = ({ label, value, sublabel, accent = "default" }) => {
  const accentText: Record<string, string> = {
    default: "text-slate-900",
    emerald: "text-emerald-700",
    rose: "text-rose-700",
    sky: "text-sky-700",
    violet: "text-violet-700",
  };
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <p className="text-xs font-medium uppercase tracking-wider text-slate-500">{label}</p>
      <p className={`mt-2 text-2xl font-semibold tracking-tight ${accentText[accent]}`}>{value}</p>
      {sublabel && <p className="mt-1 text-xs text-slate-500">{sublabel}</p>}
    </div>
  );
};
