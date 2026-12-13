import React, { useEffect, useState } from "react";
import { AlertTriangle, Image as ImageIcon } from "lucide-react";
import { apiClient, ApiError } from "../api/client";
import { EmptyPanel, ErrorBanner, LoadingPanel } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";
import type { DecisionDetailResponse, DecisionSummaryItem } from "../types/api";

export const CreativeAnalysisPage: React.FC<{ refreshKey: number }> = ({ refreshKey }) => {
  const [cases, setCases] = useState<DecisionSummaryItem[]>([]);
  const [selectedCaseId, setSelectedCaseId] = useState<string>("");
  const [detail, setDetail] = useState<DecisionDetailResponse | null>(null);
  const [loadingList, setLoadingList] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [caseInput, setCaseInput] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    setLoadingList(true);
    setError(null);
    apiClient
      .listDecisions({ limit: 30, offset: 0 }, controller.signal)
      .then((res) => {
        setCases(res.items);
        if (!selectedCaseId && res.items.length > 0) {
          setSelectedCaseId(res.items[0].case_id);
        }
      })
      .catch((err: unknown) => {
        if ((err as Error).name === "AbortError") return;
        setError(err instanceof ApiError || err instanceof Error ? err.message : "Failed to load cases.");
      })
      .finally(() => setLoadingList(false));
    return () => controller.abort();
  }, [refreshKey]);

  useEffect(() => {
    if (!selectedCaseId) return;
    const controller = new AbortController();
    setLoadingDetail(true);
    setError(null);
    apiClient
      .getDecisionById(selectedCaseId, true, controller.signal)
      .then((res) => setDetail(res))
      .catch((err: unknown) => {
        if ((err as Error).name === "AbortError") return;
        setError(err instanceof ApiError || err instanceof Error ? err.message : "Failed to inspect case creatives.");
      })
      .finally(() => setLoadingDetail(false));
    return () => controller.abort();
  }, [selectedCaseId, refreshKey]);

  const handleLoadCase = (e: React.FormEvent) => {
    e.preventDefault();
    if (caseInput.trim()) {
      setSelectedCaseId(caseInput.trim());
    }
  };

  if (loadingList) return <LoadingPanel label="Loading creative case index..." />;

  const fundedAdIds = new Set(detail?.allocations.map((a) => a.ad_variant_id) ?? []);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Creative Analysis</h1>
          <p className="mt-1 text-sm text-slate-600">
            Inspect verified multimodal visual/OCR observations, compliance restrictions, and creative recommendations per case.
          </p>
        </div>

        <form onSubmit={handleLoadCase} className="flex items-center gap-2">
          <label htmlFor="creative-case-select" className="text-xs font-medium text-slate-600">
            Case:
          </label>
          <select
            id="creative-case-select"
            value={cases.some((c) => c.case_id === selectedCaseId) ? selectedCaseId : ""}
            onChange={(e) => setSelectedCaseId(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            {cases.map((c) => (
              <option key={c.case_id} value={c.case_id}>
                {c.case_id} ({c.campaign_id})
              </option>
            ))}
          </select>
          <input
            type="text"
            aria-label="Enter any case_id for creative inspection"
            value={caseInput}
            onChange={(e) => setCaseInput(e.target.value)}
            placeholder="or case_132"
            className="w-28 rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-sm"
          />
          <button
            type="submit"
            className="rounded-lg bg-slate-900 px-3 py-2 text-sm font-medium text-white hover:bg-slate-800"
          >
            Inspect
          </button>
        </form>
      </div>

      <div className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" aria-hidden="true" />
        <p>
          Creative observations reflect verified visual/OCR/copy attributes stored in the multimodal evidence cache.
          Visual traits never establish causal lift without an isolated A/B test, and unanalyzed assets stay marked as unavailable or unverified.
        </p>
      </div>

      {error && <ErrorBanner title="Creative evidence unavailable" message={error} />}
      {loadingDetail && <LoadingPanel label={`Loading creative evidence for ${selectedCaseId}...`} />}

      {!loadingDetail && !error && detail && (
        <div className="space-y-6">
          {detail.creative_summaries.length === 0 ? (
            <EmptyPanel
              title={`No creative inspections attached to ${detail.case_id}`}
              description="Creative evidence is collected for cases involving creative compliance restrictions, A/B comparisons, peer benchmarks, or creative-edit requests."
            />
          ) : (
            <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
              {detail.creative_summaries.map((cs) => {
                const isFundedAd = fundedAdIds.has(cs.ad_id);
                const rejectedForAd = detail.rejected_candidates.filter((r) => r.ad_id === cs.ad_id);
                const analyzed =
                  cs.analysis_status === "analyzed_cached" || cs.analysis_status === "analyzed_live";
                return (
                  <article
                    key={cs.ad_id}
                    className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <ImageIcon className="h-4 w-4 text-slate-500" aria-hidden="true" />
                        <h2 className="font-mono text-sm font-semibold text-slate-900">{cs.ad_id}</h2>
                        <span className="text-xs text-slate-500">
                          ({cs.ad_source} · {cs.media_kind})
                        </span>
                      </div>
                      <div className="flex items-center gap-2">
                        <StatusBadge
                          variant={isFundedAd ? "funded" : "infeasible"}
                          label={isFundedAd ? "Funded" : "Not Funded"}
                        />
                        <StatusBadge
                          variant={analyzed ? "confirmed" : "unavailable"}
                          label={cs.analysis_status}
                        />
                      </div>
                    </div>

                    <p className="mt-2 text-xs text-slate-600">
                      <strong>CTA:</strong> {cs.cta ?? "None"}
                    </p>

                    <div className="mt-3">
                      <p className="text-xs font-semibold text-slate-700">Visual Observations</p>
                      {cs.direct_visual_observations.length > 0 ? (
                        <ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-slate-600">
                          {cs.direct_visual_observations.slice(0, 6).map((obs, idx) => (
                            <li key={idx}>{obs}</li>
                          ))}
                        </ul>
                      ) : (
                        <p className="mt-1 text-xs italic text-slate-500">
                          Visual evidence unavailable or not required for this asset.
                        </p>
                      )}
                    </div>

                    {cs.visible_text_ocr.length > 0 && (
                      <div className="mt-3">
                        <p className="text-xs font-semibold text-slate-700">Detected OCR Text</p>
                        <div className="mt-1 flex flex-wrap gap-1.5">
                          {cs.visible_text_ocr.slice(0, 8).map((ocr, idx) => (
                            <span
                              key={idx}
                              className="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] text-slate-700"
                            >
                              {ocr}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}

                    {rejectedForAd.length > 0 && (
                      <div className="mt-3 rounded-lg border border-rose-200 bg-rose-50 p-2.5 text-xs text-rose-800">
                        <p className="font-semibold">Compliance / Eligibility Findings:</p>
                        <ul className="mt-1 list-disc space-y-0.5 pl-4">
                          {rejectedForAd.flatMap((r) => r.reasons).map((reason, idx) => (
                            <li key={idx}>{reason}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    <p className="mt-3 text-[11px] text-slate-500">{cs.causal_guardrail_note}</p>
                  </article>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
