"""High-level DecisionService coordinating evidence integration, optimization, validation, and test planning."""

from __future__ import annotations

from agent.interpretation_schemas import InterpretedRequest
from agent.request_interpreter import RequestInterpreter
from data_engine import MarketingDataEngine
from data_engine.models import CaseEvidenceBundle, MarketingRequest
from multimodal import CreativeEvidenceService

from .allocation import ValidatedDecisionResult
from .dossier import CaseDossierAssembler
from .experiment_planner import ExperimentPlanner
from .optimizer import DecisionOptimizer
from .schemas import IntegratedCaseDossier
from .validator import IndependentDecisionValidator


class DecisionService:
    """Service entrypoint uniting dossier assembly, constrained optimization, and independent validation."""

    def __init__(
        self,
        data_engine: MarketingDataEngine,
        creative_service: CreativeEvidenceService | None = None,
        allow_live_provider: bool = False,
    ) -> None:
        self.data_engine = data_engine
        self.interpreter = RequestInterpreter(data_engine)
        self.assembler = CaseDossierAssembler(
            data_engine=data_engine,
            request_interpreter=self.interpreter,
            creative_service=creative_service,
            allow_live_provider=allow_live_provider,
        )
        self.optimizer = DecisionOptimizer()
        self.validator = IndependentDecisionValidator(data_engine)
        self.experiment_planner = ExperimentPlanner()

    def decide_dossier(
        self,
        dossier: IntegratedCaseDossier,
        bundle: CaseEvidenceBundle | None = None,
        interpreted: InterpretedRequest | None = None,
        include_sample: bool = True,
    ) -> ValidatedDecisionResult:
        """Optimize, independently validate, and evaluate post-rollout test feasibility for a dossier."""
        if bundle is None or interpreted is None:
            req = self.data_engine.get_request_by_id(
                dossier.case_id, include_sample=include_sample
            )
            bundle = bundle or self.data_engine.build_case_bundle(req)
            interpreted = interpreted or self.interpreter.interpret(req)

        plan = self.optimizer.optimize(dossier, bundle, interpreted)
        validation = self.validator.validate(plan, dossier, bundle, interpreted)

        exp_plan = self.experiment_planner.build_plan(
            request=bundle.request,
            bundle=bundle,
            interpreted=interpreted,
            ab_assessments=dossier.ab_assessments,
            available_for_test_usd=plan.unallocated_budget_usd,
        )

        return ValidatedDecisionResult(
            case_id=dossier.case_id,
            accepted=validation.valid,
            dossier=dossier,
            plan=plan,
            validation=validation,
            experiment_plan=exp_plan,
        )

    def decide_case(
        self,
        case_id_or_request: str | MarketingRequest,
        include_sample: bool = True,
    ) -> ValidatedDecisionResult:
        """Assemble dossier, optimize allocations, and validate for one request."""
        request = (
            case_id_or_request
            if isinstance(case_id_or_request, MarketingRequest)
            else self.data_engine.get_request_by_id(
                case_id_or_request, include_sample=include_sample
            )
        )
        bundle = self.data_engine.build_case_bundle(request)
        interpreted = self.interpreter.interpret(request)
        dossier = self.assembler.build_dossier(request, include_sample=include_sample)
        return self.decide_dossier(
            dossier=dossier,
            bundle=bundle,
            interpreted=interpreted,
            include_sample=include_sample,
        )
