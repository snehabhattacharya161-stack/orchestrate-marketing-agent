"""Deterministic constrained allocation optimizer supporting continuous and combinatorial problems."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, ROUND_HALF_EVEN
from itertools import combinations
from typing import Mapping

from agent.economic_parser import _find_ad_term, _find_fixed_block_option, evaluate_economic_formula
from agent.interpretation_schemas import FixedBundleOptionSpec, InterpretedRequest
from data_engine.models import CaseEvidenceBundle, MarketingRequest

from .allocation import (
    AllocationDecisionItem,
    BindingConstraint,
    CandidateRejection,
    DecisionPlan,
    OptimizationMethod,
    OptimizationStatus,
)
from .constraints import check_fixed_bundle_subset_feasible, evaluate_candidate_eligibility
from .objective import (
    compute_candidate_marginal_efficiency,
    compute_plan_objective_value,
    objective_unit_for_request,
    round_2dp,
)
from .schemas import CandidateOptionEvidence, IntegratedCaseDossier


_TWO_DP = Decimal("0.01")
_MAX_EXACT_ENUM_OPTIONS = 20


def _q2(val: Decimal) -> Decimal:
    return val.quantize(_TWO_DP, rounding=ROUND_HALF_EVEN)


def _collect_uncertainties(
    dossier: IntegratedCaseDossier,
    allocations: list[AllocationDecisionItem],
) -> list[str]:
    uncertainties: list[str] = list(dossier.ambiguities)
    funded_keys = {(a.ad_variant_id, a.scope_id) for a in allocations}
    for opt in dossier.client_options:
        if opt.outcomes_status == "pending" or opt.secondary_status == "pending":
            uncertainties.append(
                f"Pending measurement for ({opt.ad_id}, {opt.scope_id}) excluded from allocation."
            )
        if opt.primary_settles_after_deadline or opt.secondary_settles_after_deadline:
            uncertainties.append(
                f"Late settlement after {dossier.decision_deadline} for ({opt.ad_id}, {opt.scope_id})."
            )
        if opt.has_operational_capacity_cap and (opt.ad_id, opt.scope_id) in funded_keys:
            uncertainties.append(
                f"Funded option ({opt.ad_id}, {opt.scope_id}) carries operational remaining_capacity={opt.remaining_capacity} units (non-USD)."
            )
    for ab in dossier.ab_assessments:
        if not ab.pooling_valid:
            uncertainties.append(
                f"A/B comparison {ab.comparison_id} has contaminated multi-delivery rosters; not treated as causal."
            )
        elif not ab.is_isolated:
            uncertainties.append(
                f"A/B comparison {ab.comparison_id} varied multiple elements ({'; '.join(ab.confounders)})."
            )
    return list(dict.fromkeys(uncertainties))


def _build_infeasible_plan(
    dossier: IntegratedCaseDossier,
    rejected: list[CandidateRejection],
    binding: list[BindingConstraint],
    explanation: str,
) -> DecisionPlan:
    return DecisionPlan(
        case_id=dossier.case_id,
        status="infeasible",
        objective=dossier.primary_objective,
        formula_type=dossier.formula_type,
        outcome_quantity_kind=dossier.outcome_quantity_kind,
        optimization_method="infeasible_empty",
        allocations=[],
        selected_bundle_options=[],
        budget_usd=_q2(dossier.budget_usd),
        total_allocated_usd=Decimal("0.00"),
        unallocated_budget_usd=_q2(dossier.budget_usd),
        objective_value=None,
        objective_unit=objective_unit_for_request_like(dossier.primary_objective),
        binding_constraints=binding,
        rejected_candidates=rejected,
        unresolved_uncertainties=_collect_uncertainties(dossier, []),
        decision_explanation=explanation,
        evidence_refs=list(dossier.source_ids),
    )


def objective_unit_for_request_like(objective: str) -> str:
    return "USD" if objective in ("cost_per_outcome", "net_value") else "count"


class DecisionOptimizer:
    """Deterministic optimizer selecting optimal, constraint-respecting funding allocations."""

    def optimize(
        self,
        dossier: IntegratedCaseDossier,
        bundle: CaseEvidenceBundle,
        interpreted: InterpretedRequest,
    ) -> DecisionPlan:
        """Compute deterministic optimal allocations for any IntegratedCaseDossier."""
        request = bundle.request
        ftype = interpreted.economic_formula.formula_type
        budget_dec = _q2(dossier.budget_usd)

        if not dossier.is_economic_formula_complete or ftype == "unresolved":
            rejected = [
                CandidateRejection(
                    ad_id=o.ad_id,
                    scope_id=o.scope_id,
                    reasons=["economic_formula_incomplete_or_unresolved"],
                    source_ids=list(o.source_ids),
                )
                for o in dossier.client_options
            ]
            return _build_infeasible_plan(
                dossier,
                rejected=rejected,
                binding=[
                    BindingConstraint(
                        constraint_type="all_candidates_ineligible",
                        target_id=dossier.case_id,
                        limit_value="complete_formula_required",
                        utilized_value="unresolved",
                        detail="Economic formula is incomplete or unresolved; failing closed.",
                    )
                ],
                explanation="Budget left unallocated because economic formula terms are unresolved.",
            )

        if budget_dec <= Decimal("0"):
            rejected = [
                CandidateRejection(
                    ad_id=o.ad_id,
                    scope_id=o.scope_id,
                    reasons=["zero_or_negative_request_budget"],
                    source_ids=list(o.source_ids),
                )
                for o in dossier.client_options
            ]
            return _build_infeasible_plan(
                dossier,
                rejected=rejected,
                binding=[
                    BindingConstraint(
                        constraint_type="request_budget",
                        target_id=dossier.case_id,
                        limit_value=f"${budget_dec}",
                        utilized_value="$0.00",
                        detail="Request budget is zero; no spend can be allocated.",
                    )
                ],
                explanation="Available rollout budget is $0.00; leave spending unallocated.",
            )

        if ftype == "fixed_bundle_projected_outcomes":
            return self._optimize_fixed_bundle(dossier, bundle, interpreted)

        if ftype in ("projected_fixed_block_outcomes", "projected_reservation_net_value"):
            return self._optimize_combinatorial_blocks_or_reservations(
                dossier, bundle, interpreted
            )

        return self._optimize_continuous_laminar(dossier, bundle, interpreted)

    def _optimize_fixed_bundle(
        self,
        dossier: IntegratedCaseDossier,
        bundle: CaseEvidenceBundle,
        interpreted: InterpretedRequest,
    ) -> DecisionPlan:
        """Exact subset enumeration over non-proratable fixed bundle options."""
        request = bundle.request
        budget_dec = _q2(dossier.budget_usd)
        plan_spec = interpreted.economic_formula.fixed_bundle_plan
        if plan_spec is None or not plan_spec.options:
            return _build_infeasible_plan(
                dossier,
                rejected=[],
                binding=[],
                explanation="No fixed bundle options available to optimize.",
            )

        options = plan_spec.options
        method: OptimizationMethod = "exact_branch_and_bound_enumeration"
        status: OptimizationStatus = "optimal"

        best_subset: tuple[FixedBundleOptionSpec, ...] = ()
        best_obj = Decimal("-1")
        best_spend = Decimal("0")
        rejected_notes: list[str] = []

        if len(options) <= _MAX_EXACT_ENUM_OPTIONS:
            for r_len in range(1, len(options) + 1):
                for subset in combinations(options, r_len):
                    ok, reasons, meta = check_fixed_bundle_subset_feasible(
                        subset, plan_spec, request, bundle
                    )
                    if not ok:
                        names = "+".join(o.option_name for o in subset)
                        rejected_notes.append(f"{names}: {', '.join(reasons)}")
                        continue
                    obj = Decimal(sum(o.projected_qualifying_outcomes for o in subset))
                    spend = meta["total_spend_usd"]
                    key_new = (obj, -spend, tuple(sorted(o.option_name for o in subset)))
                    key_best = (
                        best_obj,
                        -best_spend,
                        tuple(sorted(o.option_name for o in best_subset)),
                    )
                    if not best_subset or key_new > key_best:
                        best_subset = subset
                        best_obj = obj
                        best_spend = spend
        else:
            # Deterministic greedy fallback for unexpectedly large option counts
            method = "greedy_fallback"
            status = "feasible_suboptimal"
            ranked = sorted(
                options,
                key=lambda o: (
                    -(Decimal(o.projected_qualifying_outcomes) / Decimal(str(o.fixed_price_usd))),
                    o.option_name,
                ),
            )
            chosen: list[FixedBundleOptionSpec] = []
            for opt in ranked:
                trial = tuple(chosen + [opt])
                ok, _, meta = check_fixed_bundle_subset_feasible(
                    trial, plan_spec, request, bundle
                )
                if ok:
                    chosen.append(opt)
                    best_subset = tuple(chosen)
                    best_obj = Decimal(sum(o.projected_qualifying_outcomes for o in chosen))
                    best_spend = meta["total_spend_usd"]

        if not best_subset:
            return _build_infeasible_plan(
                dossier,
                rejected=[],
                binding=[
                    BindingConstraint(
                        constraint_type="fixed_bundle_cap",
                        target_id=request.case_id,
                        limit_value=f"${budget_dec}",
                        utilized_value="$0.00",
                        detail="No fixed bundle subset satisfied budget, SQLite caps, and secondary guardrails.",
                    )
                ],
                explanation="No fixed bundle option satisfied all budget, cap, and secondary guardrail constraints.",
            )

        # Aggregate legs into AllocationDecisionItems without duplicate (ad_id, scope_id)
        leg_map: dict[tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0"))
        leg_sources: dict[tuple[str, str], list[str]] = defaultdict(list)
        leg_notes: dict[tuple[str, str], list[str]] = defaultdict(list)
        for opt in best_subset:
            for leg in opt.legs:
                assert leg.scope_id is not None
                pair = (leg.ad_id, leg.scope_id)
                leg_map[pair] += _q2(Decimal(str(leg.spend_usd)))
                if opt.source_id not in leg_sources[pair]:
                    leg_sources[pair].append(opt.source_id)
                leg_notes[pair].append(opt.option_name)

        allocs = [
            AllocationDecisionItem(
                ad_variant_id=ad_id,
                scope_id=scope_id,
                allocation_usd=_q2(amount),
                outcome_quantity_kind="projected",
                option_name=", ".join(leg_notes[(ad_id, scope_id)]),
                basis_note=f"Fixed non-proratable option(s): {', '.join(leg_notes[(ad_id, scope_id)])}",
                source_ids=leg_sources[(ad_id, scope_id)],
            )
            for (ad_id, scope_id), amount in sorted(leg_map.items())
        ]

        total_alloc = _q2(sum((a.allocation_usd for a in allocs), Decimal("0")))
        unalloc = _q2(budget_dec - total_alloc)
        selected_names = [o.option_name for o in best_subset]

        binding = [
            BindingConstraint(
                constraint_type="fixed_bundle_cap",
                target_id=request.case_id,
                limit_value=f"budget=${budget_dec}, acct_limit={plan_spec.account_wide_secondary_limit_pct}%",
                utilized_value=f"spend=${total_alloc}, projected_outcomes={best_obj}",
                detail="; ".join(rejected_notes[:3]) if rejected_notes else "Selected optimal fixed bundle subset.",
            )
        ]

        return DecisionPlan(
            case_id=request.case_id,
            status=status,
            objective=dossier.primary_objective,
            formula_type=dossier.formula_type,
            outcome_quantity_kind="projected",
            optimization_method=method,
            allocations=allocs,
            selected_bundle_options=selected_names,
            budget_usd=budget_dec,
            total_allocated_usd=total_alloc,
            unallocated_budget_usd=unalloc,
            objective_value=best_obj,
            objective_unit="count",
            binding_constraints=binding,
            rejected_candidates=[],
            unresolved_uncertainties=_collect_uncertainties(dossier, allocs),
            decision_explanation=(
                f"Booked fixed bundle option(s) {', '.join(selected_names)} for ${total_alloc}, "
                f"projecting {best_obj} qualifying outcomes (unallocated ${unalloc})."
            ),
            evidence_refs=list(dossier.source_ids),
        )

    def _optimize_combinatorial_blocks_or_reservations(
        self,
        dossier: IntegratedCaseDossier,
        bundle: CaseEvidenceBundle,
        interpreted: InterpretedRequest,
    ) -> DecisionPlan:
        """Exact branch-and-bound / enumeration for indivisible fixed blocks or reservations."""
        request = bundle.request
        budget_dec = _q2(dossier.budget_usd)
        spec = interpreted.economic_formula
        ftype = spec.formula_type

        at_most_one = (
            (spec.fixed_block_projection.at_most_one_block if spec.fixed_block_projection else True)
            if ftype == "projected_fixed_block_outcomes"
            else ("use at most one" in request.question.lower() or "at most one" in request.question.lower())
        )

        # Build discrete eligible candidates with exact indivisible cost and value
        discrete_cands: list[tuple[CandidateOptionEvidence, Decimal, Decimal]] = []
        rejected: list[CandidateRejection] = []

        for opt in dossier.client_options:
            eligible, reasons = evaluate_candidate_eligibility(
                dossier, bundle, interpreted, opt
            )
            if not eligible:
                rejected.append(
                    CandidateRejection(
                        ad_id=opt.ad_id,
                        scope_id=opt.scope_id,
                        reasons=reasons,
                        source_ids=list(opt.source_ids),
                    )
                )
                continue

            if ftype == "projected_fixed_block_outcomes":
                assert spec.fixed_block_projection is not None
                block_opt = _find_fixed_block_option(
                    spec.fixed_block_projection.options, opt.ad_id, opt.scope_id
                )
                if block_opt is None:
                    rejected.append(
                        CandidateRejection(
                            ad_id=opt.ad_id,
                            scope_id=opt.scope_id,
                            reasons=["missing_fixed_block_quote"],
                            source_ids=list(opt.source_ids),
                        )
                    )
                    continue
                req_spend = _q2(Decimal(str(block_opt.quoted_block_usd)))
            else:
                term = _find_ad_term(spec.per_ad_terms, opt.ad_id, opt.scope_id)
                if term is None or term.reservation_price_usd is None:
                    rejected.append(
                        CandidateRejection(
                            ad_id=opt.ad_id,
                            scope_id=opt.scope_id,
                            reasons=["missing_reservation_price"],
                            source_ids=list(opt.source_ids),
                        )
                    )
                    continue
                req_spend = _q2(Decimal(str(term.reservation_price_usd)))

            eval_res = evaluate_economic_formula(
                spec,
                ad_id=opt.ad_id,
                scope_id=opt.scope_id,
                spend_usd=float(opt.spend_usd),
                qualifying_outcomes=opt.qualifying_outcomes,
                outcomes_status=opt.outcomes_status,
            )
            if not eval_res.ok or eval_res.value is None or Decimal(str(eval_res.value)) <= Decimal("0"):
                rejected.append(
                    CandidateRejection(
                        ad_id=opt.ad_id,
                        scope_id=opt.scope_id,
                        reasons=["non_positive_or_invalid_projected_value"],
                        source_ids=list(opt.source_ids),
                    )
                )
                continue

            # Indivisible price must independently fit budget, scope cap, and ad limit cap
            if req_spend > budget_dec or req_spend > opt.effective_max_spend_usd:
                rejected.append(
                    CandidateRejection(
                        ad_id=opt.ad_id,
                        scope_id=opt.scope_id,
                        reasons=[
                            f"indivisible_price_${req_spend}_exceeds_cap_${min(budget_dec, opt.effective_max_spend_usd)}"
                        ],
                        source_ids=list(opt.source_ids),
                    )
                )
                continue

            discrete_cands.append((opt, req_spend, Decimal(str(eval_res.value))))

        if not discrete_cands:
            return _build_infeasible_plan(
                dossier,
                rejected=rejected,
                binding=[
                    BindingConstraint(
                        constraint_type="all_candidates_ineligible",
                        target_id=request.case_id,
                        limit_value=f"${budget_dec}",
                        utilized_value="$0.00",
                        detail="No indivisible block or reservation option satisfied all constraints with positive value.",
                    )
                ],
                explanation="No eligible indivisible block or reservation offered positive value within caps.",
            )

        scopes_by_id = {s.scope_id: s for s in bundle.client_scopes}
        method: OptimizationMethod = "exact_branch_and_bound_enumeration"
        status: OptimizationStatus = "optimal"

        best_chosen: tuple[tuple[CandidateOptionEvidence, Decimal, Decimal], ...] = ()
        best_obj = Decimal("-1")

        max_r = 1 if at_most_one else len(discrete_cands)
        if at_most_one or len(discrete_cands) <= _MAX_EXACT_ENUM_OPTIONS:
            # Deterministic branch-and-bound / exact enumeration
            for r_len in range(1, max_r + 1):
                for subset in combinations(discrete_cands, r_len):
                    tot_s = sum((c[1] for c in subset), Decimal("0"))
                    if tot_s > budget_dec:
                        continue
                    scope_sums: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
                    cap_ok = True
                    for c_opt, c_spend, _ in subset:
                        scope_sums[c_opt.scope_id] += c_spend
                        sc = scopes_by_id.get(c_opt.scope_id)
                        if sc and sc.max_spend_usd is not None and scope_sums[c_opt.scope_id] > Decimal(str(sc.max_spend_usd)):
                            cap_ok = False
                            break
                    if not cap_ok:
                        continue
                    tot_v = sum((c[2] for c in subset), Decimal("0"))
                    key_new = (tot_v, -tot_s, tuple((c[0].ad_id, c[0].scope_id) for c in subset))
                    key_best = (
                        best_obj,
                        -sum((c[1] for c in best_chosen), Decimal("0")),
                        tuple((c[0].ad_id, c[0].scope_id) for c in best_chosen),
                    )
                    if not best_chosen or key_new > key_best:
                        best_chosen = subset
                        best_obj = tot_v
        else:
            method = "greedy_fallback"
            status = "feasible_suboptimal"
            ranked = sorted(discrete_cands, key=lambda c: (-(c[2] / c[1]), c[0].ad_id, c[0].scope_id))
            rem_b = budget_dec
            rem_sc = {
                s.scope_id: Decimal(str(s.max_spend_usd)) if s.max_spend_usd is not None else budget_dec
                for s in bundle.client_scopes
            }
            chosen_list = []
            for item in ranked:
                o, sp, val = item
                if sp <= rem_b and sp <= rem_sc.get(o.scope_id, Decimal("0")):
                    chosen_list.append(item)
                    rem_b -= sp
                    rem_sc[o.scope_id] -= sp
            best_chosen = tuple(chosen_list)
            best_obj = sum((c[2] for c in best_chosen), Decimal("0"))

        chosen_keys = {(c[0].ad_id, c[0].scope_id) for c in best_chosen}
        for c_opt, c_spend, c_val in discrete_cands:
            if (c_opt.ad_id, c_opt.scope_id) not in chosen_keys:
                rejected.append(
                    CandidateRejection(
                        ad_id=c_opt.ad_id,
                        scope_id=c_opt.scope_id,
                        reasons=[
                            f"not_selected_by_exact_combinatorial_search(value={c_val}, price=${c_spend})"
                        ],
                        source_ids=list(c_opt.source_ids),
                    )
                )

        allocs = [
            AllocationDecisionItem(
                ad_variant_id=c_opt.ad_id,
                scope_id=c_opt.scope_id,
                allocation_usd=c_spend,
                outcome_quantity_kind="projected",
                expected_primary_value=c_val,
                basis_note=f"Indivisible {ftype} exact booking (${c_spend})",
                source_ids=list(c_opt.source_ids),
            )
            for c_opt, c_spend, c_val in sorted(best_chosen, key=lambda x: (x[0].ad_id, x[0].scope_id))
        ]
        total_alloc = _q2(sum((a.allocation_usd for a in allocs), Decimal("0")))
        unalloc = _q2(budget_dec - total_alloc)
        final_obj = best_obj if ftype == "projected_fixed_block_outcomes" else _q2(best_obj)

        binding = [
            BindingConstraint(
                constraint_type="indivisible_block_or_reservation",
                target_id=request.case_id,
                limit_value=f"budget=${budget_dec}, at_most_one={at_most_one}",
                utilized_value=f"allocated=${total_alloc}, objective={final_obj}",
                detail=f"Exact combinatorial selection over {len(discrete_cands)} indivisible options.",
            )
        ]

        return DecisionPlan(
            case_id=request.case_id,
            status=status,
            objective=dossier.primary_objective,
            formula_type=ftype,
            outcome_quantity_kind="projected",
            optimization_method=method,
            allocations=allocs,
            selected_bundle_options=[],
            budget_usd=budget_dec,
            total_allocated_usd=total_alloc,
            unallocated_budget_usd=unalloc,
            objective_value=final_obj,
            objective_unit=objective_unit_for_request(request),
            binding_constraints=binding,
            rejected_candidates=rejected,
            unresolved_uncertainties=_collect_uncertainties(dossier, allocs),
            decision_explanation=(
                f"Selected {len(allocs)} indivisible option(s) totaling ${total_alloc} "
                f"(unallocated ${unalloc}) yielding projected {dossier.primary_objective}={final_obj}."
            ),
            evidence_refs=list(dossier.source_ids),
        )

    def _optimize_continuous_laminar(
        self,
        dossier: IntegratedCaseDossier,
        bundle: CaseEvidenceBundle,
        interpreted: InterpretedRequest,
    ) -> DecisionPlan:
        """Exact global LP water-filling over nested (ad, scope) -> scope -> request budget caps."""
        request = bundle.request
        budget_dec = _q2(dossier.budget_usd)
        spec = interpreted.economic_formula

        scored_cands: list[tuple[Decimal, CandidateOptionEvidence]] = []
        rejected: list[CandidateRejection] = []

        for opt in dossier.client_options:
            eligible, reasons = evaluate_candidate_eligibility(
                dossier, bundle, interpreted, opt
            )
            if not eligible:
                rejected.append(
                    CandidateRejection(
                        ad_id=opt.ad_id,
                        scope_id=opt.scope_id,
                        reasons=reasons,
                        source_ids=list(opt.source_ids),
                    )
                )
                continue
            eff = compute_candidate_marginal_efficiency(request, spec, opt)
            if eff is None or eff <= Decimal("0"):
                rejected.append(
                    CandidateRejection(
                        ad_id=opt.ad_id,
                        scope_id=opt.scope_id,
                        reasons=["non_positive_marginal_objective_efficiency"],
                        source_ids=list(opt.source_ids),
                    )
                )
                continue
            scored_cands.append((eff, opt))

        if not scored_cands:
            return _build_infeasible_plan(
                dossier,
                rejected=rejected,
                binding=[
                    BindingConstraint(
                        constraint_type="all_candidates_ineligible",
                        target_id=request.case_id,
                        limit_value=f"${budget_dec}",
                        utilized_value="$0.00",
                        detail="No eligible candidate passed all hard constraints.",
                    )
                ],
                explanation="No eligible candidate met confirmed outcome, guardrail, and compliance requirements; leave budget unallocated.",
            )

        # Deterministic sort by descending marginal objective value per dollar
        scored_cands.sort(key=lambda pair: (-pair[0], pair[1].ad_id, pair[1].scope_id))

        rem_budget = budget_dec
        rem_scope: dict[str, Decimal] = {}
        for sc in bundle.client_scopes:
            rem_scope[sc.scope_id] = (
                _q2(Decimal(str(sc.max_spend_usd)))
                if sc.max_spend_usd is not None
                else budget_dec
            )

        allocs: list[AllocationDecisionItem] = []
        binding: list[BindingConstraint] = []
        options_by_key = {(o.ad_id, o.scope_id): o for o in dossier.client_options}

        for eff, opt in scored_cands:
            sc_rem = rem_scope.get(opt.scope_id, Decimal("0"))
            ad_cap = (
                _q2(opt.ad_limit_max_spend_usd)
                if opt.ad_limit_max_spend_usd is not None
                else budget_dec
            )
            alloc_amt = _q2(min(rem_budget, sc_rem, ad_cap))

            if alloc_amt <= Decimal("0"):
                reason = (
                    "request_budget_exhausted"
                    if rem_budget <= Decimal("0")
                    else "scope_cap_exhausted_by_higher_efficiency_ad"
                )
                rejected.append(
                    CandidateRejection(
                        ad_id=opt.ad_id,
                        scope_id=opt.scope_id,
                        reasons=[reason],
                        source_ids=list(opt.source_ids),
                    )
                )
                continue

            rem_budget = _q2(rem_budget - alloc_amt)
            rem_scope[opt.scope_id] = _q2(sc_rem - alloc_amt)

            allocs.append(
                AllocationDecisionItem(
                    ad_variant_id=opt.ad_id,
                    scope_id=opt.scope_id,
                    allocation_usd=alloc_amt,
                    outcome_quantity_kind="confirmed",
                    expected_primary_value=opt.primary_value,
                    basis_note=(
                        f"Confirmed {dossier.primary_objective}={opt.primary_value} "
                        f"({eff:.4f} obj/$) within caps"
                    ),
                    source_ids=list(opt.source_ids),
                )
            )

            # Record binding caps for full audit trail
            if opt.ad_limit_max_spend_usd is not None and alloc_amt == ad_cap:
                binding.append(
                    BindingConstraint(
                        constraint_type="ad_limit_max_spend",
                        target_id=f"{opt.ad_id}:{opt.scope_id}",
                        limit_value=f"${ad_cap}",
                        utilized_value=f"${alloc_amt}",
                        detail=f"Ad-level cap reached for ({opt.ad_id}, {opt.scope_id}).",
                    )
                )
            if rem_scope[opt.scope_id] == Decimal("0"):
                binding.append(
                    BindingConstraint(
                        constraint_type="scope_max_spend",
                        target_id=opt.scope_id,
                        limit_value=f"${opt.scope_max_spend_usd}",
                        utilized_value=f"${opt.scope_max_spend_usd}",
                        detail=f"Scope cap fully utilized for {opt.scope_id}.",
                    )
                )
            if any(not r.allows_cross_scope_transfer for r in opt.restrictions):
                binding.append(
                    BindingConstraint(
                        constraint_type="local_non_transferable",
                        target_id=f"{opt.ad_id}:{opt.scope_id}",
                        limit_value="local_only",
                        utilized_value=f"${alloc_amt}",
                        detail="Operational stock/capacity cannot transfer across scopes.",
                    )
                )

        if rem_budget == Decimal("0"):
            binding.append(
                BindingConstraint(
                    constraint_type="request_budget",
                    target_id=request.case_id,
                    limit_value=f"${budget_dec}",
                    utilized_value=f"${budget_dec}",
                    detail="Total request budget fully allocated.",
                )
            )

        total_alloc = _q2(sum((a.allocation_usd for a in allocs), Decimal("0")))
        unalloc = _q2(budget_dec - total_alloc)
        obj_val = compute_plan_objective_value(request, spec, allocs, options_by_key)

        return DecisionPlan(
            case_id=request.case_id,
            status="optimal",
            objective=dossier.primary_objective,
            formula_type=dossier.formula_type,
            outcome_quantity_kind="confirmed",
            optimization_method="exact_laminar_greedy",
            allocations=allocs,
            selected_bundle_options=[],
            budget_usd=budget_dec,
            total_allocated_usd=total_alloc,
            unallocated_budget_usd=unalloc,
            objective_value=obj_val,
            objective_unit=objective_unit_for_request(request),
            binding_constraints=binding,
            rejected_candidates=rejected,
            unresolved_uncertainties=_collect_uncertainties(dossier, allocs),
            decision_explanation=(
                f"Allocated ${total_alloc} across {len(allocs)} confirmed compliant placement(s) "
                f"by descending {dossier.primary_objective} efficiency; ${unalloc} left unallocated."
            ),
            evidence_refs=list(dossier.source_ids),
        )
