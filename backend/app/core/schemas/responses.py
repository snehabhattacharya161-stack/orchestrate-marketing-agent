"""Validated Pydantic v2 response schemas preserving Decimal precision until JSON serialization."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_EVEN
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer


def _decimal_to_json_number(val: Decimal) -> int | float:
    q = val.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
    if q == q.to_integral_value():
        return int(q)
    return float(q)


MoneyNumber = Annotated[
    Decimal,
    PlainSerializer(_decimal_to_json_number, return_type=float, when_used="json"),
]


class ErrorResponse(BaseModel):
    """Consistent structured error envelope without secrets or internal tracebacks."""

    model_config = ConfigDict(extra="forbid")

    error_code: str = Field(min_length=1)
    message: str = Field(min_length=1)
    details: list[str] = Field(default_factory=list)


class HealthResponse(BaseModel):
    """Response schema for GET /api/health."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok", "degraded"]
    app_version: str
    decision_engine_available: bool
    dataset_available: bool
    output_csv_available: bool
    scored_case_count: int
    creative_cache_entries: int


class AllocationItemDTO(BaseModel):
    """Funded allocation item matching output_json.md and frontend needs."""

    model_config = ConfigDict(extra="forbid")

    ad_variant_id: str
    scope: dict[str, str]
    allocation_usd: MoneyNumber
    outcome_quantity_kind: Literal["confirmed", "projected"] | None = None
    basis_note: str | None = None


class PrimaryMetricDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    unit: str
    value: float | int | None = None
    status: Literal["confirmed", "pending", "unavailable", "projected"]


class SecondaryMetricDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    unit: str
    value: float | int | None = None
    status: Literal["confirmed", "pending", "unavailable", "partial_window"]
    limit: float | int
    operator: Literal["<=", ">="]
    meets_limit: bool | None = None
    numerator: int | None = None
    denominator: int | None = None


class CandidateMetricDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ad_variant_id: str
    scope: dict[str, str]
    spend_usd: float | int
    qualifying_outcomes: int | None = None
    primary: PrimaryMetricDTO
    secondary: SecondaryMetricDTO


class RejectedCandidateDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ad_id: str
    scope_id: str
    reasons: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)


class BindingConstraintDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    constraint_type: str
    target_id: str
    limit_value: str
    utilized_value: str
    detail: str


class CreativeRecommendationDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ad_variant_id: str | None = None
    element: str
    proposed_change: str
    reference: str
    reason: str
    source_id: str


class CreativeSummaryDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ad_id: str
    ad_source: Literal["campaign", "peer"]
    media_kind: str
    analysis_status: str
    cta: str | None = None
    direct_visual_observations: list[str] = Field(default_factory=list)
    visible_text_ocr: list[str] = Field(default_factory=list)
    causal_guardrail_note: str


class ComparisonItemDTO(BaseModel):
    model_config = ConfigDict(extra="allow")

    status: Literal["analyzed", "proposed"]
    comparison_id: str | None = None
    arms: list[str] = Field(default_factory=list)
    varied: list[str] = Field(default_factory=list)
    held_fixed: list[str] = Field(default_factory=list)
    finding: str | None = None
    decision_rule: str | None = None


class EvidenceRefDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str
    detail: str


class ValidationSummaryDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    valid: bool
    validation_route: str
    recomputed_total_allocated_usd: MoneyNumber
    recomputed_unallocated_budget_usd: MoneyNumber
    checks_passed: int
    checks_total: int
    errors: list[str] = Field(default_factory=list)


class DecisionDetailResponse(BaseModel):
    """Complete decision response for GET /api/decisions/{case_id} and POST /api/decisions."""

    model_config = ConfigDict(extra="forbid")

    case_id: str
    request_mode: Literal["scored_case", "existing_case", "custom_question"]
    campaign_id: str
    campaign_title: str | None = None
    question: str
    as_of: str
    decision_deadline: str
    objective: Literal["cost_per_outcome", "net_value", "max_confirmed_outcomes"]
    success_event: str
    formula_type: str
    outcome_quantity_kind: Literal["confirmed", "projected"]
    status: Literal["optimal", "feasible_suboptimal", "infeasible"]
    is_funded: bool
    budget_usd: MoneyNumber
    total_allocated_usd: MoneyNumber
    unallocated_budget_usd: MoneyNumber
    objective_value: MoneyNumber | None = None
    objective_unit: str
    allocations: list[AllocationItemDTO] = Field(default_factory=list)
    decision_metrics: list[CandidateMetricDTO] = Field(default_factory=list)
    creative_recommendations: list[CreativeRecommendationDTO] = Field(default_factory=list)
    creative_summaries: list[CreativeSummaryDTO] = Field(default_factory=list)
    comparisons: list[ComparisonItemDTO] = Field(default_factory=list)
    evidence_refs: list[EvidenceRefDTO] = Field(default_factory=list)
    rejected_candidates: list[RejectedCandidateDTO] = Field(default_factory=list)
    binding_constraints: list[BindingConstraintDTO] = Field(default_factory=list)
    unresolved_uncertainties: list[str] = Field(default_factory=list)
    conflicts: list[Any] = Field(default_factory=list)
    rationale: str
    validation: ValidationSummaryDTO


class DecisionSummaryItem(BaseModel):
    """Paginated row summary for GET /api/decisions."""

    model_config = ConfigDict(extra="forbid")

    case_id: str
    campaign_id: str
    campaign_title: str | None = None
    as_of: str
    decision_deadline: str
    objective: Literal["cost_per_outcome", "net_value", "max_confirmed_outcomes"]
    success_event: str
    status: Literal["optimal", "feasible_suboptimal", "infeasible"]
    is_funded: bool
    outcome_quantity_kind: Literal["confirmed", "projected"]
    budget_usd: MoneyNumber
    allocated_budget_usd: MoneyNumber
    unallocated_budget_usd: MoneyNumber
    allocation_count: int
    rationale_preview: str


class DecisionListResponse(BaseModel):
    """Paginated and filtered list of scored decisions."""

    model_config = ConfigDict(extra="forbid")

    total: int
    limit: int
    offset: int
    items: list[DecisionSummaryItem] = Field(default_factory=list)


class CampaignFundingSummary(BaseModel):
    """Per-campaign aggregate funding statistics."""

    model_config = ConfigDict(extra="forbid")

    campaign_id: str
    campaign_title: str | None = None
    request_count: int
    funded_count: int
    infeasible_count: int
    total_budget_usd: MoneyNumber
    total_allocated_usd: MoneyNumber
    total_unallocated_usd: MoneyNumber


class PortfolioSummaryResponse(BaseModel):
    """Aggregate portfolio summary derived strictly from the 500 validated scored decisions."""

    model_config = ConfigDict(extra="forbid")

    total_requests: int
    funded_requests: int
    infeasible_requests: int
    total_budget_usd: MoneyNumber
    total_allocated_budget_usd: MoneyNumber
    total_unallocated_budget_usd: MoneyNumber
    objective_distribution: dict[str, int]
    decision_status_breakdown: dict[str, int]
    outcome_evidence_breakdown: dict[str, int]
    funding_by_campaign: list[CampaignFundingSummary] = Field(default_factory=list)
