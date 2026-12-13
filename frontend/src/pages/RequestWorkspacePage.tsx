import React, { useState } from "react";
import { Loader2, Send, Sparkles } from "lucide-react";
import { apiClient, ApiError } from "../api/client";
import { DecisionDetailView } from "../components/DecisionDetailView";
import { ErrorBanner } from "../components/StatePanels";
import type {
  DecisionDetailResponse,
  DecisionSubmitRequest,
  ObjectiveType,
} from "../types/api";

export const RequestWorkspacePage: React.FC = () => {
  const [mode, setMode] = useState<"existing_case" | "custom_question">("existing_case");
  const [caseId, setCaseId] = useState("case_36");
  const [question, setQuestion] = useState("");
  const [includeSample, setIncludeSample] = useState(true);

  // Custom question structured parameters matching DecisionSubmitRequest
  const [campaignId, setCampaignId] = useState("");
  const [scopeIdsText, setScopeIdsText] = useState("");
  const [asOf, setAsOf] = useState("");
  const [decisionDeadline, setDecisionDeadline] = useState("");
  const [budgetUsd, setBudgetUsd] = useState("");
  const [objective, setObjective] = useState<ObjectiveType>("cost_per_outcome");
  const [successEvent, setSuccessEvent] = useState("");
  const [outcomeValueUsd, setOutcomeValueUsd] = useState("");
  const [incentiveCostUsd, setIncentiveCostUsd] = useState("");
  const [secondaryMetric, setSecondaryMetric] = useState("");
  const [secondaryOperator, setSecondaryOperator] = useState<"<=" | ">=">("<=");
  const [secondaryLimitPct, setSecondaryLimitPct] = useState("");

  const [lastPrefilledQuestion, setLastPrefilledQuestion] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [loadingPrefill, setLoadingPrefill] = useState(false);
  const [error, setError] = useState<{ message: string; details: string[] } | null>(null);
  const [result, setResult] = useState<DecisionDetailResponse | null>(null);

  const handleLoadFromCase = async () => {
    const cleaned = caseId.trim();
    if (!cleaned) return;
    setLoadingPrefill(true);
    setError(null);
    try {
      const detail = await apiClient.getDecisionById(cleaned, includeSample);
      setCampaignId(detail.campaign_id);
      const uniqueScopes = Array.from(
        new Set(detail.decision_metrics.map((m) => m.scope.scope_id))
      );
      setScopeIdsText(uniqueScopes.join(", "));
      setAsOf(detail.as_of);
      setDecisionDeadline(detail.decision_deadline);
      setBudgetUsd(String(detail.budget_usd));
      setObjective(detail.objective);
      setSuccessEvent(detail.success_event);
      if (detail.objective !== "net_value") {
        setOutcomeValueUsd("");
        setIncentiveCostUsd("");
      }
      if (detail.decision_metrics.length > 0) {
        const sec = detail.decision_metrics[0].secondary;
        setSecondaryMetric(sec.name);
        setSecondaryOperator(sec.operator);
        setSecondaryLimitPct(String(sec.limit));
      } else {
        setSecondaryMetric("");
        setSecondaryLimitPct("");
      }
      if (!question.trim() || question === lastPrefilledQuestion) {
        setQuestion(detail.question);
      }
      setLastPrefilledQuestion(detail.question);
    } catch (err: unknown) {
      const apiErr = err instanceof ApiError ? err : null;
      setError({
        message: err instanceof Error ? err.message : "Could not load context from case.",
        details: apiErr?.details ?? [],
      });
    } finally {
      setLoadingPrefill(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setResult(null);

    try {
      let payload: DecisionSubmitRequest;
      if (mode === "existing_case") {
        payload = {
          mode: "existing_case",
          case_id: caseId.trim(),
          include_sample: includeSample,
          ...(question.trim() ? { question: question.trim() } : {}),
        };
      } else {
        const scopeIds = scopeIdsText
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean);
        payload = {
          mode: "custom_question",
          question: question.trim(),
          ...(campaignId.trim() ? { campaign_id: campaignId.trim() } : {}),
          ...(scopeIds.length > 0 ? { scope_ids: scopeIds } : {}),
          ...(asOf.trim() ? { as_of: asOf.trim() } : {}),
          ...(decisionDeadline.trim() ? { decision_deadline: decisionDeadline.trim() } : {}),
          ...(budgetUsd.trim() ? { budget_usd: Number(budgetUsd) } : {}),
          objective,
          ...(successEvent.trim() ? { success_event: successEvent.trim() } : {}),
          ...(outcomeValueUsd.trim() ? { outcome_value_usd: Number(outcomeValueUsd) } : {}),
          ...(incentiveCostUsd.trim() ? { incentive_cost_usd: Number(incentiveCostUsd) } : {}),
          ...(secondaryMetric.trim() ? { secondary_metric: secondaryMetric.trim() } : {}),
          secondary_operator: secondaryOperator,
          ...(secondaryLimitPct.trim() ? { secondary_limit_pct: Number(secondaryLimitPct) } : {}),
        };
      }

      const response = await apiClient.submitDecision(payload);
      setResult(response);
    } catch (err: unknown) {
      const apiErr = err instanceof ApiError ? err : null;
      setError({
        message: err instanceof Error ? err.message : "Submission failed.",
        details: apiErr?.details ?? [],
      });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Decision Workspace</h1>
        <p className="mt-1 text-sm text-slate-600">
          Submit a marketing request to the live deterministic optimization and independent validation pipeline.
        </p>
      </div>

      <form
        onSubmit={handleSubmit}
        className="space-y-5 rounded-xl border border-slate-200 bg-white p-6 shadow-sm"
      >
        {/* Mode selector */}
        <fieldset>
          <legend className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Evaluation Mode
          </legend>
          <div className="mt-2 grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label
              className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3.5 text-sm ${
                mode === "existing_case"
                  ? "border-slate-900 bg-slate-50 ring-1 ring-slate-900"
                  : "border-slate-200 hover:bg-slate-50"
              }`}
            >
              <input
                type="radio"
                name="request_mode"
                value="existing_case"
                checked={mode === "existing_case"}
                onChange={() => setMode("existing_case")}
                className="mt-1"
              />
              <div>
                <p className="font-semibold text-slate-900">Existing Case Mode</p>
                <p className="text-xs text-slate-500">
                  Evaluate an existing scored or sample case_id with optional updated question text.
                </p>
              </div>
            </label>

            <label
              className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3.5 text-sm ${
                mode === "custom_question"
                  ? "border-slate-900 bg-slate-50 ring-1 ring-slate-900"
                  : "border-slate-200 hover:bg-slate-50"
              }`}
            >
              <input
                type="radio"
                name="request_mode"
                value="custom_question"
                checked={mode === "custom_question"}
                onChange={() => setMode("custom_question")}
                className="mt-1"
              />
              <div>
                <p className="font-semibold text-slate-900">Custom Question Mode</p>
                <p className="text-xs text-slate-500">
                  Requires explicit campaign, scope IDs, dates, budget, objective, and guardrail threshold.
                </p>
              </div>
            </label>
          </div>
        </fieldset>

        {mode === "existing_case" ? (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="existing-case-id" className="block text-xs font-medium text-slate-700">
                Case ID *
              </label>
              <input
                id="existing-case-id"
                type="text"
                value={caseId}
                onChange={(e) => setCaseId(e.target.value)}
                placeholder="e.g. case_36"
                className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-slate-500 focus:outline-none"
              />
            </div>
            <div className="flex items-end pb-2">
              <label className="inline-flex items-center gap-2 text-sm text-slate-700">
                <input
                  type="checkbox"
                  checked={includeSample}
                  onChange={(e) => setIncludeSample(e.target.checked)}
                />
                Include sample requests (case_01–case_35, case_636–637)
              </label>
            </div>
          </div>
        ) : (
          <div className="space-y-4 rounded-lg border border-slate-200 bg-slate-50 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-600">
                Required Campaign &amp; Scope Context
              </p>
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  aria-label="Template case ID to populate context"
                  value={caseId}
                  onChange={(e) => setCaseId(e.target.value)}
                  placeholder="case_37"
                  className="w-28 rounded border border-slate-300 bg-white px-2.5 py-1 text-xs"
                />
                <button
                  type="button"
                  onClick={handleLoadFromCase}
                  disabled={loadingPrefill}
                  className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50"
                >
                  <Sparkles className="h-3 w-3" aria-hidden="true" />
                  {loadingPrefill ? "Loading..." : "Prefill from case"}
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <div>
                <label htmlFor="custom-campaign-id" className="block text-xs font-medium text-slate-700">
                  Campaign ID *
                </label>
                <input
                  id="custom-campaign-id"
                  type="text"
                  value={campaignId}
                  onChange={(e) => setCampaignId(e.target.value)}
                  placeholder="campaign_01"
                  className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                />
              </div>

              <div className="sm:col-span-2">
                <label htmlFor="custom-scope-ids" className="block text-xs font-medium text-slate-700">
                  Scope IDs (comma-separated) *
                </label>
                <input
                  id="custom-scope-ids"
                  type="text"
                  value={scopeIdsText}
                  onChange={(e) => setScopeIdsText(e.target.value)}
                  placeholder="scope_1379, scope_1380"
                  className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                />
              </div>

              <div>
                <label htmlFor="custom-as-of" className="block text-xs font-medium text-slate-700">
                  Evidence Cutoff (as_of) *
                </label>
                <input
                  id="custom-as-of"
                  type="date"
                  value={asOf}
                  onChange={(e) => setAsOf(e.target.value)}
                  className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                />
              </div>

              <div>
                <label htmlFor="custom-deadline" className="block text-xs font-medium text-slate-700">
                  Decision Deadline *
                </label>
                <input
                  id="custom-deadline"
                  type="date"
                  value={decisionDeadline}
                  onChange={(e) => setDecisionDeadline(e.target.value)}
                  className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                />
              </div>

              <div>
                <label htmlFor="custom-budget" className="block text-xs font-medium text-slate-700">
                  Budget (USD) *
                </label>
                <input
                  id="custom-budget"
                  type="number"
                  step="0.01"
                  value={budgetUsd}
                  onChange={(e) => setBudgetUsd(e.target.value)}
                  placeholder="150"
                  className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                />
              </div>

              <div>
                <label htmlFor="custom-objective" className="block text-xs font-medium text-slate-700">
                  Objective *
                </label>
                <select
                  id="custom-objective"
                  value={objective}
                  onChange={(e) => setObjective(e.target.value as ObjectiveType)}
                  className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                >
                  <option value="cost_per_outcome">cost_per_outcome</option>
                  <option value="net_value">net_value</option>
                  <option value="max_confirmed_outcomes">max_confirmed_outcomes</option>
                </select>
              </div>

              <div>
                <label htmlFor="custom-success-event" className="block text-xs font-medium text-slate-700">
                  Success Event *
                </label>
                <input
                  id="custom-success-event"
                  type="text"
                  value={successEvent}
                  onChange={(e) => setSuccessEvent(e.target.value)}
                  placeholder="eligible_order"
                  className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                />
              </div>

              <div>
                <label htmlFor="custom-outcome-val" className="block text-xs font-medium text-slate-700">
                  Outcome Value USD (if net_value)
                </label>
                <input
                  id="custom-outcome-val"
                  type="number"
                  step="0.01"
                  value={outcomeValueUsd}
                  onChange={(e) => setOutcomeValueUsd(e.target.value)}
                  placeholder="Optional"
                  className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                />
              </div>

              <div>
                <label htmlFor="custom-incentive" className="block text-xs font-medium text-slate-700">
                  Incentive Cost USD
                </label>
                <input
                  id="custom-incentive"
                  type="number"
                  step="0.01"
                  value={incentiveCostUsd}
                  onChange={(e) => setIncentiveCostUsd(e.target.value)}
                  placeholder="Optional"
                  className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                />
              </div>

              <div>
                <label htmlFor="custom-sec-metric" className="block text-xs font-medium text-slate-700">
                  Secondary Metric *
                </label>
                <input
                  id="custom-sec-metric"
                  type="text"
                  value={secondaryMetric}
                  onChange={(e) => setSecondaryMetric(e.target.value)}
                  placeholder="cancellation_rate"
                  className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                />
              </div>

              <div>
                <label htmlFor="custom-sec-op" className="block text-xs font-medium text-slate-700">
                  Guardrail Operator &amp; Limit (%) *
                </label>
                <div className="mt-1 flex gap-2">
                  <select
                    aria-label="Secondary operator"
                    value={secondaryOperator}
                    onChange={(e) => setSecondaryOperator(e.target.value as "<=" | ">=")}
                    className="rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-sm"
                  >
                    <option value="<=">&lt;=</option>
                    <option value=">=">&gt;=</option>
                  </select>
                  <input
                    id="custom-sec-op"
                    type="number"
                    step="0.01"
                    value={secondaryLimitPct}
                    onChange={(e) => setSecondaryLimitPct(e.target.value)}
                    placeholder="10"
                    className="block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                  />
                </div>
              </div>
            </div>
          </div>
        )}

        <div>
          <label htmlFor="request-question" className="block text-xs font-medium text-slate-700">
            Natural-Language Marketing Question{" "}
            {mode === "existing_case" ? "(optional — leave blank to run stored case wording)" : "*"}
          </label>
          <textarea
            id="request-question"
            rows={3}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Which creative should we fund in the approved markets, and how much should we allocate?"
            className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-slate-500 focus:outline-none"
          />
        </div>

        <div className="flex items-center justify-end gap-3">
          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-medium text-white shadow-sm hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-slate-500 disabled:opacity-50"
          >
            {submitting ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <Send className="h-4 w-4" aria-hidden="true" />
            )}
            <span>{submitting ? "Running Decision Engine..." : "Evaluate Decision"}</span>
          </button>
        </div>
      </form>

      {error && (
        <ErrorBanner
          title="Decision request could not be completed"
          message={error.message}
          details={error.details}
        />
      )}

      {result && (
        <div className="space-y-2">
          <p className="text-xs font-semibold uppercase tracking-wider text-emerald-700">
            Validated Backend Decision Result ({result.request_mode})
          </p>
          <DecisionDetailView decision={result} />
        </div>
      )}
    </div>
  );
};
