"""Tests for Phase 2B / 2B.1 RequestInterpreter and Decimal economic formula parser."""

from __future__ import annotations

import csv
import json
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Sequence

import pytest

from agent import (
    BaseLLMClient,
    LLMMessage,
    LLMResponse,
    RequestInterpreter,
    TokenUsage,
    ToolDefinition,
    build_economic_formula_spec,
    evaluate_economic_formula,
)
from agent.economic_parser import check_min_confirmed_outcomes
from agent.interpretation_schemas import (
    EconomicFormulaSpec,
    LLMInterpretationOverlay,
    PerAdContributionTerm,
)
from data_engine import MarketingDataEngine, MarketingRequest


class _OverlayMockLLM(BaseLLMClient):
    """Mock LLM returning a predetermined LLMInterpretationOverlay JSON payload."""

    def __init__(self, overlay: LLMInterpretationOverlay) -> None:
        self.provider_name = "mock"
        self.model_name = "mock-gemini"
        self._overlay = overlay

    def generate(
        self,
        messages: Sequence[LLMMessage],
        tools: Sequence[ToolDefinition] = (),
        expect_json: bool = False,
    ) -> LLMResponse:
        return LLMResponse(
            text=self._overlay.model_dump_json(),
            usage=TokenUsage(provider="mock", model="mock-gemini", model_calls=1),
        )


def _make_req(**overrides) -> MarketingRequest:
    base = dict(
        case_id="case_test",
        campaign_id="campaign_01",
        question="Allocate $100 across eligible ads.",
        as_of="2026-06-10",
        decision_deadline="2026-06-12",
        budget_usd=100.0,
        objective="cost_per_outcome",
        success_event="fulfilled_order",
        outcome_value_usd=None,
        incentive_cost_usd=None,
        secondary_metric="return_rate",
        secondary_operator="<=",
        secondary_limit_pct=10.0,
    )
    base.update(overrides)
    return MarketingRequest(**base)


def test_all_three_primary_objectives_deterministic_formulas() -> None:
    """Verify structured formulas and Decimal evaluation for all three baseline objectives."""
    req_cpo = _make_req(objective="cost_per_outcome")
    spec_cpo, _, _, _ = build_economic_formula_spec(req_cpo)
    assert spec_cpo.formula_type == "cost_per_outcome"
    res_cpo = evaluate_economic_formula(spec_cpo, "ad_1", "s1", spend_usd=90.0, qualifying_outcomes=10, outcomes_status="confirmed")
    assert res_cpo.ok is True
    assert res_cpo.value == 9.0
    assert res_cpo.outcome_quantity_kind == "confirmed"

    req_max = _make_req(objective="max_confirmed_outcomes")
    spec_max, _, _, _ = build_economic_formula_spec(req_max)
    assert spec_max.formula_type == "max_confirmed_outcomes"
    res_max = evaluate_economic_formula(spec_max, "ad_1", "s1", spend_usd=90.0, qualifying_outcomes=14, outcomes_status="confirmed")
    assert res_max.ok is True
    assert res_max.value == 14
    assert res_max.outcome_quantity_kind == "confirmed"

    req_nv = _make_req(objective="net_value", outcome_value_usd=30.0, incentive_cost_usd=2.5)
    spec_nv, _, _, _ = build_economic_formula_spec(req_nv)
    assert spec_nv.formula_type == "csv_unit_net_value"
    res_nv = evaluate_economic_formula(spec_nv, "ad_1", "s1", spend_usd=50.0, qualifying_outcomes=10, outcomes_status="confirmed")
    assert res_nv.ok is True
    assert res_nv.value == 225.0


