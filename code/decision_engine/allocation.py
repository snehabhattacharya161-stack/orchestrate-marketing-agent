"""Typed Pydantic v2 schemas for Phase 2D.2 deterministic allocation plans and validation."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .schemas import ExperimentPlan, IntegratedCaseDossier


OptimizationStatus = Literal["optimal", "feasible_suboptimal", "infeasible"]
OptimizationMethod = Literal[
    "exact_laminar_greedy",
    "exact_branch_and_bound_enumeration",
    "greedy_fallback",
    "infeasible_empty",
]
ValidationRoute = Literal[
    "confirmed_historical_reconciliation",
    "projected_combinatorial_validation",
    "empty_allocation_check",
]


class AllocationDecisionItem(BaseModel):
    """One funded (ad_variant_id, scope_id) decision item with exact Decimal USD spend."""

    model_config = ConfigDict(extra="forbid")

    ad_variant_id: str = Field(min_length=1)
    scope_id: str = Field(min_length=1)
    allocation_usd: Decimal = Field(gt=Decimal("0"))
    outcome_quantity_kind: Literal["confirmed", "projected"] = "confirmed"
    expected_primary_value: Decimal | None = None
    option_name: str | None = None
    basis_note: str = Field(min_length=1)
    source_ids: list[str] = Field(default_factory=list)


class CandidateRejection(BaseModel):
    """Audit record explaining why a candidate option was rejected or left unfunded."""

    model_config = ConfigDict(extra="forbid")

    ad_id: str = Field(min_length=1)
    scope_id: str = Field(min_length=1)
    reasons: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)


class BindingConstraint(BaseModel):
    """Records a hard constraint that capped or bounded the optimal allocation."""

    model_config = ConfigDict(extra="forbid")

    constraint_type: Literal[
        "request_budget",
        "scope_max_spend",
        "ad_limit_max_spend",
        "indivisible_block_or_reservation",
        "fixed_bundle_cap",
        "at_most_one_option",
        "secondary_guardrail",
        "min_confirmed_outcomes",
        "local_non_transferable",
        "all_candidates_ineligible",
    ]
    target_id: str = Field(min_length=1)
    limit_value: str = Field(min_length=1)
    utilized_value: str = Field(min_length=1)
    detail: str = Field(min_length=1)


class DecisionPlan(BaseModel):
    """Deterministic optimization output before final CSV serialization."""

    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1)
    status: OptimizationStatus
    objective: Literal["cost_per_outcome", "net_value", "max_confirmed_outcomes"]
    formula_type: str = Field(min_length=1)
    outcome_quantity_kind: Literal["confirmed", "projected"]
    optimization_method: OptimizationMethod
    allocations: list[AllocationDecisionItem] = Field(default_factory=list)
    selected_bundle_options: list[str] = Field(default_factory=list)
    budget_usd: Decimal
    total_allocated_usd: Decimal
    unallocated_budget_usd: Decimal
    objective_value: Decimal | None = None
    objective_unit: str = Field(min_length=1)
    binding_constraints: list[BindingConstraint] = Field(default_factory=list)
    rejected_candidates: list[CandidateRejection] = Field(default_factory=list)
    unresolved_uncertainties: list[str] = Field(default_factory=list)
    decision_explanation: str = Field(min_length=1)
    evidence_refs: list[str] = Field(default_factory=list)


class ValidationCheckResult(BaseModel):
    """One atomic verification check performed by IndependentDecisionValidator."""

    model_config = ConfigDict(extra="forbid")

    check_name: str = Field(min_length=1)
    passed: bool
    detail: str = Field(min_length=1)


class ValidationReport(BaseModel):
    """Independent validation verdict proving whether a DecisionPlan is safe to accept."""

    model_config = ConfigDict(extra="forbid")

    valid: bool
    validation_route: ValidationRoute
    recomputed_total_allocated_usd: Decimal
    recomputed_unallocated_budget_usd: Decimal
    recomputed_objective_value: Decimal | None = None
    checks: list[ValidationCheckResult] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class ValidatedDecisionResult(BaseModel):
    """Service-layer container uniting dossier, optimal decision, validation, and post-rollout test plan."""

    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1)
    accepted: bool
    dossier: IntegratedCaseDossier
    plan: DecisionPlan
    validation: ValidationReport
    experiment_plan: ExperimentPlan | None = None
