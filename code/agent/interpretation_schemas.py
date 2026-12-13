"""Pydantic v2 schemas for Phase 2B request interpretation and economic formulas."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


ProvenanceKind = Literal[
    "explicit_csv",
    "explicit_brief",
    "explicit_question",
    "explicit_ad_limit",
    "explicit_outcome_report",
    "inferred",
    "assumption",
    "unknown",
]

SupportedFormulaType = Literal[
    "csv_unit_net_value",
    "per_ad_direct_contribution",
    "projected_reservation_net_value",
    "projected_fixed_block_outcomes",
    "fixed_bundle_projected_outcomes",
    "cost_per_outcome",
    "max_confirmed_outcomes",
    "unresolved",
]


class FactEntry(BaseModel):
    """A single grounded fact with explicit provenance."""

    model_config = ConfigDict(extra="forbid")

    field: str = Field(min_length=1)
    value: Any
    source_id: str = Field(min_length=1)
    provenance: ProvenanceKind


class ConflictFlag(BaseModel):
    """Records a conflict between authoritative CSV/Phase 1 sources and question/LLM text."""

    model_config = ConfigDict(extra="forbid")

    field: str = Field(min_length=1)
    authoritative_value: Any
    conflicting_value: Any
    conflicting_source: str = Field(min_length=1)
    severity: Literal["warning", "error"] = "warning"
    detail: str = Field(min_length=1)


class PerAdContributionTerm(BaseModel):
    """Structured per-ad economic contribution and reservation terms."""

    model_config = ConfigDict(extra="forbid")

    ad_id: str = Field(min_length=1)
    scope_id: str | None = None
    contribution_per_outcome_usd: float
    reservation_price_usd: float | None = None
    effective_on: str | None = None
    includes_returns_and_credits: bool = False
    before_incentive: bool = False
    source_id: str = Field(min_length=1)
    provenance: ProvenanceKind


class FixedBlockOptionSpec(BaseModel):
    """Typed specification for one indivisible quoted booking block."""

    model_config = ConfigDict(extra="forbid")

    ad_id: str = Field(min_length=1)
    scope_id: str = Field(min_length=1)
    quoted_block_usd: float = Field(gt=0)
    indivisible: bool = True
    allow_partial_proration: bool = False
    effective_on: str | None = None
    source_id: str = Field(min_length=1)
    provenance: ProvenanceKind = "explicit_ad_limit"


class FixedBlockProjectionSpec(BaseModel):
    """Typed projection specification for indivisible fixed-block max_confirmed_outcomes cases."""

    model_config = ConfigDict(extra="forbid")

    options: list[FixedBlockOptionSpec] = Field(default_factory=list)
    at_most_one_block: bool = True
    allow_partial_blocks: bool = False
    projection_formula: Literal[
        "quoted_budget_over_historical_spend_times_qualifying_outcomes"
    ] = "quoted_budget_over_historical_spend_times_qualifying_outcomes"
    rounding_rule: Literal["floor_whole_outcomes"] = "floor_whole_outcomes"
    outcome_quantity_kind: Literal["projected"] = "projected"
    source_id: str = Field(min_length=1)
    provenance: ProvenanceKind = "explicit_question"


class FixedBundleLegSpec(BaseModel):
    """One market/ad leg inside a fixed non-proratable booking option."""

    model_config = ConfigDict(extra="forbid")

    ad_id: str = Field(min_length=1)
    region: str = Field(min_length=1)
    scope_id: str | None = None
    spend_usd: float = Field(gt=0)
    projected_qualifying_outcomes: int = Field(ge=0)
    projected_installs: int = Field(ge=0)
    projected_uninstalls: int = Field(ge=0)


class FixedBundleOptionSpec(BaseModel):
    """One fixed, non-proratable option in a signed media plan."""

    model_config = ConfigDict(extra="forbid")

    option_name: str = Field(min_length=1)
    fixed_price_usd: float = Field(gt=0)
    projected_qualifying_outcomes: int = Field(ge=0)
    projected_installs: int = Field(ge=0)
    projected_uninstalls: int = Field(ge=0)
    non_proratable: bool = True
    max_purchases: int = Field(default=1, ge=1)
    mutually_exclusive_with: list[str] = Field(default_factory=list)
    legs: list[FixedBundleLegSpec] = Field(default_factory=list)
    outcome_quantity_kind: Literal["projected"] = "projected"
    source_id: str = Field(min_length=1)
    provenance: ProvenanceKind = "explicit_question"


class FixedBundlePlanSpec(BaseModel):
    """Typed representation of fixed non-proratable bundle options and guardrail checks."""

    model_config = ConfigDict(extra="forbid")

    options: list[FixedBundleOptionSpec] = Field(default_factory=list)
    account_wide_secondary_limit_pct: float | None = None
    per_market_secondary_limit_pct: float | None = None
    uses_combined_projected_counts_for_account_check: bool = True
    respects_sqlite_scope_and_ad_caps: bool = True
    outcome_quantity_kind: Literal["projected"] = "projected"
    source_id: str = Field(min_length=1)
    provenance: ProvenanceKind = "explicit_question"


class MinConfirmedOutcomesConstraint(BaseModel):
    """Typed threshold constraint requiring minimum confirmed outcomes for unproven options."""

    model_config = ConfigDict(extra="forbid")

    min_confirmed_outcomes: int = Field(ge=1)
    applies_to: Literal["unproven_option", "all_options"] = "unproven_option"
    scope_filter: str | None = None
    requires_confirmed_only: bool = True
    source_text: str = Field(min_length=1)
    source_id: str = Field(min_length=1)
    provenance: ProvenanceKind = "explicit_question"


class TestQuoteSpec(BaseModel):
    """Structured experiment quote extracted from question prose or ad_limits.reason."""

    model_config = ConfigDict(extra="forbid")

    slot_label: str | None = None
    scope_id: str | None = None
    ad_id: str | None = None
    arm_cost_usd: float | None = None
    fixed_total_cost_usd: float | None = None
    setup_fee_usd: float | None = None
    num_arms: int = Field(default=2, ge=1)
    recipients_per_arm: int | None = None
    available_per_arm: int | None = None
    daily_capacity_per_arm: int | None = None
    review_delay_days: int | None = None
    slot_start_date: str | None = None
    clearance_start_date: str | None = None
    stated_result_deadline: str | None = None
    schedule_complete: bool = False
    missing_schedule_fields: list[str] = Field(default_factory=list)
    provenance: ProvenanceKind = "explicit_ad_limit"
    source_id: str = Field(min_length=1)


class EconomicFormulaSpec(BaseModel):
    """Structured, non-executable representation of an economic objective formula."""

    model_config = ConfigDict(extra="forbid")

    formula_type: SupportedFormulaType
    currency: Literal["USD"] = "USD"
    csv_outcome_value_usd: float | None = None
    incentive_cost_usd: float | None = None
    per_ad_terms: list[PerAdContributionTerm] = Field(default_factory=list)
    fixed_block_projection: FixedBlockProjectionSpec | None = None
    fixed_bundle_plan: FixedBundlePlanSpec | None = None
    deduct_spend: bool = True
    deduct_incentive_per_outcome: bool = False
    projection_basis: Literal[
        "none",
        "reservation_price_times_historical_outcomes_per_dollar",
        "quoted_budget_over_historical_spend_times_qualifying_outcomes",
        "signed_fixed_bundle_projections",
    ] = "none"
    rounding_rule: Literal[
        "none",
        "floor_whole_outcomes",
        "round_2dp_usd",
    ] = "none"
    outcome_quantity_kind: Literal["confirmed", "projected"] = "confirmed"
    attribution_requirements: list[str] = Field(default_factory=list)
    explicit_exclusions: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    unknown_terms: list[str] = Field(default_factory=list)


class EconomicEvaluationResult(BaseModel):
    """Deterministic evaluation output of an EconomicFormulaSpec (no eval/exec)."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    formula_type: SupportedFormulaType
    currency: Literal["USD"] = "USD"
    value: float | int | None = None
    raw_value: str | None = None
    outcome_quantity_kind: Literal["confirmed", "projected"] = "confirmed"
    projected_outcomes: int | None = None
    projection_ratio: str | None = None
    unit_contribution_usd: float | None = None
    missing_inputs: list[str] = Field(default_factory=list)
    detail: str = ""