def test_all_6_per_ad_direct_contribution_cases_exact_decimal() -> None:
    """Verify all 6 scored per_ad_direct_contribution cases against independent Decimal math."""
    engine = MarketingDataEngine.from_repo_root()
    interp = RequestInterpreter(engine)
    scored = engine.load_scored_requests()

    direct_cases = [
        r for r in scored
        if r.objective == "net_value" and r.outcome_value_usd is None and r.incentive_cost_usd is None
    ]
    assert len(direct_cases) == 6

    for req in direct_cases:
        bundle = engine.build_case_bundle(req)
        ir = interp.interpret(req)
        assert ir.economic_formula.formula_type == "per_ad_direct_contribution"
        assert ir.economic_formula.outcome_quantity_kind == "confirmed"
        assert ir.is_economic_formula_complete is True
        assert len(ir.economic_formula.per_ad_terms) == 2

        for ev in bundle.client_evaluations:
            if not ev.capacity.fundable:
                continue
            res = evaluate_economic_formula(
                ir.economic_formula,
                ad_id=ev.ad.ad_id,
                scope_id=ev.scope.scope_id,
                spend_usd=ev.spend_usd,
                qualifying_outcomes=ev.qualifying_outcomes,
                outcomes_status=ev.outcomes_status,
            )
            term = next(t for t in ir.economic_formula.per_ad_terms if t.ad_id == ev.ad.ad_id)
            expected = float(
                (
                    Decimal(ev.qualifying_outcomes) * Decimal(str(term.contribution_per_outcome_usd))
                    - Decimal(str(ev.spend_usd))
                ).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
            )
            assert res.ok is True
            assert res.value == expected
            assert res.outcome_quantity_kind == "confirmed"


def test_all_10_projected_reservation_net_value_cases_exact_decimal() -> None:
    """Verify all 10 scored projected_reservation_net_value cases with independent Decimal math."""
    engine = MarketingDataEngine.from_repo_root()
    interp = RequestInterpreter(engine)
    scored = engine.load_scored_requests()

    proj_cases = [
        r for r in scored
        if r.objective == "net_value" and r.outcome_value_usd is None and r.incentive_cost_usd is not None
    ]
    assert len(proj_cases) == 10

    for req in proj_cases:
        bundle = engine.build_case_bundle(req)
        ir = interp.interpret(req)
        assert ir.economic_formula.formula_type == "projected_reservation_net_value"
        assert ir.economic_formula.rounding_rule == "floor_whole_outcomes"
        assert ir.economic_formula.outcome_quantity_kind == "projected"
        assert ir.economic_formula.deduct_incentive_per_outcome is True
        assert ir.is_economic_formula_complete is True

        for ev in bundle.client_evaluations:
            res = evaluate_economic_formula(
                ir.economic_formula,
                ad_id=ev.ad.ad_id,
                scope_id=ev.scope.scope_id,
                spend_usd=ev.spend_usd,
                qualifying_outcomes=ev.qualifying_outcomes,
                outcomes_status=ev.outcomes_status,
            )
            if not ev.capacity.fundable:
                # Ineligible scopes lack ad_limit terms and must never borrow across scopes
                assert res.ok is False
                assert any("per_ad_term" in m for m in res.missing_inputs)
                continue

            term = next(
                t for t in ir.economic_formula.per_ad_terms
                if t.ad_id == ev.ad.ad_id and t.scope_id == ev.scope.scope_id
            )
            d_res_price = Decimal(str(term.reservation_price_usd))
            d_ratio = Decimal(ev.qualifying_outcomes) / Decimal(str(ev.spend_usd))
            expected_proj = int(d_res_price * d_ratio)
            d_unit_net = Decimal(str(term.contribution_per_outcome_usd)) - Decimal(str(req.incentive_cost_usd))
            expected_val = float(
                (Decimal(expected_proj) * d_unit_net - d_res_price).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_EVEN
                )
            )
            assert res.ok is True
            assert res.outcome_quantity_kind == "projected"
            assert res.projected_outcomes == expected_proj
            assert res.value == expected_val


