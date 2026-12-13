"""Deterministic experiment cost, audience-size, and schedule feasibility planner."""

from __future__ import annotations

import math
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_EVEN

from agent.interpretation_schemas import InterpretedRequest, TestQuoteSpec
from data_engine.models import CaseEvidenceBundle, MarketingRequest

from .schemas import ABTestAssessment, ExperimentPlan, ExperimentSlotEvaluation


_TWO_DP = Decimal("0.01")


def _to_dec(val: float | int | str) -> Decimal:
    return Decimal(str(val)).quantize(_TWO_DP, rounding=ROUND_HALF_EVEN)


def evaluate_test_slot(
    quote: TestQuoteSpec,
    available_for_test_usd: Decimal | None = None,
) -> ExperimentSlotEvaluation:
    """Evaluate one TestQuoteSpec using exact Decimal costs and explicit schedule math.

    Never fabricates test start dates, delivery days, or fits_deadline when
    schedule inputs are incomplete.
    """
    setup_dec = _to_dec(quote.setup_fee_usd) if quote.setup_fee_usd is not None else Decimal("0.00")
    arm_dec = _to_dec(quote.arm_cost_usd) if quote.arm_cost_usd is not None else None
    fixed_dec = _to_dec(quote.fixed_total_cost_usd) if quote.fixed_total_cost_usd is not None else None

    if fixed_dec is not None:
        estimated_cost = fixed_dec + setup_dec
    elif arm_dec is not None:
        estimated_cost = (Decimal(quote.num_arms) * arm_dec + setup_dec).quantize(
            _TWO_DP, rounding=ROUND_HALF_EVEN
        )
    else:
        raise ValueError(
            f"TestQuoteSpec {quote.source_id} has neither arm_cost_usd nor fixed_total_cost_usd."
        )

    infeasibility_reasons: list[str] = []

    fits_budget: bool | None = None
    if available_for_test_usd is not None:
        fits_budget = available_for_test_usd >= estimated_cost
        if not fits_budget:
            shortfall = (estimated_cost - available_for_test_usd).quantize(
                _TWO_DP, rounding=ROUND_HALF_EVEN
            )
            infeasibility_reasons.append(
                f"Test cost ${estimated_cost} exceeds remaining budget ${available_for_test_usd} by ${shortfall}."
            )

    has_sufficient_audience: bool | None = None
    if quote.available_per_arm is not None and quote.recipients_per_arm is not None:
        has_sufficient_audience = quote.available_per_arm >= quote.recipients_per_arm
        if not has_sufficient_audience:
            infeasibility_reasons.append(
                f"Approved unique users per arm ({quote.available_per_arm}) is below required minimum ({quote.recipients_per_arm})."
            )

    delivery_days: int | None = None
    computed_result_date: str | None = None
    fits_deadline: bool | None = None

    effective_start = quote.slot_start_date
    if quote.clearance_start_date and (
        effective_start is None or quote.clearance_start_date > effective_start
    ):
        effective_start = quote.clearance_start_date

    if (
        quote.schedule_complete
        and effective_start is not None
        and quote.recipients_per_arm is not None
        and quote.daily_capacity_per_arm is not None
        and quote.daily_capacity_per_arm > 0
        and quote.review_delay_days is not None
    ):
        delivery_days = math.ceil(quote.recipients_per_arm / quote.daily_capacity_per_arm)
        start_dt = date.fromisoformat(effective_start)
        result_dt = start_dt + timedelta(days=delivery_days + quote.review_delay_days)
        computed_result_date = result_dt.isoformat()

        if quote.stated_result_deadline is not None:
            fits_deadline = computed_result_date <= quote.stated_result_deadline
            if not fits_deadline:
                infeasibility_reasons.append(
                    f"Computed result date {computed_result_date} exceeds stated deadline {quote.stated_result_deadline}."
                )

    overall_feasible: bool | None = None
    if infeasibility_reasons:
        overall_feasible = False
    elif (
        quote.schedule_complete
        and (fits_deadline is True or quote.stated_result_deadline is None)
        and (has_sufficient_audience is not False)
        and (fits_budget is not False)
    ):
        if fits_budget is True or available_for_test_usd is None:
            overall_feasible = True if (fits_budget is True and (fits_deadline is True or quote.stated_result_deadline is None)) else None

    return ExperimentSlotEvaluation(
        slot_label=quote.slot_label,
        scope_id=quote.scope_id,
        ad_id=quote.ad_id,
        source_id=quote.source_id,
        provenance=quote.provenance,
        num_arms=quote.num_arms,
        arm_cost_usd=arm_dec,
        fixed_total_cost_usd=fixed_dec,
        setup_fee_usd=setup_dec,
        estimated_cost_usd=estimated_cost,
        available_for_test_usd=available_for_test_usd,
        fits_budget=fits_budget,
        slot_start_date=effective_start,
        clearance_start_date=quote.clearance_start_date,
        recipients_per_arm=quote.recipients_per_arm,
        available_per_arm=quote.available_per_arm,
        daily_capacity_per_arm=quote.daily_capacity_per_arm,
        delivery_days=delivery_days,
        review_delay_days=quote.review_delay_days,
        computed_result_date=computed_result_date,
        stated_result_deadline=quote.stated_result_deadline,
        fits_deadline=fits_deadline,
        has_sufficient_audience=has_sufficient_audience,
        schedule_complete=quote.schedule_complete,
        missing_schedule_fields=list(quote.missing_schedule_fields),
        overall_feasible=overall_feasible,
        infeasibility_reasons=infeasibility_reasons,
    )


