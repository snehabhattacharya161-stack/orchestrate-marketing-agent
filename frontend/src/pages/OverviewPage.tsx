import React, { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiClient, ApiError } from "../api/client";
import { EmptyPanel, ErrorBanner, KpiCard, LoadingPanel } from "../components/StatePanels";
import { formatCount, formatCurrency, formatShortObjective } from "../lib/format";
import type { PortfolioSummaryResponse } from "../types/api";

const STATUS_COLORS: Record<string, string> = {
  optimal: "#059669",
  feasible_suboptimal: "#d97706",
  infeasible: "#e11d48",
};

const OBJ_COLORS = ["#0284c7", "#0d9488", "#6366f1"];

export const OverviewPage: React.FC<{ refreshKey: number }> = ({ refreshKey }) => {
  const [summary, setSummary] = useState<PortfolioSummaryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ message: string; details: string[] } | null>(null);
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    apiClient
      .getPortfolioSummary(controller.signal)
      .then((res) => {
        setSummary(res);
      })
      .catch((err: unknown) => {
        if ((err as Error).name === "AbortError") return;
        const apiErr = err instanceof ApiError ? err : null;
        setError({
          message: err instanceof Error ? err.message : "Failed to load portfolio summary.",
          details: apiErr?.details ?? [],
        });
      })
      .finally(() => {
        setLoading(false);
      });
    return () => controller.abort();
  }, [refreshKey, reloadToken]);

  if (loading) return <LoadingPanel label="Loading 500-case portfolio overview..." />;
  if (error) {
    return (
      <ErrorBanner
        title="Portfolio overview unavailable"
        message={error.message}
        details={error.details}
        onRetry={() => setReloadToken((n) => n + 1)}
      />
    );
  }
  if (!summary || summary.total_requests === 0) {
    return (
      <EmptyPanel
        title="No portfolio decisions found"
        description="Run the decision pipeline to populate validated portfolio allocations."
      />
    );
  }

  const fundingChartData = Object.entries(summary.decision_status_breakdown).map(([name, value]) => ({
    name: name.replace(/_/g, " "),
    rawKey: name,
    value,
  }));

  const objectiveChartData = Object.entries(summary.objective_distribution).map(([key, value]) => ({
    name: formatShortObjective(key),
    value,
  }));

  const budgetChartData = [
    { name: "Allocated USD", amount: summary.total_allocated_budget_usd, fill: "#059669" },
    { name: "Unallocated USD", amount: summary.total_unallocated_budget_usd, fill: "#94a3b8" },
  ];

  const topCampaigns = [...summary.funding_by_campaign]
    .sort((a, b) => b.total_allocated_usd - a.total_allocated_usd)
    .slice(0, 10)
    .map((c) => ({
      campaign: c.campaign_id.replace("campaign_", "C"),
      allocated: c.total_allocated_usd,
      unallocated: c.total_unallocated_usd,
    }));

  const confirmedOnly = summary.outcome_evidence_breakdown.cases_with_confirmed_only_metrics ?? 0;
  const withProjected = summary.outcome_evidence_breakdown.cases_with_projected_metrics ?? 0;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Portfolio Overview</h1>
        <p className="mt-1 text-sm text-slate-600">
          Validated budget allocation across {formatCount(summary.total_requests)} marketing requests.
          Confirmed historical metrics and projected outcomes are tracked separately.
        </p>
      </div>

      {/* Primary KPIs */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Total Requests"
          value={formatCount(summary.total_requests)}
          sublabel={`${formatCount(summary.funded_requests)} funded · ${formatCount(summary.infeasible_requests)} infeasible`}
        />
        <KpiCard
          label="Total Budget"
          value={formatCurrency(summary.total_budget_usd)}
          sublabel={`${formatCount(summary.funding_by_campaign.length)} campaigns`}
        />
        <KpiCard
          label="Allocated Budget"
          value={formatCurrency(summary.total_allocated_budget_usd)}
          sublabel={`${((summary.total_allocated_budget_usd / summary.total_budget_usd) * 100).toFixed(1)}% utilization`}
          accent="emerald"
        />
        <KpiCard
          label="Unallocated Budget"
          value={formatCurrency(summary.total_unallocated_budget_usd)}
          sublabel="Preserved from caps or infeasible cases"
        />
      </div>

      {/* Confirmed vs Projected Evidence Split */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <KpiCard
          label="Funded Cases"
          value={formatCount(summary.funded_requests)}
          sublabel="All allocations passed IndependentValidator"
          accent="emerald"
        />
        <KpiCard
          label="Confirmed-Only Cases"
          value={formatCount(confirmedOnly)}
          sublabel="Evaluated strictly on settled confirmed outcomes"
          accent="sky"
        />
        <KpiCard
          label="Projected-Metric Cases"
          value={formatCount(withProjected)}
          sublabel="Explicit reservation/fixed-block projections (labeled separately)"
          accent="violet"
        />
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-sm font-semibold text-slate-900">Decision Status Distribution</h2>
          <div className="mt-4 h-64">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={fundingChartData} dataKey="value" nameKey="name" innerRadius={55} outerRadius={85} paddingAngle={3}>
                  {fundingChartData.map((entry) => (
                    <Cell key={entry.rawKey} fill={STATUS_COLORS[entry.rawKey] ?? "#64748b"} />
                  ))}
                </Pie>
                <Tooltip formatter={(v: number) => [formatCount(v), "Cases"]} />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <div className="mt-2 flex flex-wrap justify-center gap-4 text-xs text-slate-600">
            {fundingChartData.map((d) => (
              <span key={d.rawKey} className="inline-flex items-center gap-1.5">
                <span
                  className="h-2.5 w-2.5 rounded-full"
                  style={{ backgroundColor: STATUS_COLORS[d.rawKey] ?? "#64748b" }}
                />
                {d.name}: <strong>{formatCount(d.value)}</strong>
              </span>
            ))}
          </div>
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-sm font-semibold text-slate-900">Objective Distribution</h2>
          <div className="mt-4 h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={objectiveChartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="name" tick={{ fontSize: 12, fill: "#475569" }} />
                <YAxis tick={{ fontSize: 12, fill: "#475569" }} />
                <Tooltip formatter={(v: number) => [formatCount(v), "Requests"]} />
                <Bar dataKey="value" radius={[6, 6, 0, 0]}>
                  {objectiveChartData.map((_, idx) => (
                    <Cell key={idx} fill={OBJ_COLORS[idx % OBJ_COLORS.length]} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-sm font-semibold text-slate-900">Budget Allocation Overview</h2>
          <div className="mt-4 h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={budgetChartData} layout="vertical" margin={{ left: 20 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis type="number" tick={{ fontSize: 12, fill: "#475569" }} />
                <YAxis type="category" dataKey="name" width={120} tick={{ fontSize: 12, fill: "#475569" }} />
                <Tooltip formatter={(v: number) => [formatCurrency(v), "Amount"]} />
                <Bar dataKey="amount" radius={[0, 6, 6, 0]}>
                  {budgetChartData.map((entry, idx) => (
                    <Cell key={idx} fill={entry.fill} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-sm font-semibold text-slate-900">Top 10 Campaigns by Allocated Budget</h2>
          <div className="mt-4 h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={topCampaigns}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="campaign" tick={{ fontSize: 12, fill: "#475569" }} />
                <YAxis tick={{ fontSize: 12, fill: "#475569" }} />
                <Tooltip formatter={(v: number) => formatCurrency(v)} />
                <Bar dataKey="allocated" stackId="a" name="Allocated" fill="#059669" />
                <Bar dataKey="unallocated" stackId="a" name="Unallocated" fill="#cbd5e1" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>
      </div>
    </div>
  );
};