def test_decimal_floor_boundaries_ratios_zero_and_negative_spend() -> None:
    """Test near-integer floor boundaries, multiple ratios, unsupported rounding, and spend <= 0."""
    spec = EconomicFormulaSpec(
        formula_type="projected_reservation_net_value",
        incentive_cost_usd=1.0,
        per_ad_terms=[
            PerAdContributionTerm(
                ad_id="ad_1",
                scope_id="s1",
                contribution_per_outcome_usd=10.0,
                reservation_price_usd=100.0,
                before_incentive=True,
                source_id="lim_1",
                provenance="explicit_ad_limit",
            )
        ],
        deduct_incentive_per_outcome=True,
        projection_basis="reservation_price_times_historical_outcomes_per_dollar",
        rounding_rule="floor_whole_outcomes",
        outcome_quantity_kind="projected",
    )

    # 1. Near-integer below: 100 * (29 / 100.01) = 28.9971... -> floor 28 (NOT 29!)
    r_below = evaluate_economic_formula(spec, "ad_1", "s1", spend_usd=100.01, qualifying_outcomes=29, outcomes_status="confirmed")
    assert r_below.ok is True
    assert r_below.projected_outcomes == 28
    assert r_below.value == 152.0  # 28 * (10 - 1) - 100

    # 2. Exact integer ratio: 100 * (30 / 100) = 30.0 -> 30
    r_exact = evaluate_economic_formula(spec, "ad_1", "s1", spend_usd=100.0, qualifying_outcomes=30, outcomes_status="confirmed")
    assert r_exact.ok is True
    assert r_exact.projected_outcomes == 30
    assert r_exact.value == 170.0

    # 3. High ratio: 100 * (15 / 62.5) = 24.0 -> 24
    r_high = evaluate_economic_formula(spec, "ad_1", "s1", spend_usd=62.5, qualifying_outcomes=15, outcomes_status="confirmed")
    assert r_high.ok is True
    assert r_high.projected_outcomes == 24

    # 4. Zero and negative historical spend must fail cleanly
    r_zero = evaluate_economic_formula(spec, "ad_1", "s1", spend_usd=0.0, qualifying_outcomes=10, outcomes_status="confirmed")
    assert r_zero.ok is False
    assert "positive_historical_spend_usd" in r_zero.missing_inputs

    r_neg = evaluate_economic_formula(spec, "ad_1", "s1", spend_usd=-5.0, qualifying_outcomes=10, outcomes_status="confirmed")
    assert r_neg.ok is False

    # 5. Unsupported rounding rule must be rejected, NEVER fallback to Python round()
    bad_round_spec = spec.model_copy(update={"rounding_rule": "round_2dp_usd"})
    r_bad_round = evaluate_economic_formula(bad_round_spec, "ad_1", "s1", spend_usd=100.01, qualifying_outcomes=29, outcomes_status="confirmed")
    assert r_bad_round.ok is False
    assert any("unsupported_rounding_rule" in m for m in r_bad_round.missing_inputs)


