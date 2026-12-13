import React, { useEffect, useState } from "react";
import { Download, FileJson, FileSpreadsheet } from "lucide-react";
import { apiClient, ApiError } from "../api/client";
import { ErrorBanner, KpiCard, LoadingPanel } from "../components/StatePanels";
import { formatCount, formatCurrency } from "../lib/format";
import type { PortfolioSummaryResponse } from "../types/api";

export const ReportsPage: React.FC<{ refreshKey: number }> = ({ refreshKey }) => {
  const [summary, setSummary] = useState<PortfolioSummaryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [downloading, setDownloading] = useState<"csv" | "json" | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    apiClient
      .getPortfolioSummary(controller.signal)
      .then((res) => setSummary(res))
      .catch((err: unknown) => {
        if ((err as Error).name === "AbortError") return;
        setError(err instanceof ApiError || err instanceof Error ? err.message : "Failed to load report summary.");
      })
      .finally(() => setLoading(false));
    return () => controller.abort();
  }, [refreshKey]);

  const handleDownload = async (kind: "csv" | "json") => {
    setDownloading(kind);
    setError(null);
    try {
      await apiClient.downloadExport(kind);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : `Failed to export ${kind.toUpperCase()}.`);
    } finally {
      setDownloading(null);
    }
  };

  if (loading) return <LoadingPanel label="Loading exportable portfolio summary..." />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Reports &amp; Exports</h1>
        <p className="mt-1 text-sm text-slate-600">
          Download the validated 500-case submission table (`output.csv`) or full structured JSON bundle directly from the FastAPI backend.
        </p>
      </div>

      {error && <ErrorBanner title="Export or summary error" message={error} />}

      {summary && (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <KpiCard label="Scored Rows Ready" value={formatCount(summary.total_requests)} />
          <KpiCard label="Funded Cases" value={formatCount(summary.funded_requests)} accent="emerald" />
          <KpiCard label="Infeasible Cases" value={formatCount(summary.infeasible_requests)} accent="rose" />
          <KpiCard label="Total Allocated" value={formatCurrency(summary.total_allocated_budget_usd)} accent="sky" />
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
        <section className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <div>
            <div className="flex items-center gap-2.5">
              <FileSpreadsheet className="h-5 w-5 text-emerald-600" aria-hidden="true" />
              <h2 className="text-base font-semibold text-slate-900">Validated CSV Export (output.csv)</h2>
            </div>
            <p className="mt-2 text-sm text-slate-600">
              Downloads the UTF-8 LF 8-column `output.csv` validated against the challenge schema and independent decision validator.
            </p>
          </div>
          <div className="mt-5 flex items-center gap-3">
            <button
              type="button"
              disabled={downloading !== null}
              onClick={() => handleDownload("csv")}
              className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              <Download className="h-4 w-4" aria-hidden="true" />
              <span>{downloading === "csv" ? "Downloading CSV..." : "Download output.csv"}</span>
            </button>
          </div>
        </section>

        <section className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <div>
            <div className="flex items-center gap-2.5">
              <FileJson className="h-5 w-5 text-sky-600" aria-hidden="true" />
              <h2 className="text-base font-semibold text-slate-900">Structured JSON Export</h2>
            </div>
            <p className="mt-2 text-sm text-slate-600">
              Downloads all 500 validated case decisions, allocations, metrics, comparisons, and citations in structured JSON format.
            </p>
          </div>
          <div className="mt-5 flex items-center gap-3">
            <button
              type="button"
              disabled={downloading !== null}
              onClick={() => handleDownload("json")}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
            >
              <Download className="h-4 w-4" aria-hidden="true" />
              <span>{downloading === "json" ? "Downloading JSON..." : "Download decisions.json"}</span>
            </button>
          </div>
        </section>
      </div>
    </div>
  );
};
