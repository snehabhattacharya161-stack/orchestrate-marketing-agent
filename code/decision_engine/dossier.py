"""CaseDossierAssembler fusing Phase 1, Phase 2B, Phase 2C, and Phase 2D.1 evidence."""

from __future__ import annotations

from decimal import Decimal
from typing import Iterable

from agent.economic_parser import check_min_confirmed_outcomes, evaluate_economic_formula
from agent.request_interpreter import RequestInterpreter
from data_engine import MarketingDataEngine
from data_engine.models import AdScopeEvaluation, CaseEvidenceBundle, MarketingRequest
from multimodal import CreativeEvidenceService

from .ab_analyzer import ABTestAnalyzer
from .creative_bridge import CreativeEvidenceBridge, RestrictionClassifier
from .experiment_planner import ExperimentPlanner
from .schemas import (
    CandidateOptionEvidence,
    CreativeComplianceCheck,
    CreativeEvidenceSummary,
    IntegratedCaseDossier,
    RestrictionRecord,
)


def _to_dec(val: float | int | str | None) -> Decimal | None:
    if val is None:
        return None
    return Decimal(str(val))


class CaseDossierAssembler:
    """Assembles an IntegratedCaseDossier without performing budget optimization."""

    def __init__(
        self,
        data_engine: MarketingDataEngine,
        request_interpreter: RequestInterpreter | None = None,
        creative_service: CreativeEvidenceService | None = None,
        allow_live_provider: bool = False,
    ) -> None:
        self.data_engine = data_engine
        self.interpreter = request_interpreter or RequestInterpreter(data_engine)
        self.creative_service = creative_service or CreativeEvidenceService.from_repo_root(
            data_engine.paths.repo_root
        )
        self.ab_analyzer = ABTestAnalyzer(data_engine)
        self.creative_bridge = CreativeEvidenceBridge(
            self.creative_service,
            allow_live_provider=allow_live_provider,
        )
        self.restriction_classifier = RestrictionClassifier()
        self.experiment_planner = ExperimentPlanner()

    def _build_option_evidence(
        self,
        request: MarketingRequest,
        ev: AdScopeEvaluation,
        interpreted_formula,
        min_confirmed_constraint,
        creative_summary: CreativeEvidenceSummary | None,
        is_client: bool,
    ) -> CandidateOptionEvidence:
        """Fuse metrics, economic formula output, and typed restrictions for one (ad, scope)."""
        restrictions: list[RestrictionRecord] = []
        blocking_reasons: list[str] = list(ev.capacity.ineligible_reasons)

        if is_client:
            if ev.ad_limit is not None:
                rec = self.restriction_classifier.evaluate_limit(
                    request=request,
                    limit=ev.ad_limit,
                    creative=creative_summary,
                    video_segments=ev.video_segments,
                )
                restrictions.append(rec)
                if creative_summary is not None and rec.restriction_type in (
                    "creative_compliance",
                    "placement_slot",
                    "date_dependent_clearance",
                ):
                    status_map = {
                        "resolved_compliant": "compliant",
                        "resolved_non_compliant": "non_compliant",
                        "resolved_blocked": "non_compliant",
                        "unresolved_pending_evidence": "unresolved_missing_evidence",
                        "informational": "compliant",
                    }
                    creative_summary.compliance_checks.append(
                        CreativeComplianceCheck(
                            restriction_id=rec.restriction_id,
                            source_id=rec.source_id,
                            requirement=rec.evidence_requirement or rec.source_reason,
                            status=status_map[rec.resolution_status],  # type: ignore[arg-type]
                            reason=rec.explanation,
                            evidence_source_ids=list(creative_summary.source_ids),
                        )
                    )
                if rec.blocks_fundability:
                    blocking_reasons.append(f"{rec.restriction_type}:{rec.explanation}")

            if ev.capacity.fundable:
                q_recs = self.restriction_classifier.extract_question_restrictions(
                    request=request,
                    ad_id=ev.ad.ad_id,
                    scope_id=ev.scope.scope_id,
                    creative=creative_summary,
                )
                for qrec in q_recs:
                    restrictions.append(qrec)
                    if creative_summary is not None:
                        status_map = {
                            "resolved_compliant": "compliant",
                            "resolved_non_compliant": "non_compliant",
                            "resolved_blocked": "non_compliant",
                            "unresolved_pending_evidence": "unresolved_missing_evidence",
                            "informational": "compliant",
                        }
                        creative_summary.compliance_checks.append(
                            CreativeComplianceCheck(
                                restriction_id=qrec.restriction_id,
                                source_id=qrec.source_id,
                                requirement=qrec.evidence_requirement or qrec.source_reason,
                                status=status_map[qrec.resolution_status],  # type: ignore[arg-type]
                                reason=qrec.explanation,
                                evidence_source_ids=list(creative_summary.source_ids),
                            )
                        )
                    if qrec.blocks_fundability:
                        blocking_reasons.append(f"{qrec.restriction_type}:{qrec.explanation}")

        passes_min_confirmed = check_min_confirmed_outcomes(
            min_confirmed_constraint,
            ev.qualifying_outcomes,
            ev.outcomes_status,
        )
        if not passes_min_confirmed and is_client:
            blocking_reasons.append(
                f"min_confirmed_outcomes_not_met(status={ev.outcomes_status}, outcomes={ev.qualifying_outcomes})"
            )

        primary_val = _to_dec(ev.primary.value)
        primary_status = ev.primary.status
        qty_kind: str = "confirmed"

        if is_client and interpreted_formula.formula_type in (
            "per_ad_direct_contribution",
            "projected_reservation_net_value",
            "projected_fixed_block_outcomes",
        ):
            econ_res = evaluate_economic_formula(
                interpreted_formula,
                ad_id=ev.ad.ad_id,
                scope_id=ev.scope.scope_id,
                spend_usd=ev.spend_usd,
                qualifying_outcomes=ev.qualifying_outcomes,
                outcomes_status=ev.outcomes_status,
            )
            qty_kind = econ_res.outcome_quantity_kind
            if econ_res.ok and econ_res.value is not None:
                primary_val = Decimal(str(econ_res.value))
                primary_status = (
                    "projected" if econ_res.outcome_quantity_kind == "projected" else "confirmed"
                )
        elif interpreted_formula.formula_type == "fixed_bundle_projected_outcomes":
            qty_kind = "projected"

        fundable_after = bool(
            is_client
            and ev.capacity.fundable
            and not any(r.blocks_fundability for r in restrictions)
        )

        source_ids = list(ev.source_ids)
        for r in restrictions:
            if r.source_id not in source_ids:
                source_ids.append(r.source_id)
        if creative_summary is not None:
            for sid in creative_summary.source_ids:
                if sid not in source_ids:
                    source_ids.append(sid)

        return CandidateOptionEvidence(
            ad_id=ev.ad.ad_id,
            scope_id=ev.scope.scope_id,
            ad_source=ev.ad.ad_source,  # type: ignore[arg-type]
            scope_eligible=(ev.scope.eligible == 1),
            scope_owned_by_case=(ev.scope.case_id == request.case_id),
            fundable_by_data_engine=ev.capacity.fundable,
            fundable_after_restrictions=fundable_after,
            blocking_reasons=list(dict.fromkeys(blocking_reasons)),
            spend_usd=Decimal(str(ev.spend_usd)),
            qualifying_outcomes=ev.qualifying_outcomes,
            outcomes_status=ev.outcomes_status,
            outcome_quantity_kind=qty_kind,  # type: ignore[arg-type]
            primary_metric_name=ev.primary.name,
            primary_value=primary_val,
            primary_status=primary_status,
            primary_settles_on=ev.primary.settles_on,
            primary_settles_after_deadline=ev.primary.settles_after_deadline,
            secondary_metric_name=ev.secondary.name,
            secondary_value_pct=_to_dec(ev.secondary.value),
            secondary_status=ev.secondary.status,
            secondary_operator=ev.secondary.operator,  # type: ignore[arg-type]
            secondary_limit_pct=Decimal(str(ev.secondary.limit)),
            secondary_meets_limit=ev.secondary.meets_limit,
            secondary_settles_on=ev.secondary.settles_on,
            secondary_settles_after_deadline=ev.secondary.settles_after_deadline,
            passes_min_confirmed_constraint=passes_min_confirmed,
            scope_max_spend_usd=_to_dec(ev.scope.max_spend_usd),
            ad_limit_max_spend_usd=_to_dec(ev.ad_limit.max_spend_usd if ev.ad_limit else None),
            effective_max_spend_usd=Decimal(str(ev.capacity.effective_max_spend_usd)),
            remaining_capacity=ev.capacity.remaining_capacity,
            has_operational_capacity_cap=ev.capacity.has_operational_capacity_cap,
            restrictions=restrictions,
            creative_summary=creative_summary,
            source_ids=source_ids,
        )

    def build_dossier(
        self,
        case_id_or_request: str | MarketingRequest,
        include_sample: bool = True,
        available_for_test_usd: Decimal | None = None,
    ) -> IntegratedCaseDossier:
        """Assemble the complete Phase 2D.1 IntegratedCaseDossier for one request."""
        request = (
            case_id_or_request
            if isinstance(case_id_or_request, MarketingRequest)
            else self.data_engine.get_request_by_id(case_id_or_request, include_sample=include_sample)
        )
        bundle: CaseEvidenceBundle = self.data_engine.build_case_bundle(request)
        interpreted = self.interpreter.interpret(request)

        ab_assessments = self.ab_analyzer.analyze_bundle(bundle)
        creative_summaries = self.creative_bridge.collect_for_case(
            request=request,
            bundle=bundle,
            interpreted=interpreted,
        )

        client_options: list[CandidateOptionEvidence] = []
        all_restrictions: list[RestrictionRecord] = []
        for ev in bundle.client_evaluations:
            opt = self._build_option_evidence(
                request=request,
                ev=ev,
                interpreted_formula=interpreted.economic_formula,
                min_confirmed_constraint=interpreted.min_confirmed_outcomes_constraint,
                creative_summary=creative_summaries.get(ev.ad.ad_id),
                is_client=True,
            )
            client_options.append(opt)
            all_restrictions.extend(opt.restrictions)

        peer_benchmarks: list[CandidateOptionEvidence] = [
            self._build_option_evidence(
                request=request,
                ev=ev,
                interpreted_formula=interpreted.economic_formula,
                min_confirmed_constraint=None,
                creative_summary=creative_summaries.get(ev.ad.ad_id),
                is_client=False,
            )
            for ev in bundle.peer_evaluations
        ]

        experiment_plan = self.experiment_planner.build_plan(
            request=request,
            bundle=bundle,
            interpreted=interpreted,
            ab_assessments=ab_assessments,
            available_for_test_usd=available_for_test_usd,
        )

        source_ids = list(bundle.source_ids)
        for ab in ab_assessments:
            source_ids.extend(ab.source_ids)
        for cs in creative_summaries.values():
            source_ids.extend(cs.source_ids)
        if experiment_plan is not None:
            source_ids.extend(experiment_plan.source_ids)

        ambiguities = list(interpreted.ambiguities)
        for r in all_restrictions:
            if r.resolution_status == "unresolved_pending_evidence":
                ambiguities.append(
                    f"Unresolved compliance restriction ({r.restriction_id}): {r.explanation}"
                )

        return IntegratedCaseDossier(
            case_id=request.case_id,
            campaign_id=request.campaign_id,
            as_of=request.as_of,
            decision_deadline=request.decision_deadline,
            budget_usd=Decimal(str(request.budget_usd)),
            primary_objective=request.objective,  # type: ignore[arg-type]
            success_event=request.success_event,
            formula_type=interpreted.economic_formula.formula_type,
            outcome_quantity_kind=interpreted.economic_formula.outcome_quantity_kind,
            is_economic_formula_complete=interpreted.is_economic_formula_complete,
            is_decision_ready=interpreted.is_decision_ready,
            client_options=client_options,
            peer_benchmarks=peer_benchmarks,
            ab_assessments=ab_assessments,
            creative_summaries=creative_summaries,
            restrictions=all_restrictions,
            experiment_plan=experiment_plan,
            ambiguities=list(dict.fromkeys(ambiguities)),
            conflicts=list(interpreted.conflicts),
            source_ids=list(dict.fromkeys(source_ids)),
        )
