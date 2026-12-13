"""Exact Decimal objective calculations and marginal efficiency scoring (no eval/exec)."""

from __future__ import annotations

from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_EVEN
from typing import Iterable, Mapping

from agent.economic_parser import evaluate_economic_formula
from agent.interpretation_schemas import EconomicFormulaSpec, FixedBundleOptionSpec
from data_engine.models import MarketingRequest

from .allocation import AllocationDecisionItem
from .schemas import CandidateOptionEvidence


_TWO_DP = Decimal("0.01")


def round_2dp(value: Decimal) -> Decimal:
    """Round Decimal currency/rate values to 2 decimal places using half-even rounding."""
    return value.quantize(_TWO_DP, rounding=ROUND_HALF_EVEN)


def objective_unit_for_request(request: MarketingRequest) -> str:
    """Return canonical metric unit for the request's primary objective."""
    if request.objective in ("cost_per_outcome", "net_value"):
        return "USD"
    return "count"


def compute_candidate_marginal_efficiency(
    request: MarketingRequest,
    formula_spec: EconomicFormulaSpec,
    opt: CandidateOptionEvidence,
) -> Decimal | None:
    """Compute marginal objective value per $1.00 spent for continuous allocation ranking.

    Higher returned Decimal means strictly better candidate priority across all
    three baseline continuous objectives:
    - cost_per_outcome: expected qualifying outcomes per $1 (inverse of CPO)
    - net_value: net value contribution per $1 historical spend (ROI/ROAS efficiency)
    - max_confirmed_outcomes: expected confirmed qualifying outcomes per $1 spent
    Returns None when candidate cannot generate positive objective improvement.
    """
    if opt.outcomes_status != "confirmed" or opt.qualifying_outcomes is None:
        return None
    if opt.spend_usd <= Decimal("0"):
        return None

    if request.objective == "cost_per_outcome":
        if opt.qualifying_outcomes <= 0:
            return None
        return Decimal(opt.qualifying_outcomes) / opt.spend_usd

    if request.objective == "max_confirmed_outcomes":
        if opt.qualifying_outcomes <= 0:
            return None
        return Decimal(opt.qualifying_outcomes) / opt.spend_usd

    # objective == "net_value"
    econ_res = evaluate_economic_formula(
        formula_spec,
        ad_id=opt.ad_id,
        scope_id=opt.scope_id,
        spend_usd=float(opt.spend_usd),
        qualifying_outcomes=opt.qualifying_outcomes,
        outcomes_status=opt.outcomes_status,
    )
    if not econ_res.ok or econ_res.value is None:
        return None
    hist_net = Decimal(str(econ_res.value))
    if hist_net <= Decimal("0"):
        return None
    return hist_net / opt.spend_usd


def compute_projected_block_outcomes(
    quoted_block_usd: Decimal,
    historical_spend_usd: Decimal,
    qualifying_outcomes: int,
) -> int | None:
    """Compute exact floored projected whole outcomes for an indivisible fixed block."""
    if historical_spend_usd <= Decimal("0") or quoted_block_usd <= Decimal("0"):
        return None
    ratio = quoted_block_usd / historical_spend_usd
    raw = ratio * Decimal(qualifying_outcomes)
    return int(raw.to_integral_value(rounding=ROUND_FLOOR))


def compute_plan_objective_value(
    request: MarketingRequest,
    formula_spec: EconomicFormulaSpec,
    allocations: Iterable[AllocationDecisionItem],
    options_by_key: Mapping[tuple[str, str], CandidateOptionEvidence],
    selected_bundle_options: Iterable[FixedBundleOptionSpec] = (),
) -> Decimal | None:
    """Independently compute the aggregate objective value for a proposed allocation list."""
    alloc_list = list(allocations)
    if not alloc_list:
        return None

    ftype = formula_spec.formula_type

    if ftype == "fixed_bundle_projected_outcomes":
        bundle_opts = list(selected_bundle_options)
        if not bundle_opts:
            return None
        return Decimal(sum(o.projected_qualifying_outcomes for o in bundle_opts))

    if ftype in ("projected_fixed_block_outcomes", "projected_reservation_net_value"):
        total = Decimal("0")
        for item in alloc_list:
            opt = options_by_key.get((item.ad_variant_id, item.scope_id))
            if opt is None:
                return None
            eval_res = evaluate_economic_formula(
                formula_spec,
                ad_id=opt.ad_id,
                scope_id=opt.scope_id,
                spend_usd=float(opt.spend_usd),
                qualifying_outcomes=opt.qualifying_outcomes,
                outcomes_status=opt.outcomes_status,
            )
            if not eval_res.ok or eval_res.value is None:
                return None
            total += Decimal(str(eval_res.value))
        if ftype == "projected_fixed_block_outcomes":
            return total.to_integral_value(rounding=ROUND_FLOOR)
        return round_2dp(total)

    # Continuous / scaled objectives: cost_per_outcome, max_confirmed_outcomes, net_value
    if request.objective == "cost_per_outcome":
        total_alloc = sum((item.allocation_usd for item in alloc_list), Decimal("0"))
        expected_outcomes = Decimal("0")
        for item in alloc_list:
            opt = options_by_key.get((item.ad_variant_id, item.scope_id))
            if opt is None or opt.spend_usd <= Decimal("0") or not opt.qualifying_outcomes:
                return None
            expected_outcomes += item.allocation_usd * (Decimal(opt.qualifying_outcomes) / opt.spend_usd)
        if expected_outcomes <= Decimal("0"):
            return None
        return round_2dp(total_alloc / expected_outcomes)

    if request.objective == "max_confirmed_outcomes":
        expected_outcomes = Decimal("0")
        for item in alloc_list:
            opt = options_by_key.get((item.ad_variant_id, item.scope_id))
            if opt is None or opt.spend_usd <= Decimal("0") or opt.qualifying_outcomes is None:
                return None
            expected_outcomes += item.allocation_usd * (Decimal(opt.qualifying_outcomes) / opt.spend_usd)
        return round_2dp(expected_outcomes)

    # Continuous net_value (csv_unit_net_value / per_ad_direct_contribution)
    total_net = Decimal("0")
    for item in alloc_list:
        opt = options_by_key.get((item.ad_variant_id, item.scope_id))
        if opt is None or opt.spend_usd <= Decimal("0") or opt.qualifying_outcomes is None:
            return None
        eff = compute_candidate_marginal_efficiency(request, formula_spec, opt)
        if eff is None:
            return None
        total_net += item.allocation_usd * eff
    return round_2dp(total_net)
