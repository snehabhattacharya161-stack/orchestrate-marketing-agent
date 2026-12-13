import React, { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { apiClient, ApiError } from "../api/client";
import { DecisionDetailView } from "../components/DecisionDetailView";
import { ErrorBanner, LoadingPanel } from "../components/StatePanels";
import type { DecisionDetailResponse } from "../types/api";

export const DecisionDetailPage: React.FC<{ refreshKey: number }> = ({ refreshKey }) => {
  const { caseId } = useParams<{ caseId: string }>();
  const [decision, setDecision] = useState<DecisionDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ message: string; details: string[] } | null>(null);
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    if (!caseId) return;
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    apiClient
      .getDecisionById(caseId, true, controller.signal)
      .then((res) => setDecision(res))
      .catch((err: unknown) => {
        if ((err as Error).name === "AbortError") return;
        const apiErr = err instanceof ApiError ? err : null;
        setError({
          message: err instanceof Error ? err.message : "Failed to load decision details.",
          details: apiErr?.details ?? [],
        });
      })
      .finally(() => setLoading(false));
    return () => controller.abort();
  }, [caseId, refreshKey, reloadToken]);

  return (
    <div className="space-y-4">
      <div>
        <Link
          to="/decisions"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to Decisions
        </Link>
      </div>

      {loading && <LoadingPanel label={`Evaluating and validating ${caseId}...`} />}
      {!loading && error && (
        <ErrorBanner
          title={`Could not retrieve ${caseId}`}
          message={error.message}
          details={error.details}
          onRetry={() => setReloadToken((n) => n + 1)}
        />
      )}
      {!loading && !error && decision && <DecisionDetailView decision={decision} />}
    </div>
  );
};