def test_missing_incentive_partial_terms_and_conflicting_csv_per_ad_terms() -> None:
    """Verify missing incentive, partial fundable term coverage, future dates, and CSV conflicts."""
    # 1. Missing incentive_cost_usd when deduct_incentive_per_outcome=True fails in both direct & projected
    spec_missing_inc = EconomicFormulaSpec(
        formula_type="per_ad_direct_contribution",
        incentive_cost_usd=None,
        per_ad_terms=[
            PerAdContributionTerm(
                ad_id="ad_1",
                contribution_per_outcome_usd=15.0,
                before_incentive=True,
                source_id="c1",
                provenance="explicit_question",
            )
        ],
        deduct_incentive_per_outcome=True,
    )
    res_inc = evaluate_economic_formula(spec_missing_inc, "ad_1", "s1", 50.0, 10, "confirmed")
    assert res_inc.ok is False
    assert "incentive_cost_usd" in res_inc.missing_inputs

    # 2. CSV outcome_value_usd coexisting with inline per-ad terms flags an error conflict -> unresolved
    req_conflict = _make_req(
        objective="net_value",
        outcome_value_usd=42.0,
        question="The signed contribution terms effective on 2026-06-08 are $22 per qualifying unit for ad_10.",
    )
    spec_conf, _, conflicts_conf, amb_conf = build_economic_formula_spec(req_conflict)
    assert spec_conf.formula_type == "unresolved"
    assert any(c.severity == "error" and c.field == "outcome_value_usd" for c in conflicts_conf)
    assert len(amb_conf) >= 1

    # 3. Future effective_on -> unresolved
    req_future = _make_req(
        as_of="2026-06-10",
        objective="net_value",
        question="The signed contribution terms effective on 2026-06-15 are $22 per qualifying unit for ad_10.",
    )
    spec_f, _, _, amb_f = build_economic_formula_spec(req_future)
    assert spec_f.formula_type == "unresolved"
    assert any("after cutoff" in a for a in amb_f)

    # 4. Partial per-ad term coverage across fundable ads marks is_economic_formula_complete=False
    engine = MarketingDataEngine.from_repo_root()
    interp = RequestInterpreter(engine)
    # Pick a net_value case with >=2 fundable ads and drop one ad's prose term
    req_6 = next(
        r for r in engine.load_scored_requests()
        if r.objective == "net_value" and r.outcome_value_usd is None and r.incentive_cost_usd is None
    )
    partial_q = req_6.question.rsplit(" and $", 1)[0] + ". Count qualifying units."
    req_partial = MarketingRequest(**{**req_6.__dict__, "question": partial_q})
    ir_partial = interp.interpret(req_partial)
    assert ir_partial.is_economic_formula_complete is False
    assert any("per_ad_term(" in u for u in ir_partial.unknown_values)


def test_all_10_fixed_block_projection_cases_exact_decimal() -> None:
    """Verify all 10 indivisible fixed-block max_confirmed_outcomes cases and Decimal math."""
    engine = MarketingDataEngine.from_repo_root()
    interp = RequestInterpreter(engine)
    scored = engine.load_scored_requests()

    fb_cases = [
        r for r in scored
        if r.objective == "max_confirmed_outcomes"
        and "divide its quoted budget by the historical spend" in r.question.lower()
    ]
    assert len(fb_cases) == 10

    for req in fb_cases:
        bundle = engine.build_case_bundle(req)
        ir = interp.interpret(req)
        assert ir.primary_objective == "max_confirmed_outcomes"
        assert ir.economic_formula.formula_type == "projected_fixed_block_outcomes"
        assert ir.economic_formula.outcome_quantity_kind == "projected"
        assert ir.economic_formula.rounding_rule == "floor_whole_outcomes"
        assert ir.is_economic_formula_complete is True

        fb_spec = ir.economic_formula.fixed_block_projection
        assert fb_spec is not None
        assert fb_spec.at_most_one_block is True
        assert fb_spec.allow_partial_blocks is False
        assert len(fb_spec.options) >= 2
        assert all(opt.indivisible and not opt.allow_partial_proration for opt in fb_spec.options)

        for ev in bundle.client_evaluations:
            if not ev.capacity.fundable:
                continue
            res = evaluate_economic_formula(
                ir.economic_formula,
                ad_id=ev.ad.ad_id,
                scope_id=ev.scope.scope_id,
                spend_usd=ev.spend_usd,
                qualifying_outcomes=ev.qualifying_outcomes,
                outcomes_status=ev.outcomes_status,
            )
            opt = next(o for o in fb_spec.options if o.ad_id == ev.ad.ad_id and o.scope_id == ev.scope.scope_id)
            expected_proj = int(
                (Decimal(str(opt.quoted_block_usd)) / Decimal(str(ev.spend_usd)))
                * Decimal(ev.qualifying_outcomes)
            )
            assert res.ok is True
            assert res.outcome_quantity_kind == "projected"
            assert res.projected_outcomes == expected_proj
            assert res.value == expected_proj


