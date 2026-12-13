"""Primary objective and secondary guardrail metric calculations."""

from __future__ import annotations

from typing import Sequence

from .models import (
    DeliveryRecord,
    MarketingRequest,
    OutcomeReport,
    PrimaryMetricResult,
    SecondaryMetricResult,
    SecondaryReport,
)
from .temporal import parse_iso_date


def compute_settles_after_deadline(
    settles_on: str | None,
    decision_deadline: str | None,
) -> bool | None:
    """Return True if settles_on is strictly after decision_deadline, else False/None."""
    if not settles_on or not decision_deadline:
        return None
    return parse_iso_date(settles_on) > parse_iso_date(decision_deadline)


def aggregate_outcomes(
    deliveries: Sequence[DeliveryRecord],
    latest_outcomes: dict[tuple[str, str, str], OutcomeReport],
    success_event: str,
) -> tuple[
    int | None,
    str,
    str | None,
    tuple[OutcomeReport, ...],
    tuple[OutcomeReport, ...],
]:
    """Aggregate qualifying outcomes and collect funnel reports across deliveries.

    Returns (qualifying_outcomes, status, settles_on, outcome_reports, funnel_reports).
    """
    matched_outcomes: list[OutcomeReport] = []
    matched_funnels: list[OutcomeReport] = []

    for delivery in deliveries:
        for (did, event, stage), report in latest_outcomes.items():
            if did != delivery.delivery_id:
                continue
            if stage == "funnel":
                matched_funnels.append(report)
            elif stage == "outcome" and event == success_event:
                matched_outcomes.append(report)

    matched_outcomes.sort(key=lambda r: (r.delivery_id, r.report_id))
    matched_funnels.sort(key=lambda r: (r.delivery_id, r.event, r.report_id))

    pending_dates = [
        r.settles_on for r in matched_outcomes if r.is_pending and r.settles_on
    ]
    settles_on = max(pending_dates) if pending_dates else None

    if len(matched_outcomes) < len(deliveries) or not deliveries:
        if any(r.is_pending for r in matched_outcomes):
            return None, "pending", settles_on, tuple(matched_outcomes), tuple(matched_funnels)
        return None, "unavailable", None, tuple(matched_outcomes), tuple(matched_funnels)

    if any(r.is_pending for r in matched_outcomes):
        return None, "pending", settles_on, tuple(matched_outcomes), tuple(matched_funnels)

    total = sum(r.count for r in matched_outcomes if r.count is not None)
    return total, "confirmed", None, tuple(matched_outcomes), tuple(matched_funnels)


def compute_primary_metric(
    request: MarketingRequest,
    spend_usd: float,
    qualifying_outcomes: int | None,
    outcomes_status: str,
    settles_on: str | None = None,
) -> PrimaryMetricResult:
    """Compute primary objective metric without inventing missing economic terms."""
    obj = request.objective
    after_deadline = compute_settles_after_deadline(
        settles_on,
        request.decision_deadline,
    )

    if obj == "cost_per_outcome":
        if outcomes_status != "confirmed" or qualifying_outcomes is None:
            return PrimaryMetricResult(
                name=obj,
                value=None,
                unit="USD",
                status=outcomes_status,
                settles_on=settles_on,
                settles_after_deadline=after_deadline,
            )
        if qualifying_outcomes == 0:
            return PrimaryMetricResult(
                name=obj,
                value=None,
                unit="USD",
                status="unavailable",
                note="zero_qualifying_outcomes",
            )
        raw = spend_usd / qualifying_outcomes
        return PrimaryMetricResult(
            name=obj,
            value=round(raw, 2),
            raw_value=raw,
            unit="USD",
            status="confirmed",
        )

    if obj == "max_confirmed_outcomes":
        if outcomes_status != "confirmed" or qualifying_outcomes is None:
            return PrimaryMetricResult(
                name=obj,
                value=None,
                unit="count",
                status=outcomes_status,
                settles_on=settles_on,
                settles_after_deadline=after_deadline,
            )
        return PrimaryMetricResult(
            name=obj,
            value=qualifying_outcomes,
            raw_value=qualifying_outcomes,
            unit="count",
            status="confirmed",
        )

    if obj == "net_value":
        if outcomes_status != "confirmed" or qualifying_outcomes is None:
            return PrimaryMetricResult(
                name=obj,
                value=None,
                unit="USD",
                status=outcomes_status,
                settles_on=settles_on,
                settles_after_deadline=after_deadline,
            )
        if request.outcome_value_usd is None:
            return PrimaryMetricResult(
                name=obj,
                value=None,
                unit="USD",
                status="unavailable",
                note="missing_outcome_value_usd_preserve_question_terms",
            )
        incentive = request.incentive_cost_usd or 0.0
        unit_contribution = request.outcome_value_usd - incentive
        raw = qualifying_outcomes * unit_contribution - spend_usd
        return PrimaryMetricResult(
            name=obj,
            value=round(raw, 2),
            raw_value=raw,
            unit="USD",
            status="confirmed",
        )

    raise ValueError(f"Unsupported objective: {obj}")


