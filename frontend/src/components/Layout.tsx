import React, { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import {
  BarChart3,
  CheckCircle2,
  FileDown,
  GitBranch,
  Image as ImageIcon,
  LayoutDashboard,
  Menu,
  RefreshCw,
  Sparkles,
  TriangleAlert,
  X,
} from "lucide-react";
import type { HealthResponse } from "../types/api";

interface LayoutProps {
  health: HealthResponse | null;
  healthError: string | null;
  refreshing: boolean;
  onRefresh: () => void;
}

const NAV_ITEMS = [
  { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/decisions", label: "Decisions", icon: GitBranch, end: false },
  { to: "/request", label: "Decision Workspace", icon: Sparkles, end: true },
  { to: "/campaigns", label: "Campaign Performance", icon: BarChart3, end: true },
  { to: "/creative", label: "Creative Analysis", icon: ImageIcon, end: true },
  { to: "/reports", label: "Reports", icon: FileDown, end: true },
];

export const Layout: React.FC<LayoutProps> = ({
  health,
  healthError,
  refreshing,
  onRefresh,
}) => {
  const [mobileOpen, setMobileOpen] = useState(false);

  const navContent = (
    <nav aria-label="Primary navigation" className="flex-1 space-y-1 px-3 py-4">
      {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
        <NavLink
          key={to}
          to={to}
          end={end}
          onClick={() => setMobileOpen(false)}
          className={({ isActive }) =>
            `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
              isActive
                ? "bg-slate-800 text-white shadow-sm ring-1 ring-slate-700"
                : "text-slate-300 hover:bg-slate-800/60 hover:text-white"
            }`
          }
        >
          <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{label}</span>
        </NavLink>
      ))}
    </nav>
  );

  const connectionBadge = healthError ? (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-rose-200 bg-rose-50 px-2.5 py-1 text-xs font-medium text-rose-700">
      <TriangleAlert className="h-3.5 w-3.5" aria-hidden="true" />
      API Offline
    </span>
  ) : health?.status === "ok" ? (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-700">
      <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
      API Connected ({health.scored_case_count} cases)
    </span>
  ) : health ? (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-800">
      <TriangleAlert className="h-3.5 w-3.5" aria-hidden="true" />
      API Degraded
    </span>
  ) : (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-600">
      Checking API...
    </span>
  );

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 lg:flex">
      {/* Desktop sidebar */}
      <aside className="hidden lg:flex lg:w-64 lg:shrink-0 lg:flex-col bg-slate-900 text-white border-r border-slate-800">
        <div className="border-b border-slate-800 px-5 py-5">
          <p className="text-base font-semibold tracking-tight text-white">Campaign Intelligence</p>
          <p className="mt-1 text-xs text-slate-400">Evidence-driven marketing decisions.</p>
        </div>
        {navContent}
        <div className="border-t border-slate-800 px-5 py-4 text-xs text-slate-400">
          <p>Decision Engine: Deterministic + Validated</p>
          {health && <p className="mt-1">Cache: {health.creative_cache_entries} media entries</p>}
        </div>
      </aside>

      {/* Mobile slide-over drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-slate-950/60"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative z-10 flex w-72 flex-col bg-slate-900 text-white shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-800 px-5 py-4">
              <div>
                <p className="text-base font-semibold text-white">Campaign Intelligence</p>
                <p className="text-xs text-slate-400">Evidence-driven marketing decisions.</p>
              </div>
              <button
                type="button"
                aria-label="Close navigation menu"
                onClick={() => setMobileOpen(false)}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            {navContent}
          </aside>
        </div>
      )}

      {/* Main area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
          <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3 sm:px-6 lg:px-8">
            <div className="flex items-center gap-3">
              <button
                type="button"
                aria-label="Open navigation menu"
                onClick={() => setMobileOpen(true)}
                className="rounded-lg border border-slate-200 p-2 text-slate-600 hover:bg-slate-100 lg:hidden"
              >
                <Menu className="h-5 w-5" />
              </button>
              <div className="lg:hidden">
                <span className="text-sm font-semibold text-slate-900">Campaign Intelligence</span>
              </div>
            </div>
            <div className="flex items-center gap-3">
              {connectionBadge}
              <button
                type="button"
                onClick={onRefresh}
                disabled={refreshing}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 shadow-sm hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-slate-500 disabled:opacity-50"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} aria-hidden="true" />
                <span>Refresh</span>
              </button>
            </div>
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
};
