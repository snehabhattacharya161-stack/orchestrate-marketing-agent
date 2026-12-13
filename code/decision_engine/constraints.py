"""Deterministic fail-closed candidate eligibility and hard constraint enforcement."""

from __future__ import annotations

from decimal import Decimal
from typing import Mapping

from agent.economic_parser import check_min_confirmed_outcomes, evaluate_economic_formula
from agent.interpretation_schemas import (
    FixedBlockOptionSpec,
    FixedBundleOptionSpec,
    FixedBundlePlanSpec,
    InterpretedRequest,
)
from data_engine.models import CaseEvidenceBundle, MarketingRequest

from .schemas import CandidateOptionEvidence, IntegratedCaseDossier


def _check_secondary_rate(rate_pct: Decimal, operator: str, limit_pct: Decimal) -> bool:
    if operator == "<=":
        return rate_pct <= limit_pct
    if operator == ">=":
        return rate_pct >= limit_pct
    return False


def evaluate_candidate_eligibility(
    dossier: IntegratedCaseDossier,
    bundle: CaseEvidenceBundle,
    interpreted: InterpretedRequest,
    opt: CandidateOptionEvidence,
) -> tuple[bool, list[str]]:
    """Fail-closed eligibility check for continuous & single-option candidate allocations."""
    reasons: list[str] = []

    if not dossier.is_economic_formula_complete:
        reasons.append("economic_formula_incomplete_or_unresolved")
    if dossier.budget_usd <= Decimal("0"):
        reasons.append("zero_or_negative_request_budget")
    if opt.ad_source == "peer":
        reasons.append("peer_ad_excluded")
    if not opt.scope_owned_by_case:
        reasons.append("scope_not_owned_by_case")
    if not opt.scope_eligible:
        reasons.append("ineligible_scope")
    if not opt.fundable_by_data_engine:
        for r in opt.blocking_reasons:
            if r not in reasons:
                reasons.append(r)
    if opt.effective_max_spend_usd <= Decimal("0"):
        reasons.append("effective_max_spend_zero")
    if opt.remaining_capacity is not None and opt.remaining_capacity <= 0:
        reasons.append("remaining_capacity_zero")

    # Enforce typed restrictions (creative compliance, date clearances, hard funding blocks)
    for rec in opt.restrictions:
        if rec.blocks_fundability or rec.resolution_status in (
            "resolved_blocked",
            "resolved_non_compliant",
            "unresolved_pending_evidence",
        ):
            reasons.append(f"{rec.restriction_type}:{rec.resolution_status}:{rec.explanation}")

    # Confirmed outcome & deadline gating
    if opt.outcomes_status != "confirmed" or opt.qualifying_outcomes is None:
        reasons.append(f"outcomes_not_confirmed:{opt.outcomes_status}")
    if opt.primary_settles_after_deadline is True:
        reasons.append(f"primary_settles_after_deadline:{opt.primary_settles_on}")
    if opt.secondary_settles_after_deadline is True:
        reasons.append(f"secondary_settles_after_deadline:{opt.secondary_settles_on}")

    # Minimum confirmed outcomes threshold constraint
    if not check_min_confirmed_outcomes(
        interpreted.min_confirmed_outcomes_constraint,
        opt.qualifying_outcomes,
        opt.outcomes_status,
    ):
        reasons.append("min_confirmed_outcomes_constraint_failed")

    # Secondary metric guardrail must be confirmed & compliant
    if opt.secondary_status != "confirmed" or opt.secondary_meets_limit is not True:
        reasons.append(
            f"secondary_guardrail_not_confirmed_passing(status={opt.secondary_status}, meets={opt.secondary_meets_limit})"
        )

    # Objective-specific feasibility check via Decimal evaluator
    ftype = interpreted.economic_formula.formula_type
    if ftype not in ("fixed_bundle_projected_outcomes",):
        if dossier.primary_objective == "cost_per_outcome":
            if opt.qualifying_outcomes is None or opt.qualifying_outcomes <= 0:
                reasons.append("zero_qualifying_outcomes_cpo_undefined")
        elif dossier.primary_objective == "net_value":
            ev_res = evaluate_economic_formula(
                interpreted.economic_formula,
                ad_id=opt.ad_id,
                scope_id=opt.scope_id,
                spend_usd=float(opt.spend_usd),
                qualifying_outcomes=opt.qualifying_outcomes,
                outcomes_status=opt.outcomes_status,
            )
            if not ev_res.ok or ev_res.value is None:
                reasons.append(f"net_value_evaluation_failed:{','.join(ev_res.missing_inputs)}")
            elif Decimal(str(ev_res.value)) <= Decimal("0"):
                reasons.append(f"non_positive_net_value:{ev_res.value}")
        elif dossier.primary_objective == "max_confirmed_outcomes":
            if ftype == "projected_fixed_block_outcomes":
                ev_res = evaluate_economic_formula(
                    interpreted.economic_formula,
                    ad_id=opt.ad_id,
                    scope_id=opt.scope_id,
                    spend_usd=float(opt.spend_usd),
                    qualifying_outcomes=opt.qualifying_outcomes,
                    outcomes_status=opt.outcomes_status,
                )
                if not ev_res.ok or ev_res.value is None or int(ev_res.value) <= 0:
                    reasons.append("projected_fixed_block_evaluation_failed_or_non_positive")
            elif opt.qualifying_outcomes is None or opt.qualifying_outcomes <= 0:
                reasons.append("zero_confirmed_outcomes")

    return len(reasons) == 0, list(dict.fromkeys(reasons))


