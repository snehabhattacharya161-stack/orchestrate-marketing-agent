"""Phase 2D.1 & 2D.2 evidence integration, deterministic optimizer, and independent validator."""

from .ab_analyzer import ABTestAnalyzer
from .allocation import (
    AllocationDecisionItem,
    BindingConstraint,
    CandidateRejection,
    DecisionPlan,
    OptimizationMethod,
    OptimizationStatus,
    ValidatedDecisionResult,
    ValidationCheckResult,
    ValidationReport,
    ValidationRoute,
)
from .constraints import check_fixed_bundle_subset_feasible, evaluate_candidate_eligibility
from .creative_bridge import CreativeEvidenceBridge, RestrictionClassifier
from .decision_service import DecisionService
from .dossier import CaseDossierAssembler
from .experiment_planner import ExperimentPlanner, evaluate_test_slot
from .objective import (
    compute_candidate_marginal_efficiency,
    compute_plan_objective_value,
    compute_projected_block_outcomes,
)
from .optimizer import DecisionOptimizer
from .output_composer import (
    REQUIRED_HEADERS,
    OutputComposer,
    OutputRow,
    OutputValidationReport,
    OutputValidator,
)
from .schemas import (
    ABArmAssessment,
    ABDeliveryMetrics,
    ABTestAssessment,
    CandidateOptionEvidence,
    CreativeComplianceCheck,
    CreativeEvidenceSummary,
    ExperimentPlan,
    ExperimentSlotEvaluation,
    IntegratedCaseDossier,
    RestrictionRecord,
    VideoSegmentHotspot,
)
from .validator import IndependentDecisionValidator

__all__ = [
    "ABArmAssessment",
    "ABDeliveryMetrics",
    "ABTestAnalyzer",
    "ABTestAssessment",
    "AllocationDecisionItem",
    "BindingConstraint",
    "CandidateOptionEvidence",
    "CandidateRejection",
    "CaseDossierAssembler",
    "CreativeComplianceCheck",
    "CreativeEvidenceBridge",
    "CreativeEvidenceSummary",
    "DecisionOptimizer",
    "DecisionPlan",
    "DecisionService",
    "ExperimentPlan",
    "ExperimentPlanner",
    "ExperimentSlotEvaluation",
    "IndependentDecisionValidator",
    "IntegratedCaseDossier",
    "OptimizationMethod",
    "OptimizationStatus",
    "OutputComposer",
    "OutputRow",
    "OutputValidationReport",
    "OutputValidator",
    "REQUIRED_HEADERS",
    "RestrictionClassifier",
    "RestrictionRecord",
    "ValidatedDecisionResult",
    "ValidationCheckResult",
    "ValidationReport",
    "ValidationRoute",
    "VideoSegmentHotspot",
    "check_fixed_bundle_subset_feasible",
    "compute_candidate_marginal_efficiency",
    "compute_plan_objective_value",
    "compute_projected_block_outcomes",
    "evaluate_candidate_eligibility",
    "evaluate_test_slot",
]
