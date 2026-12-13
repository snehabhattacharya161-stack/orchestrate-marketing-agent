import React from "react";
import {
  AlertTriangle,
  CheckCircle2,
  FileText,
  Image as ImageIcon,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import {
  formatCount,
  formatCurrency,
  formatObjectiveLabel,
  formatPercent,
} from "../lib/format";
import type { DecisionDetailResponse } from "../types/api";
import { StatusBadge } from "./StatusBadge";

interface DecisionDetailViewProps {
  decision: DecisionDetailResponse;
}

export const DecisionDetailView: React.FC<DecisionDetailViewProps> = ({ decision }) => {
  const isProjected = decision.outcome_quantity_kind === "projected";

  return (
    <div className="space-y-6">
      {/* Header card */}
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2.5">
              <h2 className="text-xl font-semibold text-slate-900">{decision.case_id}</h2>
              <StatusBadge variant={decision.status} />
              <StatusBadge variant={decision.outcome_quantity_kind} />
              <StatusBadge
                variant={decision.validation.valid ? "valid" : "invalid"}
                label={
                  decision.validation.valid
                    ? `Validated (${decision.validation.checks_passed}/${decision.validation.checks_total} checks)`
                    : "Validation Failed"
                }
              />
            </div>
            <p className="text-sm text-slate-600">
              <span className="font-medium text-slate-800">{decision.campaign_id}</span>
              {decision.campaign_title ? ` — ${decision.campaign_title}` : ""}
              {" · "}
              {formatObjectiveLabel(decision.objective)}
              {" · "}
              Mode: <span className="font-mono text-xs">{decision.request_mode}</span>
            </p>
          </div>
          <div className="text-right text-xs text-slate-500">
            <p>Evidence Cutoff (as_of): <span className="font-medium text-slate-700">{decision.as_of}</span></p>
            <p className="mt-0.5">Decision Deadline: <span className="font-medium text-slate-700">{decision.decision_deadline}</span></p>
            <p className="mt-0.5">Success Event: <span className="font-mono text-slate-700">{decision.success_event}</span></p>
          </div>
        </div>

        <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-4">
          <p className="text-xs font-medium uppercase tracking-wider text-slate-500">Marketing Request</p>
          <p className="mt-1 text-sm text-slate-800">{decision.question}</p>
        </div>

        {isProjected && (
          <div
            role="note"
            className="mt-4 flex items-start gap-2.5 rounded-lg border border-violet-200 bg-violet-50 p-3 text-xs text-violet-900"
          >
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-violet-600" aria-hidden="true" />
            <p>
              This decision evaluates <strong>projected outcomes</strong> under an explicit{" "}
              <span className="font-mono">{decision.formula_type}</span> specification. Projected values are not confirmed historical outcomes.
            </p>
          </div>
        )}

        {/* Budget summary bar */}
        <div className="mt-5 grid grid-cols-1 gap-4 sm:grid-cols-4">
          <div className="rounded-lg border border-slate-200 p-3.5">
            <p className="text-xs text-slate-500">Request Budget</p>
            <p className="mt-1 text-lg font-semibold text-slate-900">{formatCurrency(decision.budget_usd)}</p>
          </div>
          <div className="rounded-lg border border-slate-200 p-3.5">
            <p className="text-xs text-slate-500">Allocated Budget</p>
            <p className="mt-1 text-lg font-semibold text-emerald-700">
              {formatCurrency(decision.total_allocated_usd)}
            </p>
          </div>
          <div className="rounded-lg border border-slate-200 p-3.5">
            <p className="text-xs text-slate-500">Unallocated Budget</p>
            <p className="mt-1 text-lg font-semibold text-slate-900">
              {formatCurrency(decision.unallocated_budget_usd)}
            </p>
          </div>
          <div className="rounded-lg border border-slate-200 p-3.5">
            <p className="text-xs text-slate-500">Objective Value</p>
            <p className="mt-1 text-lg font-semibold text-slate-900">
              {decision.objective_value === null
                ? "Unavailable"
                : decision.objective_unit === "USD"
                ? formatCurrency(decision.objective_value)
                : formatCount(decision.objective_value)}
            </p>
          </div>
        </div>
      </section>

      {/* Rationale + Validation */}
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-5 w-5 text-emerald-600" aria-hidden="true" />
          <h3 className="text-base font-semibold text-slate-900">Decision Rationale</h3>
        </div>
        <p className="mt-3 text-sm leading-relaxed text-slate-700">{decision.rationale}</p>
        <p className="mt-3 text-xs text-slate-500">
          Validation route: <span className="font-mono text-slate-700">{decision.validation.validation_route}</span>
          {" · "}
          Recomputed total allocated: {formatCurrency(decision.validation.recomputed_total_allocated_usd)}
          {" · "}
          Unallocated: {formatCurrency(decision.validation.recomputed_unallocated_budget_usd)}
        </p>
      </section>

      {/* Recommended Allocations */}
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h3 className="text-base font-semibold text-slate-900">Funded Allocations</h3>
        {decision.allocations.length === 0 ? (
          <p className="mt-3 text-sm text-slate-500">
            No budget was allocated because all candidate options failed eligibility, guardrail, economic, or creative compliance constraints.
          </p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead>
                <tr className="text-left text-xs font-semibold uppercase tracking-wider text-slate-500">
                  <th className="pb-3 pr-4">Ad Variant</th>
                  <th className="pb-3 pr-4">Scope ID</th>
                  <th className="pb-3 pr-4">Allocation</th>
                  <th className="pb-3 pr-4">Outcome Kind</th>
                  <th className="pb-3">Basis</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {decision.allocations.map((alloc) => (
                  <tr key={`${alloc.ad_variant_id}-${alloc.scope.scope_id}`}>
                    <td className="py-3 pr-4 font-mono text-xs font-semibold text-slate-900">
                      {alloc.ad_variant_id}
                    </td>
                    <td className="py-3 pr-4 font-mono text-xs text-slate-700">{alloc.scope.scope_id}</td>
                    <td className="py-3 pr-4 font-semibold text-emerald-700">
                      {formatCurrency(alloc.allocation_usd)}
                    </td>
                    <td className="py-3 pr-4">
                      {alloc.outcome_quantity_kind ? (
                        <StatusBadge variant={alloc.outcome_quantity_kind} />
                      ) : (
                        <StatusBadge variant="unavailable" />
                      )}
                    </td>
                    <td className="py-3 text-xs text-slate-600">{alloc.basis_note ?? "Validated allocation"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Candidate Metrics */}
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h3 className="text-base font-semibold text-slate-900">Candidate Metrics &amp; Secondary Guardrails</h3>
        {decision.decision_metrics.length === 0 ? (
          <p className="mt-3 text-sm text-slate-500">No historical client candidate metrics available for this case.</p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead>
                <tr className="text-left text-xs font-semibold uppercase tracking-wider text-slate-500">
                  <th className="pb-3 pr-4">Ad / Scope</th>
                  <th className="pb-3 pr-4">Observed Spend</th>
                  <th className="pb-3 pr-4">Qualifying Outcomes</th>
                  <th className="pb-3 pr-4">Primary Metric</th>
                  <th className="pb-3 pr-4">Primary Status</th>
                  <th className="pb-3 pr-4">Secondary Guardrail</th>
                  <th className="pb-3">Guardrail Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {decision.decision_metrics.map((m) => (
                  <tr key={`${m.ad_variant_id}-${m.scope.scope_id}`}>
                    <td className="py-3 pr-4 font-mono text-xs text-slate-800">
                      {m.ad_variant_id} @ {m.scope.scope_id}
                    </td>
                    <td className="py-3 pr-4 text-slate-700">{formatCurrency(m.spend_usd)}</td>
                    <td className="py-3 pr-4 text-slate-700">
                      {m.qualifying_outcomes === null ? "Pending / Unavailable" : formatCount(m.qualifying_outcomes)}
                    </td>
                    <td className="py-3 pr-4 font-medium text-slate-900">
                      {m.primary.value === null
                        ? "Unavailable"
                        : m.primary.unit === "USD"
                        ? formatCurrency(m.primary.value)
                        : formatCount(m.primary.value)}
                    </td>
                    <td className="py-3 pr-4">
                      <StatusBadge variant={m.primary.status} />
                    </td>
                    <td className="py-3 pr-4 text-xs text-slate-700">
                      <div>
                        {m.secondary.value === null ? "Unavailable" : formatPercent(m.secondary.value)}{" "}
                        <span className="text-slate-500">
                          ({m.secondary.operator} {formatPercent(m.secondary.limit)})
                        </span>
                      </div>
                      <div className="text-[11px] text-slate-500">{m.secondary.name}</div>
                    </td>
                    <td className="py-3">
                      <div className="flex items-center gap-1.5">
                        <StatusBadge variant={m.secondary.status} />
                        {m.secondary.meets_limit === true && (
                          <CheckCircle2 className="h-4 w-4 text-emerald-600" aria-label="Passes guardrail" />
                        )}
                        {m.secondary.meets_limit === false && (
                          <XCircle className="h-4 w-4 text-rose-600" aria-label="Fails guardrail" />
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Rejected candidates + Binding constraints */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h3 className="text-base font-semibold text-slate-900">
            Rejected / Unfunded Candidates ({decision.rejected_candidates.length})
          </h3>
          {decision.rejected_candidates.length === 0 ? (
            <p className="mt-3 text-sm text-slate-500">No rejected candidates recorded.</p>
          ) : (
            <ul className="mt-3 space-y-3">
              {decision.rejected_candidates.map((rc) => (
                <li
                  key={`${rc.ad_id}-${rc.scope_id}`}
                  className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs"
                >
                  <p className="font-mono font-semibold text-slate-900">
                    {rc.ad_id} @ {rc.scope_id}
                  </p>
                  <ul className="mt-1 list-disc space-y-0.5 pl-4 text-slate-600">
                    {rc.reasons.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h3 className="text-base font-semibold text-slate-900">
            Binding Constraints &amp; Uncertainties
          </h3>
          {decision.binding_constraints.length === 0 && decision.unresolved_uncertainties.length === 0 ? (
            <p className="mt-3 text-sm text-slate-500">No binding constraints or uncertainties flagged.</p>
          ) : (
            <div className="mt-3 space-y-3 text-xs">
              {decision.binding_constraints.map((bc, idx) => (
                <div key={idx} className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <p className="font-semibold text-slate-900">
                    {bc.constraint_type} ({bc.target_id})
                  </p>
                  <p className="mt-1 text-slate-600">{bc.detail}</p>
                </div>
              ))}
              {decision.unresolved_uncertainties.map((u, idx) => (
                <div key={`u-${idx}`} className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-900">
                  {u}
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {/* Creative Evidence & Recommendations */}
      {(decision.creative_summaries.length > 0 || decision.creative_recommendations.length > 0) && (
        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center gap-2">
            <ImageIcon className="h-5 w-5 text-slate-600" aria-hidden="true" />
            <h3 className="text-base font-semibold text-slate-900">Creative Evidence &amp; Recommendations</h3>
          </div>
          {decision.creative_recommendations.length > 0 && (
            <div className="mt-4 space-y-2">
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Proposed Creative Actions
              </p>
              {decision.creative_recommendations.map((cr, idx) => (
                <div key={idx} className="rounded-lg border border-sky-200 bg-sky-50/70 p-3 text-xs">
                  <p className="font-semibold text-slate-900">
                    {cr.ad_variant_id ?? "Campaign-wide"} · {cr.element} ({cr.source_id})
                  </p>
                  <p className="mt-1 text-slate-800">{cr.proposed_change}</p>
                  <p className="mt-1 text-slate-600">{cr.reference} — {cr.reason}</p>
                </div>
              ))}
            </div>
          )}
          {decision.creative_summaries.length > 0 && (
            <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
              {decision.creative_summaries.map((cs) => (
                <div key={cs.ad_id} className="rounded-lg border border-slate-200 p-4 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono font-semibold text-slate-900">
                      {cs.ad_id} ({cs.ad_source} · {cs.media_kind})
                    </span>
                    <StatusBadge
                      variant={
                        cs.analysis_status === "analyzed_cached" || cs.analysis_status === "analyzed_live"
                          ? "confirmed"
                          : "unavailable"
                      }
                      label={cs.analysis_status}
                    />
                  </div>
                  <p className="mt-1 text-slate-600">CTA: {cs.cta ?? "None"}</p>
                  {cs.direct_visual_observations.length > 0 ? (
                    <ul className="mt-2 list-disc space-y-0.5 pl-4 text-slate-700">
                      {cs.direct_visual_observations.slice(0, 4).map((obs, i) => (
                        <li key={i}>{obs}</li>
                      ))}
                    </ul>
                  ) : (
                    <p className="mt-2 italic text-slate-500">
                      No multimodal visual observations verified for this asset.
                    </p>
                  )}
                  <p className="mt-2 text-[11px] text-slate-500">{cs.causal_guardrail_note}</p>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {/* A/B Comparisons & Evidence References */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h3 className="text-base font-semibold text-slate-900">
            Experiments &amp; Comparisons ({decision.comparisons.length})
          </h3>
          {decision.comparisons.length === 0 ? (
            <p className="mt-3 text-sm text-slate-500">No A/B comparisons or test proposals attached to this case.</p>
          ) : (
            <div className="mt-3 space-y-3 text-xs">
              {decision.comparisons.map((cmp, idx) => (
                <div key={idx} className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-semibold text-slate-900">
                      {cmp.comparison_id ?? cmp.slot_label ?? "Proposed Experiment"}
                    </span>
                    <StatusBadge variant={cmp.status === "analyzed" ? "confirmed" : "projected"} label={cmp.status} />
                  </div>
                  <p className="mt-1 text-slate-700">{cmp.finding ?? cmp.decision_rule ?? ""}</p>
                  {cmp.estimated_cost_usd !== undefined && (
                    <p className="mt-1 text-slate-600">
                      Estimated test cost: {formatCurrency(cmp.estimated_cost_usd)}
                      {cmp.fits_budget !== undefined ? ` · Fits budget: ${cmp.fits_budget ? "Yes" : "No"}` : ""}
                      {cmp.fits_deadline !== undefined ? ` · Fits deadline: ${cmp.fits_deadline ? "Yes" : "No"}` : ""}
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center gap-2">
            <FileText className="h-4 w-4 text-slate-600" aria-hidden="true" />
            <h3 className="text-base font-semibold text-slate-900">
              Evidence References ({decision.evidence_refs.length})
            </h3>
          </div>
          <ul className="mt-3 max-h-72 space-y-2 overflow-y-auto pr-1 text-xs">
            {decision.evidence_refs.map((ev, idx) => (
              <li key={idx} className="rounded-lg border border-slate-100 bg-slate-50 p-2.5">
                <span className="font-mono font-semibold text-slate-900">{ev.source_id}</span>
                <p className="mt-0.5 text-slate-600">{ev.detail}</p>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
};