def check_fixed_bundle_subset_feasible(
    subset: tuple[FixedBundleOptionSpec, ...],
    plan_spec: FixedBundlePlanSpec,
    request: MarketingRequest,
    bundle: CaseEvidenceBundle,
) -> tuple[bool, list[str], dict[str, Decimal]]:
    """Validate a subset of FixedBundleOptionSpecs against exclusivity, SQLite caps, and secondary limits."""
    reasons: list[str] = []
    if not subset:
        return False, ["empty_subset"], {}

    chosen_names = {opt.option_name for opt in subset}
    for opt in subset:
        overlap = chosen_names.intersection(opt.mutually_exclusive_with)
        if overlap:
            reasons.append(
                f"mutual_exclusion_violated:{opt.option_name}_conflicts_with_{sorted(overlap)}"
            )

    total_spend = sum((Decimal(str(opt.fixed_price_usd)) for opt in subset), Decimal("0"))
    if total_spend > Decimal(str(request.budget_usd)):
        reasons.append(f"exceeds_request_budget:{total_spend}>{request.budget_usd}")

    scopes_by_id = {s.scope_id: s for s in bundle.client_scopes}
    ads_by_id = {a.ad_id: a for a in bundle.campaign_ads}
    evals_by_key = {(ev.ad.ad_id, ev.scope.scope_id): ev for ev in bundle.client_evaluations}

    scope_totals: dict[str, Decimal] = {}
    ad_scope_totals: dict[tuple[str, str], Decimal] = {}
    market_installs: dict[str, int] = {}
    market_uninstalls: dict[str, int] = {}

    for opt in subset:
        for leg in opt.legs:
            if leg.scope_id is None:
                reasons.append(f"unresolved_leg_scope:{opt.option_name}:{leg.region}")
                continue
            sc = scopes_by_id.get(leg.scope_id)
            ad = ads_by_id.get(leg.ad_id)
            if sc is None or sc.case_id != request.case_id or sc.eligible != 1:
                reasons.append(f"ineligible_leg_scope:{leg.scope_id}")
            if ad is None or ad.is_peer:
                reasons.append(f"ineligible_or_peer_leg_ad:{leg.ad_id}")

            leg_spend = Decimal(str(leg.spend_usd))
            scope_totals[leg.scope_id] = scope_totals.get(leg.scope_id, Decimal("0")) + leg_spend
            ad_scope_totals[(leg.scope_id, leg.ad_id)] = (
                ad_scope_totals.get((leg.scope_id, leg.ad_id), Decimal("0")) + leg_spend
            )
            mkt_key = leg.region.strip().lower()
            market_installs[mkt_key] = market_installs.get(mkt_key, 0) + leg.projected_installs
            market_uninstalls[mkt_key] = market_uninstalls.get(mkt_key, 0) + leg.projected_uninstalls

    for sc_id, sc_sum in scope_totals.items():
        sc = scopes_by_id.get(sc_id)
        if sc and sc.max_spend_usd is not None and sc_sum > Decimal(str(sc.max_spend_usd)):
            reasons.append(f"exceeds_scope_cap:{sc_id}:{sc_sum}>{sc.max_spend_usd}")

    for (sc_id, ad_id), pair_sum in ad_scope_totals.items():
        ev = evals_by_key.get((ad_id, sc_id))
        if ev and ev.ad_limit:
            if ev.ad_limit.max_spend_usd is not None and pair_sum > Decimal(str(ev.ad_limit.max_spend_usd)):
                reasons.append(f"exceeds_ad_limit:{ad_id}:{sc_id}:{pair_sum}>{ev.ad_limit.max_spend_usd}")
            if ev.ad_limit.remaining_capacity is not None and ev.ad_limit.remaining_capacity <= 0:
                reasons.append(f"zero_remaining_capacity:{ad_id}:{sc_id}")

    # Account-wide combined projected secondary check
    tot_installs = sum(opt.projected_installs for opt in subset)
    tot_uninstalls = sum(opt.projected_uninstalls for opt in subset)
    if tot_installs <= 0:
        reasons.append("zero_projected_installs")
    elif plan_spec.account_wide_secondary_limit_pct is not None:
        acct_rate = Decimal(tot_uninstalls) * Decimal("100") / Decimal(tot_installs)
        acc_limit = Decimal(str(plan_spec.account_wide_secondary_limit_pct))
        if not _check_secondary_rate(acct_rate, request.secondary_operator, acc_limit):
            reasons.append(
                f"account_wide_secondary_limit_failed:{acct_rate:.2f}%{request.secondary_operator}{acc_limit}%"
            )

    # Optional per-market projected secondary check (e.g., case_442 12% per market cap)
    if plan_spec.per_market_secondary_limit_pct is not None:
        mkt_limit = Decimal(str(plan_spec.per_market_secondary_limit_pct))
        for mkt, m_inst in market_installs.items():
            if m_inst <= 0:
                reasons.append(f"zero_market_projected_installs:{mkt}")
                continue
            m_rate = Decimal(market_uninstalls.get(mkt, 0)) * Decimal("100") / Decimal(m_inst)
            if not _check_secondary_rate(m_rate, request.secondary_operator, mkt_limit):
                reasons.append(
                    f"per_market_secondary_limit_failed:{mkt}:{m_rate:.2f}%>{mkt_limit}%"
                )

    return len(reasons) == 0, reasons, {"total_spend_usd": total_spend}
