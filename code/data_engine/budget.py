"""Spend limit, remaining capacity, and budget reconciliation calculations."""

from __future__ import annotations

from collections import defaultdict
from typing import Mapping, Sequence

from .models import (
    AdCreative,
    AdLimit,
    AdScopeEvaluation,
    AllocationCandidate,
    BudgetReconciliation,
    CapacitySummary,
    CaseScope,
    MarketingRequest,
)


_FLOAT_TOL = 1e-6


def compute_implied_capacity_spend_cap(
    remaining_capacity: int | None,
    spend_usd: float,
    qualifying_outcomes: int | None,
    outcomes_status: str,
) -> float | None:
    """Estimate implied USD ceiling from remaining_capacity using confirmed historical CPO.

    Returns None when remaining_capacity is None or when historical cost per outcome
    cannot be defensibly established (e.g., pending/unavailable/zero outcomes or zero spend).
    """
    if remaining_capacity is None:
        return None
    if remaining_capacity <= 0:
        return 0.0
    if outcomes_status != "confirmed" or qualifying_outcomes is None or qualifying_outcomes <= 0:
        return None
    if spend_usd <= 0:
        return None
    historical_cpo = spend_usd / qualifying_outcomes
    return round(remaining_capacity * historical_cpo, 2)


def compute_capacity_summary(
    request: MarketingRequest,
    ad: AdCreative,
    scope: CaseScope,
    ad_limit: AdLimit | None,
    spend_usd: float = 0.0,
    qualifying_outcomes: int | None = None,
    outcomes_status: str = "unavailable",
) -> CapacitySummary:
    """Compute effective spend ceiling, operational capacity flags, and eligibility."""
    reasons: list[str] = []

    if scope.is_peer_scope or scope.case_id != request.case_id:
        reasons.append("scope_not_owned_by_case")
    if scope.eligible != 1:
        reasons.append("ineligible_scope")
    if ad.is_peer:
        reasons.append("peer_ad_excluded")
    if scope.max_spend_usd is not None and scope.max_spend_usd <= 0:
        reasons.append("scope_max_spend_zero")
    if ad_limit is not None:
        if ad_limit.max_spend_usd is not None and ad_limit.max_spend_usd <= 0:
            reasons.append("ad_limit_max_spend_zero")
        if ad_limit.remaining_capacity is not None and ad_limit.remaining_capacity <= 0:
            reasons.append("ad_limit_remaining_capacity_zero")
    if request.budget_usd <= 0:
        reasons.append("zero_request_budget")

    remaining_cap = ad_limit.remaining_capacity if ad_limit else None
    has_op_cap = remaining_cap is not None
    implied_cap = compute_implied_capacity_spend_cap(
        remaining_capacity=remaining_cap,
        spend_usd=spend_usd,
        qualifying_outcomes=qualifying_outcomes,
        outcomes_status=outcomes_status,
    )
    if remaining_cap is not None and remaining_cap <= 0:
        implied_assumption: str | None = "zero_remaining_capacity"
    elif implied_cap is not None:
        implied_assumption = (
            "advisory_estimate_assuming_constant_historical_cost_per_outcome"
        )
    else:
        implied_assumption = None

    fundable = len(reasons) == 0
    if not fundable:
        effective_max = 0.0
    else:
        caps = [request.budget_usd]
        if scope.max_spend_usd is not None:
            caps.append(scope.max_spend_usd)
        if ad_limit is not None and ad_limit.max_spend_usd is not None:
            caps.append(ad_limit.max_spend_usd)
        effective_max = round(min(caps), 2)

    return CapacitySummary(
        ad_id=ad.ad_id,
        scope_id=scope.scope_id,
        fundable=fundable,
        ineligible_reasons=tuple(reasons),
        request_budget_usd=request.budget_usd,
        scope_max_spend_usd=scope.max_spend_usd,
        ad_limit_max_spend_usd=ad_limit.max_spend_usd if ad_limit else None,
        remaining_capacity=remaining_cap,
        effective_max_spend_usd=effective_max,
        ad_limit_id=ad_limit.limit_id if ad_limit else None,
        has_operational_capacity_cap=has_op_cap,
        implied_capacity_spend_cap_usd=implied_cap,
        implied_capacity_spend_cap_assumption=implied_assumption,
    )


def _validate_primary_readiness(
    request: MarketingRequest,
    ev: AdScopeEvaluation,
) -> str | None:
    """Validate objective-specific primary outcome readiness for an allocation."""
    ad_id = ev.ad.ad_id
    scope_id = ev.scope.scope_id

    if ev.outcomes_status != "confirmed" or ev.qualifying_outcomes is None:
        return (
            f"Primary outcome evidence is {ev.outcomes_status} for ({ad_id}, {scope_id}); "
            "cannot allocate without confirmed outcomes"
        )

    if request.objective == "cost_per_outcome":
        if ev.qualifying_outcomes <= 0 or ev.primary.status != "confirmed":
            return (
                f"Confirmed qualifying outcomes are zero/unavailable for cost_per_outcome "
                f"on ({ad_id}, {scope_id})"
            )
    elif request.objective == "net_value":
        if ev.primary.status == "confirmed" and ev.primary.value is not None and ev.primary.value <= 0:
            return (
                f"Confirmed net_value ({ev.primary.value}) is non-positive for ({ad_id}, {scope_id})"
            )
        if ev.qualifying_outcomes == 0 and ev.spend_usd > 0:
            return (
                f"Zero confirmed outcomes with positive historical spend yield non-positive "
                f"net_value for ({ad_id}, {scope_id})"
            )
    elif request.objective == "max_confirmed_outcomes":
        if ev.primary.status != "confirmed":
            return f"Primary metric status is {ev.primary.status} for ({ad_id}, {scope_id})"
    else:
        return f"Unsupported objective: {request.objective}"

    return None


