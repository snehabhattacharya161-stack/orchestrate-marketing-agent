import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Info } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiClient, ApiError } from "../api/client";
import { ErrorBanner, LoadingPanel } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";
import { formatCount, formatCurrency, formatShortObjective } from "../lib/format";
import type { DecisionListResponse, PortfolioSummaryResponse } from "../types/api";

export const CampaignPerformancePage: React.FC<{ refreshKey: number }> = ({ refreshKey }) => {
  const navigate = useNavigate();
  const [summary, setSummary] = useState<PortfolioSummaryResponse | null>(null);
  const [selectedCampaign, setSelectedCampaign] = useState<string>("");
  const [campaignCases, setCampaignCases] = useState<DecisionListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [casesLoading, setCasesLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    apiClient
      .getPortfolioSummary(controller.signal)
      .then((res) => {
        setSummary(res);
        if (!selectedCampaign && res.funding_by_campaign.length > 0) {
          setSelectedCampaign(res.funding_by_campaign[0].campaign_id);
        }
      })
      .catch((err: unknown) => {
        if ((err as Error).name === "AbortError") return;
        setError(err instanceof ApiError || err instanceof Error ? err.message : "Failed to load campaigns.");
      })
      .finally(() => setLoading(false));
    return () => controller.abort();
  }, [refreshKey]);

  useEffect(() => {
    if (!selectedCampaign) return;
    const controller = new AbortController();
    setCasesLoading(true);
    apiClient
      .listDecisions({ campaign_id: selectedCampaign, limit: 100 }, controller.signal)
      .then((res) => setCampaignCases(res))
      .catch(() => setCampaignCases(null))
      .finally(() => setCasesLoading(false));
    return () => controller.abort();
  }, [selectedCampaign, refreshKey]);

  if (loading) return <LoadingPanel label="Loading campaign funding breakdown..." />;
  if (error) return <ErrorBanner title="Campaign data unavailable" message={error} />;
  if (!summary) return null;

  const chartData = summary.funding_by_campaign.map((c) => ({
    name: c.campaign_id.replace("campaign_", "C"),
    allocated: c.total_allocated_usd,
    unallocated: c.total_unallocated_usd,
  }));

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Campaign Performance &amp; Funding</h1>
        <p className="mt-1 text-sm text-slate-600">
          Budget utilization and decision status across all {summary.funding_by_campaign.length} campaigns.
        </p>
      </div>

      <div className="flex items-start gap-2.5 rounded-xl border border-sky-200 bg-sky-50 p-4 text-xs text-sky-900">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-700" aria-hidden="true" />
        <p>
          <strong>Data scope note:</strong> The portfolio API reports aggregate request counts, funded vs. infeasible counts,
          and allocated/unallocated USD per campaign. Because each case measures distinct qualifying events, currencies/objectives,
          or projected vs. confirmed metrics, cross-case blended CPA/ROAS is intentionally not fabricated. Select a campaign row below to inspect its individual case metrics.
        </p>
      </div>

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <h2 className="text-sm font-semibold text-slate-900">Budget Utilization Across Campaigns (USD)</h2>
        <div className="mt-4 h-72">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis dataKey="name" tick={{ fontSize: 11, fill: "#475569" }} />
              <YAxis tick={{ fontSize: 12, fill: "#475569" }} />
              <Tooltip formatter={(v: number) => formatCurrency(v)} />
              <Bar dataKey="allocated" stackId="a" name="Allocated USD" fill="#059669" />
              <Bar dataKey="unallocated" stackId="a" name="Unallocated USD" fill="#cbd5e1" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm lg:col-span-2">
          <div className="border-b border-slate-200 px-5 py-4">
            <h2 className="text-sm font-semibold text-slate-900">Campaign Funding Breakdown</h2>
          </div>
          <div className="max-h-[480px] overflow-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="sticky top-0 bg-slate-50">
                <tr className="text-left text-xs font-semibold uppercase tracking-wider text-slate-500">
                  <th className="px-4 py-3">Campaign</th>
                  <th className="px-4 py-3">Cases</th>
                  <th className="px-4 py-3">Funded</th>
                  <th className="px-4 py-3">Total Budget</th>
                  <th className="px-4 py-3">Allocated</th>
                  <th className="px-4 py-3">Utilization</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {summary.funding_by_campaign.map((c) => {
                  const util = c.total_budget_usd > 0 ? (c.total_allocated_usd / c.total_budget_usd) * 100 : 0;
                  const active = c.campaign_id === selectedCampaign;
                  return (
                    <tr
                      key={c.campaign_id}
                      onClick={() => setSelectedCampaign(c.campaign_id)}
                      className={`cursor-pointer ${active ? "bg-sky-50/70" : "hover:bg-slate-50"}`}
                    >
                      <td className="px-4 py-3">
                        <div className="font-mono text-xs font-semibold text-slate-900">{c.campaign_id}</div>
                        <div className="text-xs text-slate-500">{c.campaign_title ?? ""}</div>
                      </td>
                      <td className="px-4 py-3 text-slate-700">{formatCount(c.request_count)}</td>
                      <td className="px-4 py-3 text-emerald-700">
                        {formatCount(c.funded_count)} / {formatCount(c.request_count)}
                      </td>
                      <td className="px-4 py-3 text-slate-700">{formatCurrency(c.total_budget_usd)}</td>
                      <td className="px-4 py-3 font-medium text-emerald-700">{formatCurrency(c.total_allocated_usd)}</td>
                      <td className="px-4 py-3 text-slate-600">{util.toFixed(1)}%</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-sm font-semibold text-slate-900">
            Requests in {selectedCampaign || "Selected Campaign"}
          </h2>
          {casesLoading ? (
            <p className="mt-4 text-xs text-slate-500">Loading campaign cases...</p>
          ) : campaignCases && campaignCases.items.length > 0 ? (
            <ul className="mt-3 max-h-[420px] space-y-2 overflow-y-auto pr-1">
              {campaignCases.items.map((item) => (
                <li key={item.case_id}>
                  <button
                    type="button"
                    onClick={() => navigate(`/decisions/${item.case_id}`)}
                    className="w-full rounded-lg border border-slate-200 p-3 text-left text-xs hover:border-slate-300 hover:bg-slate-50"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono font-semibold text-sky-700">{item.case_id}</span>
                      <StatusBadge variant={item.status} />
                    </div>
                    <p className="mt-1 text-slate-600">
                      {formatShortObjective(item.objective)} · Allocated {formatCurrency(item.allocated_budget_usd)}
                    </p>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-4 text-xs text-slate-500">Select a campaign to view its requests.</p>
          )}
        </section>
      </div>
    </div>
  );
};
