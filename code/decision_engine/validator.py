"""Independent second-pass DecisionPlan validator (never trusts optimizer flags)."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, ROUND_HALF_EVEN

from agent.economic_parser import (
    _find_ad_term,
    _find_fixed_block_option,
    check_min_confirmed_outcomes,
    evaluate_economic_formula,
)
from agent.interpretation_schemas import InterpretedRequest
from data_engine import AllocationCandidate, CaseEvidenceBundle, MarketingDataEngine

from .allocation import DecisionPlan, ValidationCheckResult, ValidationReport, ValidationRoute
from .constraints import check_fixed_bundle_subset_feasible
from .objective import compute_plan_objective_value
from .schemas import IntegratedCaseDossier


_TWO_DP = Decimal("0.01")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(_TWO_DP, rounding=ROUND_HALF_EVEN)


class IndependentDecisionValidator:
    """Recomputes and verifies every constraint, cap, restriction, and objective independently."""

    def __init__(self, data_engine: MarketingDataEngine) -> None:
        self.data_engine = data_engine

    def validate(
        self,
        plan: DecisionPlan,
        dossier: IntegratedCaseDossier,
        bundle: CaseEvidenceBundle,
        interpreted: InterpretedRequest,
    ) -> ValidationReport:
        """Independently audit a DecisionPlan against raw bundle data and interpreted rules."""
        request = bundle.request
        budget_dec = _q2(Decimal(str(request.budget_usd)))
        checks: list[ValidationCheckResult] = []
        errors: list[str] = []

        # 1. Case identity consistency
        id_ok = (
            plan.case_id == request.case_id == dossier.case_id == interpreted.case_id
            and plan.objective == request.objective
        )
        checks.append(
            ValidationCheckResult(
                check_name="identity_and_objective_match",
                passed=id_ok,
                detail=f"plan=({plan.case_id}, {plan.objective}) vs request=({request.case_id}, {request.objective})",
            )
        )
        if not id_ok:
            errors.append("Plan case_id or objective does not match authoritative CSV request.")

        # 2. Budget math, duplicates, positive allocations
        seen_pairs: set[tuple[str, str]] = set()
        recomputed_total = Decimal("0.00")
        math_ok = True
        dup_ok = True

        for item in plan.allocations:
            pair = (item.ad_variant_id, item.scope_id)
            if item.allocation_usd <= Decimal("0"):
                math_ok = False
                errors.append(f"Non-positive allocation amount for {pair}: {item.allocation_usd}")
            if pair in seen_pairs:
                dup_ok = False
                errors.append(f"Duplicate allocation detected for {pair}")
            seen_pairs.add(pair)
            recomputed_total = _q2(recomputed_total + item.allocation_usd)

        recomputed_unalloc = _q2(budget_dec - recomputed_total)
        if recomputed_total > budget_dec:
            math_ok = False
            errors.append(f"Total allocated ${recomputed_total} exceeds request budget ${budget_dec}")
        if recomputed_total != _q2(plan.total_allocated_usd) or recomputed_unalloc != _q2(plan.unallocated_budget_usd):
            math_ok = False
            errors.append(
                f"Budget arithmetic mismatch: plan=({plan.total_allocated_usd}, {plan.unallocated_budget_usd}) "
                f"vs recomputed=({recomputed_total}, {recomputed_unalloc})"
            )

        checks.append(
            ValidationCheckResult(
                check_name="duplicate_allocation_prevention",
                passed=dup_ok,
                detail=f"Checked {len(plan.allocations)} entries for duplicate (ad_variant_id, scope_id).",
            )
        )
        checks.append(
            ValidationCheckResult(
                check_name="budget_reconciliation",
                passed=math_ok,
                detail=f"budget=${budget_dec}, allocated=${recomputed_total}, unallocated=${recomputed_unalloc}",
            )
        )

        options_by_key = {(o.ad_id, o.scope_id): o for o in dossier.client_options}
        scopes_by_id = {s.scope_id: s for s in bundle.client_scopes}
        ads_by_id = {a.ad_id: a for a in bundle.campaign_ads}
        evals_by_key = {(ev.ad.ad_id, ev.scope.scope_id): ev for ev in bundle.client_evaluations}

        # 3. Independent scope ownership, ad non-peer, and restriction/cap checks
        caps_ok = True
        restrictions_ok = True
        scope_sums: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
        ad_scope_sums: dict[tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0.00"))

        for item in plan.allocations:
            pair = (item.ad_variant_id, item.scope_id)
            sc = scopes_by_id.get(item.scope_id)
            ad = ads_by_id.get(item.ad_variant_id)
            if sc is None or sc.case_id != request.case_id or sc.eligible != 1:
                caps_ok = False
                errors.append(f"Scope {item.scope_id} is missing, foreign, or ineligible.")
            if ad is None or ad.is_peer:
                caps_ok = False
                errors.append(f"Ad {item.ad_variant_id} is missing or a peer creative.")
            scope_sums[item.scope_id] += item.allocation_usd
            ad_scope_sums[(item.scope_id, item.ad_variant_id)] += item.allocation_usd

            opt = options_by_key.get(pair)
            if opt is None:
                restrictions_ok = False
                errors.append(f"No integrated option evidence exists for {pair}.")
            else:
                for rec in opt.restrictions:
                    if rec.blocks_fundability or rec.resolution_status in (
                        "resolved_blocked",
                        "resolved_non_compliant",
                        "unresolved_pending_evidence",
                    ):
                        restrictions_ok = False
                        errors.append(
                            f"Blocked/unresolved restriction {rec.restriction_id} violated by {pair}: {rec.explanation}"
                        )
                if opt.primary_settles_after_deadline is True or opt.secondary_settles_after_deadline is True:
                    restrictions_ok = False
                    errors.append(f"Option {pair} settles after decision_deadline {request.decision_deadline}.")

        for sc_id, sc_total in scope_sums.items():
            sc = scopes_by_id.get(sc_id)
            if sc and sc.max_spend_usd is not None and sc_total > _q2(Decimal(str(sc.max_spend_usd))):
                caps_ok = False
                errors.append(f"Scope {sc_id} aggregate spend ${sc_total} exceeds cap ${sc.max_spend_usd}.")

        for (sc_id, ad_id), pair_total in ad_scope_sums.items():
            ev = evals_by_key.get((ad_id, sc_id))
            if ev and ev.ad_limit:
                lim = ev.ad_limit
                if lim.max_spend_usd is not None and pair_total > _q2(Decimal(str(lim.max_spend_usd))):
                    caps_ok = False
                    errors.append(f"Ad limit {lim.limit_id} exceeded: ${pair_total} > ${lim.max_spend_usd}.")
                if lim.remaining_capacity is not None and lim.remaining_capacity <= 0:
                    caps_ok = False
                    errors.append(f"Ad limit {lim.limit_id} has zero remaining_capacity.")

        checks.append(
            ValidationCheckResult(
                check_name="eligibility_and_spend_caps",
                passed=caps_ok,
                detail="Verified scope ownership/eligibility, peer exclusion, scope sums, and ad-level caps.",
            )
        )
        checks.append(
            ValidationCheckResult(
                check_name="restriction_and_deadline_compliance",
                passed=restrictions_ok,
                detail="Verified creative, slot, date-clearance, hard-funding restrictions and settlement deadlines.",
            )
        )

        # 4. Route-separated Primary & Secondary Verification (DO NOT weaken require_confirmed_primary!)
        spec = interpreted.economic_formula
        ftype = spec.formula_type
        route: ValidationRoute
        route_ok = True
        selected_bundle_objs = []

        if not plan.allocations:
            route = "empty_allocation_check"
            if plan.status != "infeasible":
                route_ok = False
                errors.append("Empty allocation plan must be labeled status='infeasible'.")
        elif ftype in (
            "projected_fixed_block_outcomes",
            "fixed_bundle_projected_outcomes",
            "projected_reservation_net_value",
        ):
            route = "projected_combinatorial_validation"
            if not interpreted.is_economic_formula_complete:
                route_ok = False
                errors.append("Projected plan cannot be accepted when economic formula is incomplete.")
            if plan.outcome_quantity_kind != "projected":
                route_ok = False
                errors.append("Projected combinatorial plan must label outcome_quantity_kind='projected'.")

            if ftype == "fixed_bundle_projected_outcomes":
                fb_spec = spec.fixed_bundle_plan
                if fb_spec is None:
                    route_ok = False
                    errors.append("Missing FixedBundlePlanSpec.")
                else:
                    opts_by_name = {o.option_name: o for o in fb_spec.options}
                    chosen = tuple(
                        opts_by_name[name]
                        for name in plan.selected_bundle_options
                        if name in opts_by_name
                    )
                    if len(chosen) != len(plan.selected_bundle_options) or not chosen:
                        route_ok = False
                        errors.append("Invalid or missing selected_bundle_options.")
                    else:
                        ok_b, b_reasons, _ = check_fixed_bundle_subset_feasible(
                            chosen, fb_spec, request, bundle
                        )
                        if not ok_b:
                            route_ok = False
                            errors.extend(b_reasons)
                        # Verify exact non-proratable leg reconstruction
                        expected_legs: dict[tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0.00"))
                        for opt in chosen:
                            for leg in opt.legs:
                                if leg.scope_id is None:
                                    route_ok = False
                                    errors.append(f"Bundle leg {leg.region} missing scope_id.")
                                    continue
                                expected_legs[(leg.ad_id, leg.scope_id)] += _q2(Decimal(str(leg.spend_usd)))
                        actual_legs = {(a.ad_variant_id, a.scope_id): _q2(a.allocation_usd) for a in plan.allocations}
                        if actual_legs != dict(expected_legs):
                            route_ok = False
                            errors.append(
                                f"Fixed bundle allocations {actual_legs} were prorated or differ from exact legs {dict(expected_legs)}."
                            )
                        selected_bundle_objs = list(chosen)

            elif ftype == "projected_fixed_block_outcomes":
                assert spec.fixed_block_projection is not None
                if spec.fixed_block_projection.at_most_one_block and len(plan.allocations) > 1:
                    route_ok = False
                    errors.append("at_most_one_block violated: more than one block allocated.")
                for item in plan.allocations:
                    ev = evals_by_key.get((item.ad_variant_id, item.scope_id))
                    bopt = _find_fixed_block_option(
                        spec.fixed_block_projection.options, item.ad_variant_id, item.scope_id
                    )
                    if ev is None or bopt is None:
                        route_ok = False
                        errors.append(f"Missing fixed block spec/eval for ({item.ad_variant_id}, {item.scope_id}).")
                        continue
                    if item.allocation_usd != _q2(Decimal(str(bopt.quoted_block_usd))):
                        route_ok = False
                        errors.append(
                            f"Indivisible block allocation ${item.allocation_usd} does not match exact quote ${bopt.quoted_block_usd}."
                        )
                    if ev.outcomes_status != "confirmed" or ev.secondary.meets_limit is not True:
                        route_ok = False
                        errors.append("Fixed block base delivery lacks confirmed outcomes or secondary compliance.")
                    if not check_min_confirmed_outcomes(
                        interpreted.min_confirmed_outcomes_constraint,
                        ev.qualifying_outcomes,
                        ev.outcomes_status,
                    ):
                        route_ok = False
                        errors.append("Fixed block fails minimum confirmed outcomes constraint.")

            elif ftype == "projected_reservation_net_value":
                at_most_one = "use at most one" in request.question.lower() or "at most one" in request.question.lower()
                if at_most_one and len(plan.allocations) > 1:
                    route_ok = False
                    errors.append("Reservation plan violated single-selection constraint.")
                for item in plan.allocations:
                    ev = evals_by_key.get((item.ad_variant_id, item.scope_id))
                    term = _find_ad_term(spec.per_ad_terms, item.ad_variant_id, item.scope_id)
                    if ev is None or term is None or term.reservation_price_usd is None:
                        route_ok = False
                        errors.append(f"Missing reservation price/eval for ({item.ad_variant_id}, {item.scope_id}).")
                        continue
                    if item.allocation_usd != _q2(Decimal(str(term.reservation_price_usd))):
                        route_ok = False
                        errors.append(
                            f"Reservation allocation ${item.allocation_usd} must equal full reservation_price ${term.reservation_price_usd}."
                        )
                    if ev.outcomes_status != "confirmed" or ev.secondary.meets_limit is not True:
                        route_ok = False
                        errors.append("Reservation base delivery lacks confirmed outcomes or secondary compliance.")
                    ev_res = evaluate_economic_formula(
                        spec,
                        ad_id=ev.ad.ad_id,
                        scope_id=ev.scope.scope_id,
                        spend_usd=ev.spend_usd,
                        qualifying_outcomes=ev.qualifying_outcomes,
                        outcomes_status=ev.outcomes_status,
                    )
                    if not ev_res.ok or ev_res.value is None or Decimal(str(ev_res.value)) <= Decimal("0"):
                        route_ok = False
                        errors.append("Projected reservation net value must be strictly positive.")
        else:
            # Confirmed historical validation: strictly invoke Phase 1 reconcile_case_allocations with require_confirmed_primary=True!
            route = "confirmed_historical_reconciliation"
            if not interpreted.is_economic_formula_complete:
                route_ok = False
                errors.append("Cannot allocate confirmed plan with incomplete economic formula.")
            if plan.outcome_quantity_kind != "confirmed":
                route_ok = False
                errors.append("Standard historical plan must mark outcome_quantity_kind='confirmed'.")

            candidates = [
                AllocationCandidate(
                    ad_variant_id=item.ad_variant_id,
                    scope_id=item.scope_id,
                    allocation_usd=float(item.allocation_usd),
                )
                for item in plan.allocations
            ]
            # For per_ad_direct_contribution, net_value formula uses custom question terms rather than CSV outcome_value_usd;
            # check primary confirmed outcomes strictly via Phase 1 + custom net_value positivity
            if ftype == "per_ad_direct_contribution":
                rec = self.data_engine.reconcile_case_allocations(
                    bundle,
                    candidates,
                    require_confirmed_secondary=True,
                    require_confirmed_primary=False,
                )
                if not rec.valid:
                    route_ok = False
                    errors.extend(rec.errors)
                for item in plan.allocations:
                    ev = evals_by_key.get((item.ad_variant_id, item.scope_id))
                    if ev is None or ev.outcomes_status != "confirmed" or ev.qualifying_outcomes is None:
                        route_ok = False
                        errors.append(f"Outcomes not confirmed for ({item.ad_variant_id}, {item.scope_id}).")
                        continue
                    ev_res = evaluate_economic_formula(
                        spec,
                        ad_id=ev.ad.ad_id,
                        scope_id=ev.scope.scope_id,
                        spend_usd=ev.spend_usd,
                        qualifying_outcomes=ev.qualifying_outcomes,
                        outcomes_status=ev.outcomes_status,
                    )
                    if not ev_res.ok or ev_res.value is None or Decimal(str(ev_res.value)) <= Decimal("0"):
                        route_ok = False
                        errors.append("Per-ad direct contribution net value must be confirmed and positive.")
            else:
                rec = self.data_engine.reconcile_case_allocations(
                    bundle,
                    candidates,
                    require_confirmed_secondary=True,
                    require_confirmed_primary=True,
                )
                if not rec.valid:
                    route_ok = False
                    errors.extend(rec.errors)

            # Enforce MinConfirmedOutcomesConstraint independently
            for item in plan.allocations:
                ev = evals_by_key.get((item.ad_variant_id, item.scope_id))
                if ev is None or not check_min_confirmed_outcomes(
                    interpreted.min_confirmed_outcomes_constraint,
                    ev.qualifying_outcomes,
                    ev.outcomes_status,
                ):
                    route_ok = False
                    errors.append(
                        f"Allocation ({item.ad_variant_id}, {item.scope_id}) failed min_confirmed_outcomes check."
                    )

        checks.append(
            ValidationCheckResult(
                check_name=route,
                passed=route_ok,
                detail=f"Completed {route} validation route cleanly." if route_ok else f"Failed {route}.",
            )
        )

        # 5. Independent objective value recomputation
        recomputed_obj = compute_plan_objective_value(
            request=request,
            formula_spec=spec,
            allocations=plan.allocations,
            options_by_key=options_by_key,
            selected_bundle_options=selected_bundle_objs,
        )
        obj_ok = True
        if plan.allocations:
            if recomputed_obj is None or plan.objective_value is None:
                obj_ok = False
                errors.append("Objective value missing or non-computable for non-empty allocations.")
            elif abs(recomputed_obj - plan.objective_value) > Decimal("0.01"):
                obj_ok = False
                errors.append(
                    f"Objective value mismatch: plan={plan.objective_value} vs recomputed={recomputed_obj}"
                )
        checks.append(
            ValidationCheckResult(
                check_name="objective_value_recomputation",
                passed=obj_ok,
                detail=f"plan={plan.objective_value}, recomputed={recomputed_obj}",
            )
        )

        all_valid = len(errors) == 0 and all(c.passed for c in checks)
        return ValidationReport(
            valid=all_valid,
            validation_route=route,
            recomputed_total_allocated_usd=recomputed_total,
            recomputed_unallocated_budget_usd=recomputed_unalloc,
            recomputed_objective_value=recomputed_obj,
            checks=checks,
            errors=list(dict.fromkeys(errors)),
        )