class ExperimentPlanner:
    """Constructs grounded ExperimentPlan structures from quotes, confounders, and metrics."""

    def build_plan(
        self,
        request: MarketingRequest,
        bundle: CaseEvidenceBundle,
        interpreted: InterpretedRequest,
        ab_assessments: list[ABTestAssessment] | None = None,
        available_for_test_usd: Decimal | None = None,
    ) -> ExperimentPlan | None:
        """Build an ExperimentPlan when completed/proposed test reasoning applies."""
        if (
            interpreted.relevant_experiment_mode == "none"
            and not interpreted.test_quotes
            and not (ab_assessments or [])
        ):
            return None

        slot_evals = [
            evaluate_test_slot(q, available_for_test_usd=available_for_test_usd)
            for q in interpreted.test_quotes
        ]

        recommended_slot: str | None = None
        feasible_slots = [s for s in slot_evals if s.overall_feasible is True]
        if feasible_slots:
            feasible_slots.sort(
                key=lambda s: (-(s.recipients_per_arm or 0), s.estimated_cost_usd)
            )
            recommended_slot = feasible_slots[0].slot_label

        notes: list[str] = []
        source_ids: list[str] = [request.case_id]
        for s in slot_evals:
            if s.source_id not in source_ids:
                source_ids.append(s.source_id)
            if not s.schedule_complete and s.missing_schedule_fields:
                notes.append(
                    f"Slot quote ({s.source_id}) lacks explicit schedule inputs "
                    f"({', '.join(s.missing_schedule_fields)}); no test completion date fabricated."
                )

        varied: list[str] = []
        held_fixed: list[str] = [
            "target audience",
            "platform and placement",
            "offer and qualifying event definition",
            "equal media spend per arm",
        ]
        if ab_assessments:
            for ab in ab_assessments:
                if not ab.is_isolated:
                    varied.append(f"Isolate single element from confounded {ab.comparison_id}")
                    notes.append(
                        f"Follow-up test required because {ab.comparison_id} varied multiple factors ({'; '.join(ab.confounders)})."
                    )
        if not varied and interpreted.relevant_experiment_mode in ("proposed_experiment", "both"):
            varied.append("Proposed single-factor creative or copy variation vs. current control")

        op_str = f"{request.secondary_metric} {request.secondary_operator} {request.secondary_limit_pct:g}%"
        decision_rule = (
            f"Switch to the treatment variant only after both arms settle if primary objective "
            f"({request.objective} for {request.success_event}) improves while {op_str} holds."
        )

        return ExperimentPlan(
            case_id=request.case_id,
            experiment_mode=interpreted.relevant_experiment_mode,
            slot_evaluations=slot_evals,
            recommended_slot_label=recommended_slot,
            arms=["Control (current ad)", "Treatment (isolated edit)"]
            if interpreted.relevant_experiment_mode in ("proposed_experiment", "both")
            else [],
            varied=varied,
            held_fixed=held_fixed,
            decision_rule=decision_rule
            if interpreted.relevant_experiment_mode in ("proposed_experiment", "both")
            else None,
            notes=notes,
            source_ids=source_ids,
        )