def test_both_fixed_bundle_option_cases_preserve_all_three_options() -> None:
    """Verify both fixed-bundle cases represent all 3 non-proratable options without picking one."""
    engine = MarketingDataEngine.from_repo_root()
    interp = RequestInterpreter(engine)
    scored = engine.load_scored_requests()

    bundle_cases = [
        r for r in scored
        if r.objective == "max_confirmed_outcomes"
        and "three fixed booking options" in r.question.lower()
    ]
    assert len(bundle_cases) == 2

    for req in bundle_cases:
        ir = interp.interpret(req)
        assert ir.primary_objective == "max_confirmed_outcomes"
        assert ir.economic_formula.formula_type == "fixed_bundle_projected_outcomes"
        assert ir.economic_formula.outcome_quantity_kind == "projected"
        assert ir.is_economic_formula_complete is True

        plan = ir.economic_formula.fixed_bundle_plan
        assert plan is not None
        assert len(plan.options) == 3
        assert plan.account_wide_secondary_limit_pct == 10.0
        assert all(opt.non_proratable and opt.outcome_quantity_kind == "projected" for opt in plan.options)

        by_name = {opt.option_name: opt for opt in plan.options}
        assert by_name["Seattle video"].fixed_price_usd == 60.0
        assert by_name["Seattle video"].projected_qualifying_outcomes == 12
        assert by_name["Seattle video"].projected_installs == 20
        assert by_name["Seattle video"].projected_uninstalls == 3
        assert by_name["Boston text"].fixed_price_usd == 60.0
        assert by_name["Boston text"].projected_qualifying_outcomes == 8
        assert by_name["Boston text"].projected_installs == 20
        assert by_name["Boston text"].projected_uninstalls == 1
        assert by_name["Two-market bundle"].fixed_price_usd == 100.0
        assert by_name["Two-market bundle"].projected_qualifying_outcomes == 17
        assert by_name["Two-market bundle"].projected_installs == 30
        assert by_name["Two-market bundle"].projected_uninstalls == 2
        assert set(by_name["Two-market bundle"].mutually_exclusive_with) == {
            "Seattle video",
            "Boston text",
        }

    # Verify per-market cap difference between the two cases
    plans = [interp.interpret(r).economic_formula.fixed_bundle_plan for r in bundle_cases]
    per_market_caps = sorted([p.per_market_secondary_limit_pct for p in plans], key=lambda v: -1 if v is None else v)
    assert per_market_caps == [None, 12.0]


def test_all_40_min_confirmed_outcomes_constraints_and_status_rules() -> None:
    """Verify all 40 min-confirmed-outcome cases and ensure pending/projected never satisfy them."""
    engine = MarketingDataEngine.from_repo_root()
    interp = RequestInterpreter(engine)
    scored = engine.load_scored_requests()

    extracted = []
    for req in scored:
        ir = interp.interpret(req)
        if "require at least" in req.question.lower():
            assert ir.min_confirmed_outcomes_constraint is not None
            extracted.append(ir.min_confirmed_outcomes_constraint)
        else:
            assert ir.min_confirmed_outcomes_constraint is None

    assert len(extracted) == 40
    assert all(c.applies_to == "unproven_option" and c.requires_confirmed_only for c in extracted)
    assert {c.min_confirmed_outcomes for c in extracted} == {8, 9, 10, 11}

    sample_c = extracted[0]
    n = sample_c.min_confirmed_outcomes
    assert check_min_confirmed_outcomes(sample_c, n, "confirmed") is True
    assert check_min_confirmed_outcomes(sample_c, n - 1, "confirmed") is False
    # Pending, projected, partial_window, or unavailable outcomes MUST NOT satisfy threshold
    for non_conf in ("pending", "projected", "partial_window", "unavailable"):
        assert check_min_confirmed_outcomes(sample_c, n + 100, non_conf) is False


