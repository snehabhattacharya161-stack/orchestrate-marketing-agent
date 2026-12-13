"""Typed Pydantic v2 schemas for Phase 2D.1 evidence integration and decision preparation."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


RestrictionType = Literal[
    "hard_funding",
    "date_dependent_clearance",
    "creative_compliance",
    "placement_slot",
    "informational",
]

EnforcementBehavior = Literal[
    "block_funding",
    "require_exact_block_or_reservation",
    "gate_until_clearance_date",
    "gate_on_creative_evidence",
    "restrict_slot_or_no_transfer",
    "enforce_numeric_cap_only",
]

RestrictionResolutionStatus = Literal[
    "resolved_compliant",
    "resolved_non_compliant",
    "resolved_blocked",
    "unresolved_pending_evidence",
    "informational",
]


class RestrictionRecord(BaseModel):
    """Structured, typed representation of an ad_limits or question-level restriction."""

    model_config = ConfigDict(extra="forbid")

    restriction_id: str = Field(min_length=1)
    source_id: str = Field(min_length=1)
    source_limit_id: str | None = None
    source_reason: str = Field(min_length=1)
    ad_id: str | None = None
    scope_id: str | None = None
    effective_on: str | None = None
    reported_on: str | None = None
    restriction_type: RestrictionType
    enforcement_behavior: EnforcementBehavior
    evidence_requirement: str | None = None
    clearance_date: str | None = None
    allows_cross_scope_transfer: bool = True
    resolution_status: RestrictionResolutionStatus
    blocks_fundability: bool = False
    explanation: str = Field(min_length=1)
    provenance: Literal["explicit_ad_limit", "explicit_question"] = "explicit_ad_limit"


class ABDeliveryMetrics(BaseModel):
    """Measured delivery-level evidence preserved inside an A/B arm."""

    model_config = ConfigDict(extra="forbid")

    delivery_id: str = Field(min_length=1)
    ad_id: str = Field(min_length=1)
    scope_id: str = Field(min_length=1)
    delivery_date: str = Field(min_length=10)
    spend_usd: Decimal
    impressions: int = Field(ge=0)
    clicks: int = Field(ge=0)
    qualifying_outcomes: int | None = None
    outcomes_status: str
    primary_value: Decimal | None = None
    secondary_value_pct: Decimal | None = None
    secondary_status: str
    secondary_meets_limit: bool | None = None
    source_ids: list[str] = Field(default_factory=list)


class ABArmAssessment(BaseModel):
    """Assessment of one arm in a completed A/B comparison."""

    model_config = ConfigDict(extra="forbid")

    arm_id: str = Field(min_length=1)
    delivery_ids: list[str] = Field(default_factory=list)
    ad_ids: list[str] = Field(default_factory=list)
    scope_ids: list[str] = Field(default_factory=list)
    pooled_allowed: bool
    pooled_spend_usd: Decimal | None = None
    pooled_qualifying_outcomes: int | None = None
    pooled_outcomes_status: str
    pooled_primary_value: Decimal | None = None
    pooled_secondary_value_pct: Decimal | None = None
    pooled_secondary_status: str
    pooled_secondary_meets_limit: bool | None = None
    delivery_breakdown: list[ABDeliveryMetrics] = Field(default_factory=list)


class ABTestAssessment(BaseModel):
    """Deterministic causal, confounding, and pooling assessment of an A/B test."""

    model_config = ConfigDict(extra="forbid")

    comparison_id: str = Field(min_length=1)
    reported_on: str = Field(min_length=10)
    control_arm_id: str | None = None
    treatment_arm_id: str | None = None
    tested_variable: str = Field(min_length=1)
    held_fixed_variables: list[str] = Field(default_factory=list)
    assignment_validity: Literal[
        "clean_randomized",
        "clean_reconciled_multi_delivery",
        "clean_roster_pending_check",
        "contaminated_unpoolable",
    ]
    is_isolated: bool
    confounders: list[str] = Field(default_factory=list)
    contamination_reasons: list[str] = Field(default_factory=list)
    pooling_valid: bool
    evidence_strength: Literal[
        "causal",
        "directional_non_causal",
        "inconclusive_pending",
        "invalid_contaminated",
    ]
    arm_assessments: list[ABArmAssessment] = Field(default_factory=list)
    finding_summary: str = Field(min_length=1)
    source_ids: list[str] = Field(default_factory=list)


class VideoSegmentHotspot(BaseModel):
    """Deterministic video-segment playback & CTA metrics from video_segment_metrics.sqlite."""

    model_config = ConfigDict(extra="forbid")

    segment_report_id: str = Field(min_length=1)
    delivery_id: str = Field(min_length=1)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    playbacks_at_start: int = Field(ge=0)
    playbacks_at_end: int = Field(ge=0)
    retention_pct: Decimal | None = None
    cta_clicks: int | None = None
    cta_click_rate_pct: Decimal | None = None


class CreativeComplianceCheck(BaseModel):
    """Result of verifying one creative/slot restriction against CreativeEvidence."""

    model_config = ConfigDict(extra="forbid")

    restriction_id: str = Field(min_length=1)
    source_id: str = Field(min_length=1)
    requirement: str = Field(min_length=1)
    status: Literal[
        "compliant",
        "non_compliant",
        "unresolved_missing_evidence",
    ]
    reason: str = Field(min_length=1)
    evidence_source_ids: list[str] = Field(default_factory=list)


class CreativeEvidenceSummary(BaseModel):
    """Creative evidence integrated for a request without conflating visual appeal with lift."""

    model_config = ConfigDict(extra="forbid")

    ad_id: str = Field(min_length=1)
    ad_source: Literal["campaign", "peer"]
    media_kind: Literal["none", "image", "carousel", "video", "unavailable"]
    analysis_status: Literal[
        "analyzed_cached",
        "analyzed_live",
        "metadata_only_no_provider",
        "no_media",
        "unavailable",
    ]
    ad_copy: str | None = None
    cta: str | None = None
    direct_visual_observations: list[str] = Field(default_factory=list)
    visible_text_ocr: list[str] = Field(default_factory=list)
    carousel_frame_count: int | None = None
    video_duration_ms: int | None = None
    audio_transcript_status: str | None = None
    audio_transcript_segments: list[str] = Field(default_factory=list)
    audio_verification_note: str | None = None
    inferred_interpretations: list[str] = Field(default_factory=list)
    unobservable_or_unknown: list[str] = Field(default_factory=list)
    video_segment_hotspots: list[VideoSegmentHotspot] = Field(default_factory=list)
    compliance_checks: list[CreativeComplianceCheck] = Field(default_factory=list)
    causal_guardrail_note: str = (
        "Creative observations describe copy/visual/audio content only and never establish causal performance lift without a controlled A/B test."
    )
    source_ids: list[str] = Field(default_factory=list)


class ExperimentSlotEvaluation(BaseModel):
    """Deterministic cost, sample-size, and schedule evaluation of one proposed test slot."""

    model_config = ConfigDict(extra="forbid")

    slot_label: str | None = None
    scope_id: str | None = None
    ad_id: str | None = None
    source_id: str = Field(min_length=1)
    provenance: str = Field(min_length=1)
    num_arms: int = Field(default=2, ge=1)
    arm_cost_usd: Decimal | None = None
    fixed_total_cost_usd: Decimal | None = None
    setup_fee_usd: Decimal = Decimal("0.00")
    estimated_cost_usd: Decimal
    available_for_test_usd: Decimal | None = None
    fits_budget: bool | None = None
    slot_start_date: str | None = None
    clearance_start_date: str | None = None
    recipients_per_arm: int | None = None
    available_per_arm: int | None = None
    daily_capacity_per_arm: int | None = None
    delivery_days: int | None = None
    review_delay_days: int | None = None
    computed_result_date: str | None = None
    stated_result_deadline: str | None = None
    fits_deadline: bool | None = None
    has_sufficient_audience: bool | None = None
    schedule_complete: bool = False
    missing_schedule_fields: list[str] = Field(default_factory=list)
    overall_feasible: bool | None = None
    infeasibility_reasons: list[str] = Field(default_factory=list)


class ExperimentPlan(BaseModel):
    """Complete experiment planning dossier for a case (zero budget mutated)."""

    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1)
    experiment_mode: Literal[
        "none",
        "completed_ab_test",
        "proposed_experiment",
        "both",
    ]
    slot_evaluations: list[ExperimentSlotEvaluation] = Field(default_factory=list)
    recommended_slot_label: str | None = None
    arms: list[str] = Field(default_factory=list)
    varied: list[str] = Field(default_factory=list)
    held_fixed: list[str] = Field(default_factory=list)
    decision_rule: str | None = None
    notes: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)


class CandidateOptionEvidence(BaseModel):
    """Fused deterministic evidence and compliance state for one (ad_id, scope_id) option."""

    model_config = ConfigDict(extra="forbid")

    ad_id: str = Field(min_length=1)
    scope_id: str = Field(min_length=1)
    ad_source: Literal["campaign", "peer"]
    scope_eligible: bool
    scope_owned_by_case: bool
    fundable_by_data_engine: bool
    fundable_after_restrictions: bool
    blocking_reasons: list[str] = Field(default_factory=list)
    spend_usd: Decimal
    qualifying_outcomes: int | None = None
    outcomes_status: str
    outcome_quantity_kind: Literal["confirmed", "projected"]
    primary_metric_name: str
    primary_value: Decimal | None = None
    primary_status: str
    primary_settles_on: str | None = None
    primary_settles_after_deadline: bool | None = None
    secondary_metric_name: str
    secondary_value_pct: Decimal | None = None
    secondary_status: str
    secondary_operator: Literal["<=", ">="]
    secondary_limit_pct: Decimal
    secondary_meets_limit: bool | None = None
    secondary_settles_on: str | None = None
    secondary_settles_after_deadline: bool | None = None
    passes_min_confirmed_constraint: bool = True
    scope_max_spend_usd: Decimal | None = None
    ad_limit_max_spend_usd: Decimal | None = None
    effective_max_spend_usd: Decimal
    remaining_capacity: int | None = None
    has_operational_capacity_cap: bool = False
    restrictions: list[RestrictionRecord] = Field(default_factory=list)
    creative_summary: CreativeEvidenceSummary | None = None
    source_ids: list[str] = Field(default_factory=list)


class IntegratedCaseDossier(BaseModel):
    """Unified Phase 2D.1 evidence dossier ready for Phase 2D.2 deterministic optimization."""

    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1)
    campaign_id: str = Field(min_length=1)
    as_of: str = Field(min_length=10)
    decision_deadline: str = Field(min_length=10)
    budget_usd: Decimal
    primary_objective: Literal[
        "cost_per_outcome",
        "net_value",
        "max_confirmed_outcomes",
    ]
    success_event: str = Field(min_length=1)
    formula_type: str = Field(min_length=1)
    outcome_quantity_kind: Literal["confirmed", "projected"]
    is_economic_formula_complete: bool
    is_decision_ready: bool
    client_options: list[CandidateOptionEvidence] = Field(default_factory=list)
    peer_benchmarks: list[CandidateOptionEvidence] = Field(default_factory=list)
    ab_assessments: list[ABTestAssessment] = Field(default_factory=list)
    creative_summaries: dict[str, CreativeEvidenceSummary] = Field(default_factory=dict)
    restrictions: list[RestrictionRecord] = Field(default_factory=list)
    experiment_plan: ExperimentPlan | None = None
    ambiguities: list[str] = Field(default_factory=list)
    conflicts: list[Any] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