class LLMInterpretationOverlay(BaseModel):
    """Optional structured overlay returned by an LLM during hybrid interpretation."""

    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1)
    claimed_objective: Literal[
        "cost_per_outcome",
        "net_value",
        "max_confirmed_outcomes",
    ] | None = None
    claimed_budget_usd: float | None = None
    claimed_secondary_operator: Literal["<=", ">="] | None = None
    claimed_secondary_limit_pct: float | None = None
    requested_decision: str = Field(min_length=1)
    market_audience_placement_requirements: list[str] = Field(default_factory=list)
    requests_creative_recommendations: bool = False
    relevant_experiment_mode: Literal[
        "none",
        "completed_ab_test",
        "proposed_experiment",
        "both",
    ] = "none"
    requested_creative_evidence: list[
        Literal["video", "image", "copy", "cta", "peer_creative", "video_segments"]
    ] = Field(default_factory=list)
    per_ad_terms: list[PerAdContributionTerm] = Field(default_factory=list)
    incentive_cost_usd: float | None = None
    attribution_requirements: list[str] = Field(default_factory=list)
    explicit_exclusions: list[str] = Field(default_factory=list)
    inferred_interpretations: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    unknown_values: list[str] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)


class InterpretedRequest(BaseModel):
    """Validated structured business requirements for one marketing request."""

    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1)
    campaign_id: str = Field(min_length=1)
    original_question: str = Field(min_length=1)
    primary_objective: Literal[
        "cost_per_outcome",
        "net_value",
        "max_confirmed_outcomes",
    ]
    success_event: str = Field(min_length=1)
    requested_decision: str = Field(min_length=1)
    as_of: str = Field(min_length=10)
    decision_deadline: str = Field(min_length=10)
    budget_usd: float = Field(ge=0)
    market_audience_placement_requirements: list[str] = Field(default_factory=list)
    secondary_metric: str = Field(min_length=1)
    secondary_operator: Literal["<=", ">="]
    secondary_limit_pct: float
    requests_creative_recommendations: bool
    relevant_experiment_mode: Literal[
        "none",
        "completed_ab_test",
        "proposed_experiment",
        "both",
    ]
    requested_creative_evidence: list[
        Literal["video", "image", "copy", "cta", "peer_creative", "video_segments"]
    ] = Field(default_factory=list)
    economic_formula: EconomicFormulaSpec
    min_confirmed_outcomes_constraint: MinConfirmedOutcomesConstraint | None = None
    test_quotes: list[TestQuoteSpec] = Field(default_factory=list)
    explicit_facts: list[FactEntry] = Field(default_factory=list)
    inferred_interpretations: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    unknown_values: list[str] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)
    conflicts: list[ConflictFlag] = Field(default_factory=list)
    interpretation_mode: Literal["deterministic", "hybrid_llm"] = "deterministic"
    is_economic_formula_complete: bool = True
    is_decision_ready: bool = True