def evaluate_secondary_guardrail(
    value_pct: float,
    operator: str,
    limit_pct: float,
) -> bool:
    """Evaluate inclusive <= or >= secondary metric limit."""
    if operator == "<=":
        return value_pct <= limit_pct
    if operator == ">=":
        return value_pct >= limit_pct
    raise ValueError(f"Unsupported secondary operator: {operator}")


def _is_partial_window(
    delivery: DeliveryRecord,
    report: SecondaryReport,
) -> bool:
    """Return True when a settled secondary report covers fewer days than window_days."""
    if report.is_pending or report.window_days <= 0:
        return False
    elapsed_days = (
        parse_iso_date(report.reported_on) - parse_iso_date(delivery.delivery_date)
    ).days
    return elapsed_days < report.window_days


def compute_secondary_metric(
    request: MarketingRequest,
    deliveries: Sequence[DeliveryRecord],
    latest_secondary: dict[tuple[str, str], SecondaryReport],
) -> tuple[SecondaryMetricResult, tuple[SecondaryReport, ...]]:
    """Compute pooled secondary guardrail metric and limit check across deliveries."""
    paired: list[tuple[DeliveryRecord, SecondaryReport]] = []
    for delivery in deliveries:
        rep = latest_secondary.get((delivery.delivery_id, request.secondary_metric))
        if rep is not None:
            paired.append((delivery, rep))
    paired.sort(key=lambda pair: (pair[1].delivery_id, pair[1].report_id))
    matched = [rep for _, rep in paired]

    base_kwargs = {
        "name": request.secondary_metric,
        "unit": "percent",
        "operator": request.secondary_operator,
        "limit": request.secondary_limit_pct,
    }

    if not deliveries or len(matched) < len(deliveries):
        pending_reports = [r for r in matched if r.is_pending]
        if pending_reports:
            settles_dates = [r.settles_on for r in pending_reports if r.settles_on]
            settles_on = max(settles_dates) if settles_dates else None
            return (
                SecondaryMetricResult(
                    **base_kwargs,
                    value=None,
                    status="pending",
                    meets_limit=None,
                    settles_on=settles_on,
                    settles_after_deadline=compute_settles_after_deadline(
                        settles_on,
                        request.decision_deadline,
                    ),
                ),
                tuple(matched),
            )
        return (
            SecondaryMetricResult(
                **base_kwargs,
                value=None,
                status="unavailable",
                meets_limit=None,
            ),
            tuple(matched),
        )

    if any(r.is_pending for r in matched):
        pending_reports = [r for r in matched if r.is_pending]
        settles_dates = [r.settles_on for r in pending_reports if r.settles_on]
        settles_on = max(settles_dates) if settles_dates else None
        known_denoms = [r.denominator for r in matched if r.denominator is not None]
        return (
            SecondaryMetricResult(
                **base_kwargs,
                value=None,
                status="pending",
                meets_limit=None,
                denominator=sum(known_denoms) if len(known_denoms) == len(matched) else None,
                window_days=max(r.window_days for r in matched),
                settles_on=settles_on,
                settles_after_deadline=compute_settles_after_deadline(
                    settles_on,
                    request.decision_deadline,
                ),
            ),
            tuple(matched),
        )

    total_num = sum(r.numerator for r in matched if r.numerator is not None)
    total_den = sum(r.denominator for r in matched if r.denominator is not None)
    window_days = max(r.window_days for r in matched)

    if total_den == 0:
        return (
            SecondaryMetricResult(
                **base_kwargs,
                value=None,
                status="unavailable",
                meets_limit=None,
                numerator=total_num,
                denominator=0,
                window_days=window_days,
            ),
            tuple(matched),
        )

    raw_pct = (total_num / total_den) * 100.0
    if any(_is_partial_window(delivery, rep) for delivery, rep in paired):
        return (
            SecondaryMetricResult(
                **base_kwargs,
                value=round(raw_pct, 2),
                status="partial_window",
                meets_limit=None,
                numerator=total_num,
                denominator=total_den,
                window_days=window_days,
            ),
            tuple(matched),
        )

    meets = evaluate_secondary_guardrail(
        value_pct=raw_pct,
        operator=request.secondary_operator,
        limit_pct=request.secondary_limit_pct,
    )
    return (
        SecondaryMetricResult(
            **base_kwargs,
            value=round(raw_pct, 2),
            status="confirmed",
            meets_limit=meets,
            numerator=total_num,
            denominator=total_den,
            window_days=window_days,
        ),
        tuple(matched),
    )
