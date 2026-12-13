import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ChevronLeft, ChevronRight, Search } from "lucide-react";
import { apiClient, ApiError } from "../api/client";
import { EmptyPanel, ErrorBanner, LoadingPanel } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";
import { formatCurrency, formatShortObjective } from "../lib/format";
import type {
  CampaignFundingSummary,
  DecisionListResponse,
  ObjectiveType,
} from "../types/api";

const PAGE_SIZE = 20;

export const DecisionsPage: React.FC<{ refreshKey: number }> = ({ refreshKey }) => {
  const navigate = useNavigate();
  const [data, setData] = useState<DecisionListResponse | null>(null);
  const [campaigns, setCampaigns] = useState<CampaignFundingSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [offset, setOffset] = useState(0);
  const [fundedFilter, setFundedFilter] = useState<"all" | "true" | "false">("all");
  const [objectiveFilter, setObjectiveFilter] = useState<ObjectiveType | "">("");
  const [campaignFilter, setCampaignFilter] = useState("");
  const [caseSearch, setCaseSearch] = useState("");
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    apiClient
      .getPortfolioSummary(controller.signal)
      .then((res) => setCampaigns(res.funding_by_campaign))
      .catch(() => undefined);
    return () => controller.abort();
  }, [refreshKey]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    apiClient
      .listDecisions(
        {
          limit: PAGE_SIZE,
          offset,
          funded: fundedFilter,
          objective: objectiveFilter,
          campaign_id: campaignFilter || undefined,
        },
        controller.signal
      )
      .then((res) => setData(res))
      .catch((err: unknown) => {
        if ((err as Error).name === "AbortError") return;
        setError(err instanceof ApiError || err instanceof Error ? err.message : "Failed to load decisions.");
      })
      .finally(() => setLoading(false));
    return () => controller.abort();
  }, [offset, fundedFilter, objectiveFilter, campaignFilter, refreshKey, reloadToken]);

  const handleCaseSearch = (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = caseSearch.trim();
    if (cleaned) {
      navigate(`/decisions/${encodeURIComponent(cleaned)}`);
    }
  };

  const total = data?.total ?? 0;
  const startRow = total === 0 ? 0 : offset + 1;
  const endRow = Math.min(offset + PAGE_SIZE, total);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Decisions Explorer</h1>
          <p className="mt-1 text-sm text-slate-600">
            Browse server-paginated scored requests, filter by funding outcome or objective, and inspect full validation trails.
          </p>
        </div>

        <form onSubmit={handleCaseSearch} className="flex items-center gap-2">
          <label htmlFor="case-id-lookup" className="sr-only">
            Jump to case ID
          </label>
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" aria-hidden="true" />
            <input
              id="case-id-lookup"
              type="text"
              value={caseSearch}
              onChange={(e) => setCaseSearch(e.target.value)}
              placeholder="Jump to case_id (e.g. case_36)"
              className="w-56 rounded-lg border border-slate-300 bg-white py-2 pl-9 pr-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-slate-500 focus:outline-none focus:ring-1 focus:ring-slate-500"
            />
          </div>
          <button
            type="submit"
            className="rounded-lg bg-slate-900 px-3.5 py-2 text-sm font-medium text-white hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-slate-500"
          >
            Open
          </button>
        </form>
      </div>

      {/* Filters */}
      <div className="grid grid-cols-1 gap-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm sm:grid-cols-3">
        <div>
          <label htmlFor="filter-funded" className="block text-xs font-medium text-slate-600">
            Funding Status
          </label>
          <select
            id="filter-funded"
            value={fundedFilter}
            onChange={(e) => {
              setFundedFilter(e.target.value as "all" | "true" | "false");
              setOffset(0);
            }}
            className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-slate-500 focus:outline-none"
          >
            <option value="all">All requests</option>
            <option value="true">Funded only</option>
            <option value="false">Infeasible / Unfunded</option>
          </select>
        </div>

        <div>
          <label htmlFor="filter-objective" className="block text-xs font-medium text-slate-600">
            Primary Objective
          </label>
          <select
            id="filter-objective"
            value={objectiveFilter}
            onChange={(e) => {
              setObjectiveFilter(e.target.value as ObjectiveType | "");
              setOffset(0);
            }}
            className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-slate-500 focus:outline-none"
          >
            <option value="">All objectives</option>
            <option value="cost_per_outcome">Cost Per Outcome</option>
            <option value="net_value">Net Value</option>
            <option value="max_confirmed_outcomes">Max Confirmed Outcomes</option>
          </select>
        </div>

        <div>
          <label htmlFor="filter-campaign" className="block text-xs font-medium text-slate-600">
            Campaign
          </label>
          <select
            id="filter-campaign"
            value={campaignFilter}
            onChange={(e) => {
              setCampaignFilter(e.target.value);
              setOffset(0);
            }}
            className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-slate-500 focus:outline-none"
          >
            <option value="">All campaigns</option>
            {campaigns.map((c) => (
              <option key={c.campaign_id} value={c.campaign_id}>
                {c.campaign_id}
                {c.campaign_title ? ` — ${c.campaign_title}` : ""}
              </option>
            ))}
          </select>
        </div>
      </div>

      {loading && <LoadingPanel label="Fetching paginated decisions..." />}
      {!loading && error && (
        <ErrorBanner
          title="Could not load decisions list"
          message={error}
          onRetry={() => setReloadToken((n) => n + 1)}
        />
      )}
      {!loading && !error && data && data.items.length === 0 && (
        <EmptyPanel
          title="No matching decisions"
          description="No scored requests match the selected filters."
        />
      )}

      {!loading && !error && data && data.items.length > 0 && (
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50">
                <tr className="text-left text-xs font-semibold uppercase tracking-wider text-slate-500">
                  <th className="px-4 py-3">Case ID</th>
                  <th className="px-4 py-3">Campaign</th>
                  <th className="px-4 py-3">Objective</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Evidence</th>
                  <th className="px-4 py-3">Allocated</th>
                  <th className="px-4 py-3">Unallocated</th>
                  <th className="px-4 py-3">Cutoff</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.items.map((item) => (
                  <tr
                    key={item.case_id}
                    onClick={() => navigate(`/decisions/${item.case_id}`)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        navigate(`/decisions/${item.case_id}`);
                      }
                    }}
                    tabIndex={0}
                    className="cursor-pointer hover:bg-slate-50 focus:bg-slate-50 focus:outline-none"
                  >
                    <td className="px-4 py-3 font-mono text-xs font-semibold text-sky-700">
                      {item.case_id}
                    </td>
                    <td className="px-4 py-3 text-slate-800">
                      <div className="font-medium">{item.campaign_id}</div>
                      {item.campaign_title && (
                        <div className="max-w-xs truncate text-xs text-slate-500">{item.campaign_title}</div>
                      )}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-700">
                      {formatShortObjective(item.objective)}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge variant={item.status} />
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge variant={item.outcome_quantity_kind} />
                    </td>
                    <td className="px-4 py-3 font-medium text-emerald-700">
                      {formatCurrency(item.allocated_budget_usd)}
                    </td>
                    <td className="px-4 py-3 text-slate-600">
                      {formatCurrency(item.unallocated_budget_usd)}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-500">{item.as_of}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Pagination footer */}
          <div className="flex items-center justify-between border-t border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-600">
            <span>
              Showing <strong>{startRow}</strong>–<strong>{endRow}</strong> of <strong>{total}</strong> cases
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-40"
              >
                <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                Previous
              </button>
              <button
                type="button"
                disabled={offset + PAGE_SIZE >= total}
                onClick={() => setOffset((o) => o + PAGE_SIZE)}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-40"
              >
                Next
                <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
