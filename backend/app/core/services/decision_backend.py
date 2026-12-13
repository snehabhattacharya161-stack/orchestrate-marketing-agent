"""Service layer connecting FastAPI routes to the Phase 1-2D deterministic decision engine."""

from __future__ import annotations

import csv
import json
import threading
import uuid
from collections import Counter, OrderedDict, defaultdict
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from ..config import BackendSettings, ensure_code_on_path
from ..schemas import (
    AllocationItemDTO,
    BindingConstraintDTO,
    CampaignFundingSummary,
    CandidateMetricDTO,
    ComparisonItemDTO,
    CreativeRecommendationDTO,
    CreativeSummaryDTO,
    DecisionDetailResponse,
    DecisionListResponse,
    DecisionSubmitRequest,
    DecisionSummaryItem,
    EvidenceRefDTO,
    HealthResponse,
    PortfolioSummaryResponse,
    RejectedCandidateDTO,
    ValidationSummaryDTO,
)


class BackendDomainError(Exception):
    """Base domain error with structured API error code and HTTP status."""

    def __init__(
        self,
        message: str,
        *,
        error_code: str = "backend_error",
        status_code: int = 400,
        details: list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.error_code = error_code
        self.status_code = status_code
        self.details = details or []


class CaseNotFoundError(BackendDomainError):
    """Raised when a requested case_id does not exist."""

    def __init__(self, case_id: str) -> None:
        super().__init__(
            f"Unknown case_id: '{case_id}'.",
            error_code="case_not_found",
            status_code=404,
            details=[f"No scored or sample request found for '{case_id}'."],
        )


class PayloadValidationError(BackendDomainError):
    """Raised when a submitted request cannot be evaluated safely without fabricating data."""

    def __init__(self, message: str, details: list[str] | None = None) -> None:
        super().__init__(
            message,
            error_code="validation_error",
            status_code=422,
            details=details or [],
        )


class DecisionBackendService:
    """Thread-safe service caching startup datasets and routing decisions through DecisionService."""

    def __init__(
        self,
        settings: BackendSettings,
        *,
        data_engine: Any | None = None,
        decision_service: Any | None = None,
    ) -> None:
        self.settings = settings
        self._lock = threading.RLock()
        ensure_code_on_path(settings.code_dir)

        from data_engine import MarketingDataEngine
        from data_engine.briefs import load_all_campaign_briefs
        from decision_engine import (
            DecisionService,
            OutputComposer,
            OutputValidator,
        )
        from multimodal import (
            CreativeEvidenceService,
            MediaAnalysisCache,
            MediaInventory,
        )

        self.engine = data_engine or MarketingDataEngine.from_repo_root(settings.repo_root)
        self._cache_store = MediaAnalysisCache(settings.creative_cache_path)
        if decision_service is not None:
            self.decision_service = decision_service
        else:
            inventory = MediaInventory.from_repo_root(settings.repo_root)
            creative_svc = CreativeEvidenceService(
                inventory=inventory,
                provider=None,
                cache=self._cache_store,
            )
            self.decision_service = DecisionService(
                data_engine=self.engine,
                creative_service=creative_svc,
                allow_live_provider=settings.allow_live_media,
            )

        self.composer = OutputComposer()
        self.output_validator = OutputValidator(self.engine)

        self._scored_requests = self.engine.load_scored_requests()
        self._sample_requests = self.engine.load_sample_requests()
        self._scored_by_id = {r.case_id: r for r in self._scored_requests}
        self._sample_by_id = {r.case_id: r for r in self._sample_requests}
        self._briefs_by_id = load_all_campaign_briefs(self.engine.paths.campaign_briefs_dir)

        self._output_rows_by_id: dict[str, dict[str, Any]] = {}
        self._summary_items: list[DecisionSummaryItem] = []
        self._portfolio_summary: PortfolioSummaryResponse | None = None
        self._portfolio_summary_bytes: bytes | None = None
        self._export_json_bytes: bytes | None = None
        self._output_csv_valid = False
        self._detail_cache: OrderedDict[str, DecisionDetailResponse] = OrderedDict()

        self._load_output_csv_index()

    def _load_output_csv_index(self) -> None:
        csv_path = self.settings.output_csv_path
        if not csv_path.is_file():
            self._output_csv_valid = False
            return

        expected_ids = [r.case_id for r in self._scored_requests]
        report = self.output_validator.validate_csv_file(
            csv_path,
            expected_case_ids=expected_ids,
            strict_full_500=True,
        )
        if not report.valid:
            self._output_csv_valid = False
            return

        with csv_path.open("r", encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))

        self._output_csv_valid = True
        self._output_rows_by_id = {row["case_id"]: row for row in rows}
        self._summary_items = []

        total_budget = Decimal("0.00")
        total_alloc = Decimal("0.00")
        total_unalloc = Decimal("0.00")
        obj_counts: Counter[str] = Counter()
        status_counts: Counter[str] = Counter()
        evidence_counts: Counter[str] = Counter()
        camp_stats: dict[str, dict[str, Any]] = defaultdict(
            lambda: {
                "request_count": 0,
                "funded_count": 0,
                "infeasible_count": 0,
                "total_budget": Decimal("0.00"),
                "total_allocated": Decimal("0.00"),
                "total_unallocated": Decimal("0.00"),
            }
        )

        for req in self._scored_requests:
            row = self._output_rows_by_id[req.case_id]
            allocs = json.loads(row["allocations_json"])
            metrics = json.loads(row["decision_metrics_json"])
            unalloc_dec = Decimal(str(row["unallocated_budget_usd"]))
            budget_dec = Decimal(str(req.budget_usd))
            alloc_dec = sum(
                (Decimal(str(item["allocation_usd"])) for item in allocs),
                Decimal("0.00"),
            )
            is_funded = len(allocs) > 0
            status_val: Literal["optimal", "feasible_suboptimal", "infeasible"] = (
                "optimal" if is_funded else "infeasible"
            )
            has_projected = any(
                (m.get("primary") or {}).get("status") == "projected" for m in metrics
            )
            outcome_kind: Literal["confirmed", "projected"] = (
                "projected" if has_projected else "confirmed"
            )
            brief = self._briefs_by_id.get(req.campaign_id)
            camp_title = brief.title if brief else None
            rationale_txt = row["rationale"].strip()
            preview = rationale_txt if len(rationale_txt) <= 180 else rationale_txt[:177] + "..."

            self._summary_items.append(
                DecisionSummaryItem(
                    case_id=req.case_id,
                    campaign_id=req.campaign_id,
                    campaign_title=camp_title,
                    as_of=req.as_of,
                    decision_deadline=req.decision_deadline,
                    objective=req.objective,  # type: ignore[arg-type]
                    success_event=req.success_event,
                    status=status_val,
                    is_funded=is_funded,
                    outcome_quantity_kind=outcome_kind,
                    budget_usd=budget_dec,
                    allocated_budget_usd=alloc_dec,
                    unallocated_budget_usd=unalloc_dec,
                    allocation_count=len(allocs),
                    rationale_preview=preview,
                )
            )

            total_budget += budget_dec
            total_alloc += alloc_dec
            total_unalloc += unalloc_dec
            obj_counts[req.objective] += 1
            status_counts[status_val] += 1
            evidence_counts[
                "cases_with_projected_metrics" if has_projected else "cases_with_confirmed_only_metrics"
            ] += 1

            c_entry = camp_stats[req.campaign_id]
            c_entry["request_count"] += 1
            if is_funded:
                c_entry["funded_count"] += 1
            else:
                c_entry["infeasible_count"] += 1
            c_entry["total_budget"] += budget_dec
            c_entry["total_allocated"] += alloc_dec
            c_entry["total_unallocated"] += unalloc_dec

        campaign_list = [
            CampaignFundingSummary(
                campaign_id=cid,
                campaign_title=self._briefs_by_id[cid].title if cid in self._briefs_by_id else None,
                request_count=st["request_count"],
                funded_count=st["funded_count"],
                infeasible_count=st["infeasible_count"],
                total_budget_usd=st["total_budget"],
                total_allocated_usd=st["total_allocated"],
                total_unallocated_usd=st["total_unallocated"],
            )
            for cid, st in sorted(camp_stats.items())
        ]

        self._portfolio_summary = PortfolioSummaryResponse(
            total_requests=len(self._scored_requests),
            funded_requests=status_counts.get("optimal", 0) + status_counts.get("feasible_suboptimal", 0),
            infeasible_requests=status_counts.get("infeasible", 0),
            total_budget_usd=total_budget,
            total_allocated_budget_usd=total_alloc,
            total_unallocated_budget_usd=total_unalloc,
            objective_distribution=dict(sorted(obj_counts.items())),
            decision_status_breakdown={
                "optimal": status_counts.get("optimal", 0),
                "feasible_suboptimal": status_counts.get("feasible_suboptimal", 0),
                "infeasible": status_counts.get("infeasible", 0),
            },
            outcome_evidence_breakdown=dict(sorted(evidence_counts.items())),
            funding_by_campaign=campaign_list,
        )
        self._portfolio_summary_bytes = self._portfolio_summary.model_dump_json().encode("utf-8")

        from ..schemas.responses import _decimal_to_json_number

        export_records = [
            {
                "case_id": row["case_id"],
                "allocations": json.loads(row["allocations_json"]),
                "unallocated_budget_usd": _decimal_to_json_number(
                    Decimal(str(row["unallocated_budget_usd"]))
                ),
                "decision_metrics": json.loads(row["decision_metrics_json"]),
                "creative_recommendations": json.loads(row["creative_recommendations_json"]),
                "comparisons": json.loads(row["comparisons_json"]),
                "evidence_refs": json.loads(row["evidence_refs_json"]),
                "rationale": row["rationale"],
            }
            for row in (self._output_rows_by_id[r.case_id] for r in self._scored_requests)
        ]
        self._export_json_bytes = json.dumps(
            {"count": len(export_records), "decisions": export_records},
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")

    def close(self) -> None:
        """Release cached runtime structures gracefully during app shutdown."""
        with self._lock:
            self._detail_cache.clear()
            self._export_json_bytes = None
            self._portfolio_summary_bytes = None

    def get_health(self) -> HealthResponse:
        dataset_ok = (
            self.settings.dataset_dir.is_dir()
            and self.engine.paths.marketing_requests_csv.is_file()
            and len(self._scored_requests) == 500
        )
        engine_ok = self.decision_service is not None and len(self._briefs_by_id) > 0
        status: Literal["ok", "degraded"] = (
            "ok" if (dataset_ok and engine_ok and self._output_csv_valid) else "degraded"
        )
        return HealthResponse(
            status=status,
            app_version=self.settings.app_version,
            decision_engine_available=engine_ok,
            dataset_available=dataset_ok,
            output_csv_available=self._output_csv_valid,
            scored_case_count=len(self._scored_requests),
            creative_cache_entries=len(self._cache_store._entries),
        )

    def list_decisions(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        status: Literal["optimal", "feasible_suboptimal", "infeasible"] | None = None,
        campaign_id: str | None = None,
        objective: Literal["cost_per_outcome", "net_value", "max_confirmed_outcomes"] | None = None,
        funded: bool | None = None,
    ) -> DecisionListResponse:
        filtered = self._summary_items
        if status is not None:
            filtered = [item for item in filtered if item.status == status]
        if campaign_id is not None:
            filtered = [item for item in filtered if item.campaign_id == campaign_id]
        if objective is not None:
            filtered = [item for item in filtered if item.objective == objective]
        if funded is not None:
            filtered = [item for item in filtered if item.is_funded is funded]

        page = filtered[offset : offset + limit]
        return DecisionListResponse(
            total=len(filtered),
            limit=limit,
            offset=offset,
            items=page,
        )

    def get_portfolio_summary(self) -> PortfolioSummaryResponse:
        if self._portfolio_summary is None:
            raise BackendDomainError(
                "Validated 500-case output summary is unavailable.",
                error_code="output_unavailable",
                status_code=503,
            )
        return self._portfolio_summary

    def _to_detail_response(
        self,
        *,
        request_obj: Any,
        bundle: Any,
        interpreted: Any,
        res: Any,
        request_mode: Literal["scored_case", "existing_case", "custom_question"],
    ) -> DecisionDetailResponse:
        if not res.accepted or not res.validation.valid:
            raise BackendDomainError(
                f"Decision for '{request_obj.case_id}' failed independent validation.",
                error_code="independent_validation_failed",
                status_code=422,
                details=list(res.validation.errors),
            )

        composed = self.composer.compose_row(res, bundle, interpreted)
        alloc_meta = {(a.ad_variant_id, a.scope_id): a for a in res.plan.allocations}
        allocs_dto = [
            AllocationItemDTO(
                ad_variant_id=item["ad_variant_id"],
                scope=item["scope"],
                allocation_usd=Decimal(str(item["allocation_usd"])),
                outcome_quantity_kind=(
                    alloc_meta[(item["ad_variant_id"], item["scope"]["scope_id"])].outcome_quantity_kind
                    if (item["ad_variant_id"], item["scope"]["scope_id"]) in alloc_meta
                    else None
                ),
                basis_note=(
                    alloc_meta[(item["ad_variant_id"], item["scope"]["scope_id"])].basis_note
                    if (item["ad_variant_id"], item["scope"]["scope_id"]) in alloc_meta
                    else None
                ),
            )
            for item in json.loads(composed.allocations_json)
        ]

        metrics_dto = [
            CandidateMetricDTO.model_validate(m)
            for m in json.loads(composed.decision_metrics_json)
        ]
        creative_recs_dto = [
            CreativeRecommendationDTO.model_validate(cr)
            for cr in json.loads(composed.creative_recommendations_json)
        ]
        comparisons_dto = [
            ComparisonItemDTO.model_validate(c)
            for c in json.loads(composed.comparisons_json)
        ]
        evidence_dto = [
            EvidenceRefDTO.model_validate(e)
            for e in json.loads(composed.evidence_refs_json)
        ]
        creative_summaries_dto = [
            CreativeSummaryDTO(
                ad_id=cs.ad_id,
                ad_source=cs.ad_source,
                media_kind=cs.media_kind,
                analysis_status=cs.analysis_status,
                cta=cs.cta,
                direct_visual_observations=list(cs.direct_visual_observations),
                visible_text_ocr=list(cs.visible_text_ocr),
                causal_guardrail_note=cs.causal_guardrail_note,
            )
            for cs in sorted(res.dossier.creative_summaries.values(), key=lambda x: x.ad_id)
        ]
        rejected_dto = [
            RejectedCandidateDTO(
                ad_id=rc.ad_id,
                scope_id=rc.scope_id,
                reasons=list(rc.reasons),
                source_ids=list(rc.source_ids),
            )
            for rc in res.plan.rejected_candidates
        ]
        binding_dto = [
            BindingConstraintDTO(
                constraint_type=bc.constraint_type,
                target_id=bc.target_id,
                limit_value=bc.limit_value,
                utilized_value=bc.utilized_value,
                detail=bc.detail,
            )
            for bc in res.plan.binding_constraints
        ]
        checks_passed = sum(1 for c in res.validation.checks if c.passed)
        validation_dto = ValidationSummaryDTO(
            valid=res.validation.valid,
            validation_route=res.validation.validation_route,
            recomputed_total_allocated_usd=res.validation.recomputed_total_allocated_usd,
            recomputed_unallocated_budget_usd=res.validation.recomputed_unallocated_budget_usd,
            checks_passed=checks_passed,
            checks_total=len(res.validation.checks),
            errors=list(res.validation.errors),
        )

        brief = self._briefs_by_id.get(request_obj.campaign_id)
        return DecisionDetailResponse(
            case_id=request_obj.case_id,
            request_mode=request_mode,
            campaign_id=request_obj.campaign_id,
            campaign_title=brief.title if brief else None,
            question=request_obj.question,
            as_of=request_obj.as_of,
            decision_deadline=request_obj.decision_deadline,
            objective=res.plan.objective,
            success_event=request_obj.success_event,
            formula_type=res.plan.formula_type,
            outcome_quantity_kind=res.plan.outcome_quantity_kind,
            status=res.plan.status,
            is_funded=len(res.plan.allocations) > 0,
            budget_usd=res.plan.budget_usd,
            total_allocated_usd=res.plan.total_allocated_usd,
            unallocated_budget_usd=res.plan.unallocated_budget_usd,
            objective_value=res.plan.objective_value,
            objective_unit=res.plan.objective_unit,
            allocations=allocs_dto,
            decision_metrics=metrics_dto,
            creative_recommendations=creative_recs_dto,
            creative_summaries=creative_summaries_dto,
            comparisons=comparisons_dto,
            evidence_refs=evidence_dto,
            rejected_candidates=rejected_dto,
            binding_constraints=binding_dto,
            unresolved_uncertainties=list(res.plan.unresolved_uncertainties),
            conflicts=list(res.dossier.conflicts),
            rationale=composed.rationale,
            validation=validation_dto,
        )

    def get_decision_detail(
        self,
        case_id: str,
        *,
        include_sample: bool = True,
    ) -> DecisionDetailResponse:
        with self._lock:
            if case_id in self._detail_cache:
                self._detail_cache.move_to_end(case_id)
                return self._detail_cache[case_id]

            is_scored = case_id in self._scored_by_id
            req = self._scored_by_id.get(case_id)
            if req is None and include_sample:
                req = self._sample_by_id.get(case_id)
            if req is None:
                raise CaseNotFoundError(case_id)

            bundle = self.engine.build_case_bundle(req)
            interpreted = self.decision_service.interpreter.interpret(req)
            dossier = self.decision_service.assembler.build_dossier(
                req,
                include_sample=include_sample,
            )
            res = self.decision_service.decide_dossier(
                dossier=dossier,
                bundle=bundle,
                interpreted=interpreted,
                include_sample=include_sample,
            )
            detail = self._to_detail_response(
                request_obj=req,
                bundle=bundle,
                interpreted=interpreted,
                res=res,
                request_mode="scored_case" if is_scored else "existing_case",
            )
            self._detail_cache[case_id] = detail
            while len(self._detail_cache) > self.settings.max_detail_cache_entries:
                self._detail_cache.popitem(last=False)
            return detail

    def _build_custom_bundle(
        self,
        req: Any,
        scope_ids: list[str],
    ) -> Any:
        """Assemble a read-only in-memory CaseEvidenceBundle for explicit verified campaign scopes."""
        from collections import defaultdict
        from data_engine.ads_deliveries import (
            get_ads_by_ids,
            get_ads_for_campaign,
            get_deliveries_for_ads,
            get_deliveries_for_scopes,
        )
        from data_engine.limits import get_latest_ad_limits
        from data_engine.models import AdScopeEvaluation, CaseEvidenceBundle, DeliveryRecord
        from data_engine.reports import get_latest_outcome_reports, get_latest_secondary_reports
        from data_engine.scopes import get_scopes_by_ids
        from data_engine.video_segments import get_video_segments_for_deliveries

        brief = self._briefs_by_id.get(req.campaign_id)
        raw_scopes = get_scopes_by_ids(self.engine.paths.case_scopes_db, scope_ids)
        missing_scopes = [sid for sid in scope_ids if sid not in raw_scopes]
        if missing_scopes:
            raise PayloadValidationError(
                "One or more requested scope_ids do not exist.",
                details=[f"Unknown scope_ids: {missing_scopes}"],
            )

        campaign_ads = get_ads_for_campaign(self.engine.paths.ads_db, req.campaign_id)
        campaign_client_ad_ids = {a.ad_id for a in campaign_ads if not a.is_peer}
        client_deliveries = get_deliveries_for_scopes(
            self.engine.paths.delivery_report_db,
            scope_ids,
            as_of=req.as_of,
        )
        valid_deliveries = [d for d in client_deliveries if d.ad_id in campaign_client_ad_ids]
        if not valid_deliveries:
            raise PayloadValidationError(
                f"No historical deliveries found for campaign '{req.campaign_id}' in the supplied scope_ids by {req.as_of}.",
                details=[
                    "Custom requests require scope_ids linked to the target campaign's ads before optimization."
                ],
            )

        # Bind scope ownership transiently in-memory to the synthetic request ID without mutating SQLite
        client_scopes = [
            replace(raw_scopes[sid], case_id=req.case_id) for sid in sorted(raw_scopes.keys())
        ]
        client_scopes_map = {s.scope_id: s for s in client_scopes}

        peer_ads = [a for a in campaign_ads if a.is_peer]
        peer_deliveries = get_deliveries_for_ads(
            self.engine.paths.delivery_report_db,
            [a.ad_id for a in peer_ads],
            as_of=req.as_of,
        )
        peer_scopes_map = get_scopes_by_ids(
            self.engine.paths.case_scopes_db,
            [d.scope_id for d in peer_deliveries],
        )

        all_deliveries = valid_deliveries + peer_deliveries
        all_deliv_ids = [d.delivery_id for d in all_deliveries]
        ads_map = {a.ad_id: a for a in campaign_ads}
        missing_ad_ids = {d.ad_id for d in all_deliveries} - set(ads_map.keys())
        if missing_ad_ids:
            ads_map.update(get_ads_by_ids(self.engine.paths.ads_db, sorted(missing_ad_ids)))

        latest_outcomes = get_latest_outcome_reports(
            self.engine.paths.outcome_reports_db,
            all_deliv_ids,
            as_of=req.as_of,
        )
        latest_secondary = get_latest_secondary_reports(
            self.engine.paths.secondary_reports_db,
            all_deliv_ids,
            as_of=req.as_of,
        )
        latest_limits = get_latest_ad_limits(
            self.engine.paths.ad_limits_db,
            list(client_scopes_map.keys()),
            as_of=req.as_of,
        )
        video_segments = get_video_segments_for_deliveries(
            self.engine.paths.video_segment_metrics_db,
            all_deliv_ids,
            as_of=req.as_of,
        )

        grouped_client: dict[tuple[str, str], list[DeliveryRecord]] = defaultdict(list)
        for d in valid_deliveries:
            grouped_client[(d.ad_id, d.scope_id)].append(d)

        client_evals: list[AdScopeEvaluation] = [
            self.engine._build_ad_scope_evaluation(
                request=req,
                ad=ads_map[ad_id],
                scope=client_scopes_map[scope_id],
                deliveries=tuple(delivs),
                latest_outcomes=latest_outcomes,
                latest_secondary=latest_secondary,
                ad_limit=latest_limits.get((scope_id, ad_id)),
                video_segments_by_deliv=video_segments,
            )
            for (ad_id, scope_id), delivs in sorted(grouped_client.items())
        ]

        grouped_peer: dict[tuple[str, str], list[DeliveryRecord]] = defaultdict(list)
        for d in peer_deliveries:
            grouped_peer[(d.ad_id, d.scope_id)].append(d)

        peer_evals: list[AdScopeEvaluation] = [
            self.engine._build_ad_scope_evaluation(
                request=req,
                ad=ads_map[ad_id],
                scope=peer_scopes_map[scope_id],
                deliveries=tuple(delivs),
                latest_outcomes=latest_outcomes,
                latest_secondary=latest_secondary,
                ad_limit=None,
                video_segments_by_deliv=video_segments,
            )
            for (ad_id, scope_id), delivs in sorted(grouped_peer.items())
        ]

        ab_comparisons = self.engine._build_ab_comparisons(req, valid_deliveries)
        all_source_ids: list[str] = [req.case_id]
        all_source_ids.extend(s.scope_id for s in client_scopes)
        for ev in client_evals + peer_evals:
            all_source_ids.extend(ev.source_ids)
        for comp in ab_comparisons:
            all_source_ids.extend(comp.source_ids)

        return CaseEvidenceBundle(
            request=req,
            brief=brief,
            client_scopes=tuple(client_scopes),
            client_evaluations=tuple(client_evals),
            peer_evaluations=tuple(peer_evals),
            ab_tests=ab_comparisons,
            campaign_ads=tuple(campaign_ads),
            source_ids=tuple(dict.fromkeys(all_source_ids)),
        )

    def submit_decision(self, payload: DecisionSubmitRequest) -> DecisionDetailResponse:
        """Process either an existing_case request or a custom_question with complete context."""
        from data_engine.models import MarketingRequest

        with self._lock:
            if payload.mode == "existing_case":
                assert payload.case_id is not None
                base_req = self._scored_by_id.get(payload.case_id)
                if base_req is None and payload.include_sample:
                    base_req = self._sample_by_id.get(payload.case_id)
                if base_req is None:
                    raise CaseNotFoundError(payload.case_id)

                if not payload.question:
                    return self.get_decision_detail(
                        payload.case_id,
                        include_sample=payload.include_sample,
                    )

                updated_req = MarketingRequest(
                    case_id=base_req.case_id,
                    campaign_id=base_req.campaign_id,
                    question=payload.question,
                    as_of=base_req.as_of,
                    decision_deadline=base_req.decision_deadline,
                    budget_usd=base_req.budget_usd,
                    objective=base_req.objective,
                    success_event=base_req.success_event,
                    outcome_value_usd=base_req.outcome_value_usd,
                    incentive_cost_usd=base_req.incentive_cost_usd,
                    secondary_metric=base_req.secondary_metric,
                    secondary_operator=base_req.secondary_operator,
                    secondary_limit_pct=base_req.secondary_limit_pct,
                )
                bundle = self.engine.build_case_bundle(updated_req)
                interpreted = self.decision_service.interpreter.interpret(updated_req)
                dossier = self.decision_service.assembler.build_dossier(
                    updated_req,
                    include_sample=payload.include_sample,
                )
                res = self.decision_service.decide_dossier(
                    dossier=dossier,
                    bundle=bundle,
                    interpreted=interpreted,
                    include_sample=payload.include_sample,
                )
                return self._to_detail_response(
                    request_obj=updated_req,
                    bundle=bundle,
                    interpreted=interpreted,
                    res=res,
                    request_mode="existing_case",
                )

            # custom_question mode: require complete campaign/scope/objective parameters (never fabricate!)
            missing: list[str] = []
            required_map = {
                "campaign_id": payload.campaign_id,
                "scope_ids": payload.scope_ids,
                "as_of": payload.as_of,
                "decision_deadline": payload.decision_deadline,
                "budget_usd": payload.budget_usd,
                "objective": payload.objective,
                "success_event": payload.success_event,
                "secondary_metric": payload.secondary_metric,
                "secondary_operator": payload.secondary_operator,
                "secondary_limit_pct": payload.secondary_limit_pct,
            }
            for fname, fval in required_map.items():
                if fval is None or (isinstance(fval, list) and len(fval) == 0):
                    missing.append(fname)
            if missing:
                raise PayloadValidationError(
                    "Cannot evaluate a custom marketing question without required campaign and scope parameters.",
                    details=[
                        f"Missing required field(s): {', '.join(missing)}.",
                        "Provide complete campaign/scope context or set mode='existing_case' with an existing scored case_id.",
                    ],
                )

            assert payload.campaign_id is not None
            if payload.campaign_id not in self._briefs_by_id:
                raise PayloadValidationError(
                    f"Unknown campaign_id '{payload.campaign_id}'.",
                    details=["Supplied campaign_id does not exist in dataset/campaign_briefs."],
                )

            assert payload.as_of is not None and payload.decision_deadline is not None
            if date.fromisoformat(payload.decision_deadline) < date.fromisoformat(payload.as_of):
                raise PayloadValidationError(
                    "decision_deadline cannot precede as_of.",
                    details=[f"as_of={payload.as_of}, decision_deadline={payload.decision_deadline}"],
                )

            assert payload.scope_ids is not None
            assert payload.budget_usd is not None
            assert payload.objective is not None
            assert payload.success_event is not None
            assert payload.secondary_metric is not None
            assert payload.secondary_operator is not None
            assert payload.secondary_limit_pct is not None
            assert payload.question is not None

            custom_req = MarketingRequest(
                case_id=f"custom_{uuid.uuid4().hex[:12]}",
                campaign_id=payload.campaign_id,
                question=payload.question,
                as_of=payload.as_of,
                decision_deadline=payload.decision_deadline,
                budget_usd=float(payload.budget_usd),
                objective=payload.objective,
                success_event=payload.success_event,
                outcome_value_usd=(
                    float(payload.outcome_value_usd)
                    if payload.outcome_value_usd is not None
                    else None
                ),
                incentive_cost_usd=(
                    float(payload.incentive_cost_usd)
                    if payload.incentive_cost_usd is not None
                    else None
                ),
                secondary_metric=payload.secondary_metric,
                secondary_operator=payload.secondary_operator,
                secondary_limit_pct=float(payload.secondary_limit_pct),
            )
            bundle = self._build_custom_bundle(custom_req, payload.scope_ids)
            interpreted = self.decision_service.interpreter.interpret(custom_req)
            dossier = self._build_custom_dossier(custom_req, bundle, interpreted)
            res = self.decision_service.decide_dossier(
                dossier=dossier,
                bundle=bundle,
                interpreted=interpreted,
                include_sample=False,
            )
            return self._to_detail_response(
                request_obj=custom_req,
                bundle=bundle,
                interpreted=interpreted,
                res=res,
                request_mode="custom_question",
            )

    def _build_custom_dossier(self, request: Any, bundle: Any, interpreted: Any) -> Any:
        """Assemble IntegratedCaseDossier directly from an in-memory custom CaseEvidenceBundle."""
        from decision_engine.schemas import IntegratedCaseDossier, RestrictionRecord

        assembler = self.decision_service.assembler
        ab_assessments = assembler.ab_analyzer.analyze_bundle(bundle)
        creative_summaries = assembler.creative_bridge.collect_for_case(
            request=request,
            bundle=bundle,
            interpreted=interpreted,
        )
        client_options = []
        all_restrictions: list[RestrictionRecord] = []
        for ev in bundle.client_evaluations:
            opt = assembler._build_option_evidence(
                request=request,
                ev=ev,
                interpreted_formula=interpreted.economic_formula,
                min_confirmed_constraint=interpreted.min_confirmed_outcomes_constraint,
                creative_summary=creative_summaries.get(ev.ad.ad_id),
                is_client=True,
            )
            client_options.append(opt)
            all_restrictions.extend(opt.restrictions)

        peer_benchmarks = [
            assembler._build_option_evidence(
                request=request,
                ev=ev,
                interpreted_formula=interpreted.economic_formula,
                min_confirmed_constraint=None,
                creative_summary=creative_summaries.get(ev.ad.ad_id),
                is_client=False,
            )
            for ev in bundle.peer_evaluations
        ]
        exp_plan = assembler.experiment_planner.build_plan(
            request=request,
            bundle=bundle,
            interpreted=interpreted,
            ab_assessments=ab_assessments,
            available_for_test_usd=None,
        )
        source_ids = list(bundle.source_ids)
        for ab in ab_assessments:
            source_ids.extend(ab.source_ids)
        for cs in creative_summaries.values():
            source_ids.extend(cs.source_ids)
        if exp_plan is not None:
            source_ids.extend(exp_plan.source_ids)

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
            primary_objective=request.objective,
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
            experiment_plan=exp_plan,
            ambiguities=list(dict.fromkeys(ambiguities)),
            conflicts=list(interpreted.conflicts),
            source_ids=list(dict.fromkeys(source_ids)),
        )

    def get_export_csv_path(self) -> Path:
        """Return strictly the validated repository output.csv path without user path input."""
        csv_path = self.settings.output_csv_path.resolve()
        if not csv_path.is_relative_to(self.settings.repo_root.resolve()):
            raise BackendDomainError(
                "Export path must remain within the repository root.",
                error_code="invalid_export_path",
                status_code=403,
            )
        if not csv_path.is_file() or not self._output_csv_valid:
            raise BackendDomainError(
                "Validated output.csv is unavailable for export.",
                error_code="export_unavailable",
                status_code=404,
            )
        return csv_path

    def get_export_json_bytes(self) -> bytes:
        """Return pre-serialized validated JSON export bytes for fast downloads."""
        if not self._output_csv_valid or self._export_json_bytes is None:
            raise BackendDomainError(
                "Validated output data is unavailable for JSON export.",
                error_code="export_unavailable",
                status_code=404,
            )
        return self._export_json_bytes