def test_completeness_vs_decision_readiness_distinction_and_conflicts() -> None:
    """Verify completeness != decision readiness and LLM conflicts never override CSV."""
    engine = MarketingDataEngine.from_repo_root()
    interp = RequestInterpreter(engine)

    # case_429 has complete CPO formula, but all fundable ads fail secondary limit -> not decision ready
    ir_429 = interp.interpret("case_429", include_sample=False)
    assert ir_429.is_economic_formula_complete is True
    assert ir_429.is_decision_ready is False

    # LLM conflict test against sample_01
    sample_req = engine.load_sample_requests()[0]
    mock_llm = _OverlayMockLLM(
        LLMInterpretationOverlay(
            case_id=sample_req.case_id,
            claimed_objective="net_value" if sample_req.objective != "net_value" else "cost_per_outcome",
            claimed_budget_usd=sample_req.budget_usd + 50.0,
            claimed_secondary_operator=">=" if sample_req.secondary_operator == "<=" else "<=",
            claimed_secondary_limit_pct=sample_req.secondary_limit_pct + 5.0,
            requested_decision="Test conflict handling",
            inferred_interpretations=["Sample inference"],
        )
    )
    res = RequestInterpreter(engine, llm_client=mock_llm).interpret(sample_req, use_llm=True)
    assert res.primary_objective == sample_req.objective
    assert res.budget_usd == sample_req.budget_usd
    assert {"primary_objective", "budget_usd", "secondary_operator", "secondary_limit_pct"} <= {
        c.field for c in res.conflicts
    }
    assert res.is_economic_formula_complete is False


def test_regression_all_500_scored_and_37_sample_calibration() -> None:
    """Verify exact formula counts across 500 unique scored requests and 37 sample calibration."""
    engine = MarketingDataEngine.from_repo_root()
    interp = RequestInterpreter(engine)

    scored = engine.load_scored_requests()
    assert len(scored) == 500
    assert len({r.case_id for r in scored}) == 500

    counts = {}
    for req in scored:
        ir = interp.interpret(req, use_llm=False)
        assert ir.original_question == req.question
        assert ir.primary_objective == req.objective
        assert ir.success_event == req.success_event
        assert ir.is_economic_formula_complete is True
        ft = ir.economic_formula.formula_type
        counts[ft] = counts.get(ft, 0) + 1

    assert counts == {
        "cost_per_outcome": 418,
        "csv_unit_net_value": 36,
        "max_confirmed_outcomes": 18,
        "projected_fixed_block_outcomes": 10,
        "projected_reservation_net_value": 10,
        "per_ad_direct_contribution": 6,
        "fixed_bundle_projected_outcomes": 2,
    }

    samples = engine.load_sample_requests()
    assert len(samples) == 37
    with engine.paths.sample_output_csv.open("r", encoding="utf-8", newline="") as handle:
        sample_out = {r["case_id"]: r for r in csv.DictReader(handle)}

    for req in samples:
        ir = interp.interpret(req, use_llm=False)
        assert ir.is_economic_formula_complete is True
        bundle = engine.build_case_bundle(req)
        eval_map = {(e.ad.ad_id, e.scope.scope_id): e for e in bundle.client_evaluations}
        for item in json.loads(sample_out[req.case_id]["decision_metrics_json"]):
            ev = eval_map[(item["ad_variant_id"], item["scope"]["scope_id"])]
            if item["primary"]["status"] == "confirmed":
                calc = evaluate_economic_formula(
                    ir.economic_formula,
                    ad_id=ev.ad.ad_id,
                    scope_id=ev.scope.scope_id,
                    spend_usd=ev.spend_usd,
                    qualifying_outcomes=ev.qualifying_outcomes,
                    outcomes_status=ev.outcomes_status,
                )
                assert calc.ok is True
                assert calc.value == item["primary"]["value"]