def reconcile_allocations(
    request: MarketingRequest,
    allocations: Sequence[AllocationCandidate],
    scopes_by_id: Mapping[str, CaseScope],
    ads_by_id: Mapping[str, AdCreative],
    limits_by_key: Mapping[tuple[str, str], AdLimit],
    evaluations_by_key: Mapping[tuple[str, str], AdScopeEvaluation] | None = None,
    require_confirmed_secondary: bool = True,
    require_confirmed_primary: bool = True,
    explicit_capacity_cpo_by_key: Mapping[tuple[str, str], float] | None = None,
) -> BudgetReconciliation:
    """Validate proposed allocations against eligibility, caps, guardrails, and budget."""
    errors: list[str] = []
    scope_totals: dict[str, float] = defaultdict(float)
    ad_scope_totals: dict[tuple[str, str], float] = defaultdict(float)
    seen_pairs: set[tuple[str, str]] = set()
    total_allocated = 0.0

    for item in allocations:
        ad_id = item.ad_variant_id
        scope_id = item.scope_id
        amount = float(item.allocation_usd)

        if amount < 0:
            errors.append(f"Negative allocation for ({ad_id}, {scope_id}): {amount}")
            continue
        if amount == 0:
            errors.append(f"Zero-dollar allocation entry should be omitted: ({ad_id}, {scope_id})")
            continue

        pair_key = (scope_id, ad_id)
        if pair_key in seen_pairs:
            errors.append(f"Duplicate allocation entry for ({ad_id}, {scope_id})")
        seen_pairs.add(pair_key)

        total_allocated += amount
        scope_totals[scope_id] += amount
        ad_scope_totals[pair_key] += amount

        scope = scopes_by_id.get(scope_id)
        if scope is None:
            errors.append(f"Unknown scope_id: {scope_id}")
        else:
            if scope.case_id != request.case_id:
                errors.append(f"Scope {scope_id} does not belong to {request.case_id}")
            if scope.eligible != 1:
                errors.append(f"Scope {scope_id} is ineligible (eligible={scope.eligible})")

        ad = ads_by_id.get(ad_id)
        if ad is None:
            errors.append(f"Unknown ad_variant_id: {ad_id}")
        elif ad.is_peer:
            errors.append(f"Peer ad {ad_id} cannot receive client allocation")

        if evaluations_by_key is not None:
            ev = evaluations_by_key.get((ad_id, scope_id))
            if ev is None:
                errors.append(f"No historical delivery evidence for ({ad_id}, {scope_id})")
            else:
                if require_confirmed_primary:
                    primary_err = _validate_primary_readiness(request, ev)
                    if primary_err is not None:
                        errors.append(primary_err)
                if require_confirmed_secondary and ev.secondary.meets_limit is not True:
                    errors.append(
                        f"Secondary guardrail not confirmed passing for ({ad_id}, {scope_id}): "
                        f"status={ev.secondary.status}, meets_limit={ev.secondary.meets_limit}"
                    )

    for (scope_id, ad_id), ad_scope_sum in ad_scope_totals.items():
        limit = limits_by_key.get((scope_id, ad_id))
        if limit is not None:
            if limit.remaining_capacity is not None and limit.remaining_capacity <= 0:
                errors.append(
                    f"Ad limit {limit.limit_id} has zero remaining_capacity for ({ad_id}, {scope_id})"
                )
            if limit.max_spend_usd is not None and ad_scope_sum > limit.max_spend_usd + _FLOAT_TOL:
                errors.append(
                    f"Combined allocation {ad_scope_sum} exceeds ad limit {limit.max_spend_usd} "
                    f"({limit.limit_id}) for ({ad_id}, {scope_id})"
                )
            if (
                explicit_capacity_cpo_by_key is not None
                and limit.remaining_capacity is not None
                and limit.remaining_capacity > 0
                and (ad_id, scope_id) in explicit_capacity_cpo_by_key
            ):
                explicit_cpo = explicit_capacity_cpo_by_key[(ad_id, scope_id)]
                if explicit_cpo <= 0:
                    errors.append(
                        f"Explicit capacity CPO must be positive for ({ad_id}, {scope_id}): {explicit_cpo}"
                    )
                else:
                    explicit_cap = round(limit.remaining_capacity * explicit_cpo, 2)
                    if ad_scope_sum > explicit_cap + _FLOAT_TOL:
                        errors.append(
                            f"Combined allocation {ad_scope_sum} exceeds explicit operational capacity "
                            f"spend cap {explicit_cap} (remaining_capacity={limit.remaining_capacity}, "
                            f"explicit_cpo={explicit_cpo}) for ({ad_id}, {scope_id})"
                        )

    for scope_id, scope_sum in scope_totals.items():
        scope = scopes_by_id.get(scope_id)
        if scope and scope.max_spend_usd is not None and scope_sum > scope.max_spend_usd + _FLOAT_TOL:
            errors.append(
                f"Scope {scope_id} total {scope_sum} exceeds scope max_spend_usd {scope.max_spend_usd}"
            )

    if total_allocated > request.budget_usd + _FLOAT_TOL:
        errors.append(
            f"Total allocated {total_allocated} exceeds request budget {request.budget_usd}"
        )

    unallocated = round(request.budget_usd - total_allocated, 2)
    return BudgetReconciliation(
        valid=len(errors) == 0,
        budget_usd=round(request.budget_usd, 2),
        total_allocated_usd=round(total_allocated, 2),
        unallocated_budget_usd=unallocated,
        errors=tuple(errors),
    )
