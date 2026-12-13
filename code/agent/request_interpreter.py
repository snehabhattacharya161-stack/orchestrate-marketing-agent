"""Phase 2B marketing request interpreter with CSV/brief/Phase 1 cross-validation."""

from __future__ import annotations

import json
import re

from pydantic import ValidationError

from data_engine import CaseEvidenceBundle, MarketingDataEngine, MarketingRequest

from .economic_parser import (
    _find_ad_term,
    _find_fixed_block_option,
    build_economic_formula_spec,
    extract_min_confirmed_outcomes_constraint,
)
from .exceptions import MalformedResponseError
from .interpretation_schemas import (
    ConflictFlag,
    EconomicFormulaSpec,
    FactEntry,
    InterpretedRequest,
    LLMInterpretationOverlay,
)
from .llm_client import BaseLLMClient
from .schemas import LLMMessage


_BUDGET_CLAIM_RE = re.compile(
    r"(?:budget(?: of| is)?|with the|have|on hand:?|commit)\s*\$(\d+(?:\.\d+)?)\b",
    re.IGNORECASE,
)


def _detect_creative_intent(question: str) -> bool:
    q = question.lower()
    triggers = (
        "propose",
        "recommend a ",
        "creative edit",
        "new creative",
        "new cut",
        "test next",
        "opening-shot",
        "opening edit",
        "write a testable",
        "rewrite",
        "draft a",
        "new still",
        "brief",
        "suggest an edit",
    )
    return any(t in q for t in triggers)


def _detect_experiment_mode(
    question: str,
    bundle: CaseEvidenceBundle | None,
) -> str:
    q = question.lower()
    mentions_completed = any(
        t in q
        for t in (
            "completed",
            "finished test",
            "ab test",
            "a/b",
            "comparison",
            "completed trial",
            "assigned-arm",
        )
    ) or (bundle is not None and len(bundle.ab_tests) > 0)
    mentions_proposed = any(
        t in q
        for t in (
            "propose",
            "future test",
            "test next",
            "controlled test",
            "draft a",
            "experiment",
            "two-arm",
            "would you test",
            "how to test",
        )
    )
    if mentions_completed and mentions_proposed:
        return "both"
    if mentions_completed:
        return "completed_ab_test"
    if mentions_proposed:
        return "proposed_experiment"
    return "none"


def _detect_creative_evidence_types(
    question: str,
    bundle: CaseEvidenceBundle | None,
) -> list[str]:
    q = question.lower()
    needed: list[str] = []
    if any(w in q for w in ("video", "opener", "opening", "cut", "playback", "scene")):
        needed.append("video")
    if any(w in q for w in ("timestamp", "segment", "second", "cta clicks per")):
        needed.append("video_segments")
    if any(w in q for w in ("image", "still", "carousel", "frame", "photo", "cup", "background")):
        needed.append("image")
    if any(w in q for w in ("copy", "headline", "caption", "wording", "sentence", "line")):
        needed.append("copy")
    if any(w in q for w in ("cta", "call to action", "button")):
        needed.append("cta")
    if any(w in q for w in ("peer", "competitor", "competitor's")) or (
        bundle is not None and len(bundle.peer_evaluations) > 0 and "borrow" in q
    ):
        needed.append("peer_creative")
    return needed


def _summarize_requested_decision(request: MarketingRequest) -> str:
    """Produce a concise deterministic summary of what decision the request asks for."""
    parts = [f"Optimize '{request.objective}' for '{request.success_event}'"]
    parts.append(f"within ${request.budget_usd:g} budget")
    parts.append(
        f"subject to {request.secondary_metric} {request.secondary_operator} {request.secondary_limit_pct:g}%"
    )
    if request.objective == "net_value" and request.outcome_value_usd is None:
        parts.append("using signed per-ad contribution terms")
    return " ".join(parts) + "."


def _build_scope_requirements(
    bundle: CaseEvidenceBundle | None,
) -> list[str]:
    reqs: list[str] = []
    if bundle is None:
        return reqs
    eligible = [s for s in bundle.client_scopes if s.is_client_eligible]
    ineligible = [s for s in bundle.client_scopes if not s.is_client_eligible]
    for s in eligible:
        loc = f"{s.region}, {s.country}" if s.region else s.country
        cap_txt = f"cap ${s.max_spend_usd:g}" if s.max_spend_usd is not None else "no scope cap"
        reqs.append(
            f"Eligible scope {s.scope_id} ({loc} | {s.platform}/{s.channel} | {s.audience} | {cap_txt})"
        )
    for s in ineligible:
        loc = f"{s.region}, {s.country}" if s.region else s.country
        reqs.append(f"Ineligible scope {s.scope_id} ({loc} | {s.channel}) must not be funded")
    if bundle.brief and bundle.brief.about:
        reqs.append(f"Brief target: {bundle.brief.about}")
    return reqs


def _check_question_budget_conflict(
    request: MarketingRequest,
) -> list[ConflictFlag]:
    """Detect explicit budget phrasing in question that conflicts with CSV budget_usd."""
    conflicts: list[ConflictFlag] = []
    for m in _BUDGET_CLAIM_RE.finditer(request.question):
        q_val = float(m.group(1))
        if abs(q_val - request.budget_usd) > 1e-6:
            conflicts.append(
                ConflictFlag(
                    field="budget_usd",
                    authoritative_value=request.budget_usd,
                    conflicting_value=q_val,
                    conflicting_source=request.case_id,
                    severity="warning",
                    detail=(
                        f"CSV budget_usd is {request.budget_usd}, while question mentions "
                        f"'{m.group(0)}' (${q_val})."
                    ),
                )
            )
    return conflicts


def _validate_fundable_term_coverage(
    econ_spec: EconomicFormulaSpec,
    bundle: CaseEvidenceBundle,
) -> tuple[list[str], list[str]]:
    """Verify every fundable (ad_id, scope_id) has required per-ad or fixed-block terms."""
    missing_terms: list[str] = []
    ambiguities: list[str] = []
    fundable_evals = [ev for ev in bundle.client_evaluations if ev.capacity.fundable]

    if econ_spec.formula_type in (
        "per_ad_direct_contribution",
        "projected_reservation_net_value",
    ):
        for ev in fundable_evals:
            term = _find_ad_term(
                econ_spec.per_ad_terms,
                ad_id=ev.ad.ad_id,
                scope_id=ev.scope.scope_id,
            )
            if term is None:
                key = f"per_ad_term({ev.ad.ad_id}, {ev.scope.scope_id})"
                missing_terms.append(key)
                ambiguities.append(
                    f"Missing signed contribution term for fundable option ({ev.ad.ad_id}, {ev.scope.scope_id})."
                )
            elif (
                econ_spec.formula_type == "projected_reservation_net_value"
                and term.reservation_price_usd is None
            ):
                key = f"reservation_price_usd({ev.ad.ad_id}, {ev.scope.scope_id})"
                missing_terms.append(key)
                ambiguities.append(
                    f"Missing reservation price for fundable option ({ev.ad.ad_id}, {ev.scope.scope_id})."
                )

    elif econ_spec.formula_type == "projected_fixed_block_outcomes":
        if econ_spec.fixed_block_projection is None:
            missing_terms.append("fixed_block_projection_spec")
            ambiguities.append("Missing fixed_block_projection specification.")
        else:
            for ev in fundable_evals:
                opt = _find_fixed_block_option(
                    econ_spec.fixed_block_projection.options,
                    ad_id=ev.ad.ad_id,
                    scope_id=ev.scope.scope_id,
                )
                if opt is None:
                    key = f"fixed_block_quote({ev.ad.ad_id}, {ev.scope.scope_id})"
                    missing_terms.append(key)
                    ambiguities.append(
                        f"Missing indivisible fixed-block quote for fundable option ({ev.ad.ad_id}, {ev.scope.scope_id})."
                    )

    return missing_terms, ambiguities


def _compute_decision_readiness(
    econ_spec: EconomicFormulaSpec,
    bundle: CaseEvidenceBundle,
) -> bool:
    """Return True if at least one fundable option has settled compliant evidence (or fixed bundle)."""
    if econ_spec.formula_type == "fixed_bundle_projected_outcomes":
        return econ_spec.fixed_bundle_plan is not None and len(econ_spec.fixed_bundle_plan.options) == 3

    return any(
        ev.capacity.fundable
        and ev.outcomes_status == "confirmed"
        and ev.secondary.meets_limit is True
        for ev in bundle.client_evaluations
    )


class RequestInterpreter:
    """Interprets marketing requests deterministically with optional LLM cross-checked overlay."""

    def __init__(
        self,
        data_engine: MarketingDataEngine,
        llm_client: BaseLLMClient | None = None,
    ) -> None:
        self.data_engine = data_engine
        self.llm_client = llm_client

    def interpret(
        self,
        request_or_case_id: str | MarketingRequest,
        include_sample: bool = True,
        use_llm: bool = False,
    ) -> InterpretedRequest:
        """Build and validate an InterpretedRequest for any MarketingRequest or case_id."""
        request = (
            request_or_case_id
            if isinstance(request_or_case_id, MarketingRequest)
            else self.data_engine.get_request_by_id(
                request_or_case_id,
                include_sample=include_sample,
            )
        )
        bundle = self.data_engine.build_case_bundle(request)

        econ_spec, test_quotes, econ_conflicts, econ_ambiguities = (
            build_economic_formula_spec(request, bundle)
        )
        min_confirmed_constraint = extract_min_confirmed_outcomes_constraint(request)
        budget_conflicts = _check_question_budget_conflict(request)
        cov_missing, cov_ambiguities = _validate_fundable_term_coverage(
            econ_spec,
            bundle,
        )

        all_conflicts = econ_conflicts + budget_conflicts
        unknown_values = list(dict.fromkeys(econ_spec.unknown_terms + cov_missing))
        assumptions = list(econ_spec.assumptions)
        inferred: list[str] = []
        ambiguities = list(dict.fromkeys(econ_ambiguities + cov_ambiguities))

        # Check if minimum confirmed outcomes phrase exists but failed regex extraction
        if "require at least" in request.question.lower() and min_confirmed_constraint is None:
            ambiguities.append(
                "Question contains 'require at least' constraint that could not be parsed."
            )
            unknown_values.append("min_confirmed_outcomes_constraint")

        explicit_facts = [
            FactEntry(field="case_id", value=request.case_id, source_id=request.case_id, provenance="explicit_csv"),
            FactEntry(field="campaign_id", value=request.campaign_id, source_id=request.case_id, provenance="explicit_csv"),
            FactEntry(field="primary_objective", value=request.objective, source_id=request.case_id, provenance="explicit_csv"),
            FactEntry(field="success_event", value=request.success_event, source_id=request.case_id, provenance="explicit_csv"),
            FactEntry(field="as_of", value=request.as_of, source_id=request.case_id, provenance="explicit_csv"),
            FactEntry(field="decision_deadline", value=request.decision_deadline, source_id=request.case_id, provenance="explicit_csv"),
            FactEntry(field="budget_usd", value=request.budget_usd, source_id=request.case_id, provenance="explicit_csv"),
            FactEntry(
                field="secondary_guardrail",
                value=f"{request.secondary_metric} {request.secondary_operator} {request.secondary_limit_pct}%",
                source_id=request.case_id,
                provenance="explicit_csv",
            ),
        ]
        if request.outcome_value_usd is not None:
            explicit_facts.append(
                FactEntry(
                    field="outcome_value_usd",
                    value=request.outcome_value_usd,
                    source_id=request.case_id,
                    provenance="explicit_csv",
                )
            )
        if request.incentive_cost_usd is not None:
            explicit_facts.append(
                FactEntry(
                    field="incentive_cost_usd",
                    value=request.incentive_cost_usd,
                    source_id=request.case_id,
                    provenance="explicit_csv",
                )
            )
        if bundle.brief:
            explicit_facts.append(
                FactEntry(
                    field="campaign_brief_title",
                    value=bundle.brief.title,
                    source_id=bundle.brief.campaign_id,
                    provenance="explicit_brief",
                )
            )
        for term in econ_spec.per_ad_terms:
            explicit_facts.append(
                FactEntry(
                    field=f"per_ad_contribution.{term.ad_id}",
                    value=term.contribution_per_outcome_usd,
                    source_id=term.source_id,
                    provenance=term.provenance,
                )
            )
        if econ_spec.fixed_block_projection is not None:
            for bopt in econ_spec.fixed_block_projection.options:
                explicit_facts.append(
                    FactEntry(
                        field=f"fixed_block_quote.{bopt.ad_id}.{bopt.scope_id}",
                        value=bopt.quoted_block_usd,
                        source_id=bopt.source_id,
                        provenance=bopt.provenance,
                    )
                )
        if econ_spec.fixed_bundle_plan is not None:
            for opt in econ_spec.fixed_bundle_plan.options:
                explicit_facts.append(
                    FactEntry(
                        field=f"fixed_bundle_option.{opt.option_name}",
                        value={
                            "fixed_price_usd": opt.fixed_price_usd,
                            "projected_qualifying_outcomes": opt.projected_qualifying_outcomes,
                            "projected_installs": opt.projected_installs,
                            "projected_uninstalls": opt.projected_uninstalls,
                        },
                        source_id=opt.source_id,
                        provenance=opt.provenance,
                    )
                )
        if min_confirmed_constraint is not None:
            explicit_facts.append(
                FactEntry(
                    field="min_confirmed_outcomes_constraint",
                    value=min_confirmed_constraint.min_confirmed_outcomes,
                    source_id=min_confirmed_constraint.source_id,
                    provenance=min_confirmed_constraint.provenance,
                )
            )

        for tq in test_quotes:
            explicit_facts.append(
                FactEntry(
                    field=f"test_quote.{tq.slot_label or tq.scope_id or tq.source_id}",
                    value={
                        "arm_cost_usd": tq.arm_cost_usd,
                        "fixed_total_cost_usd": tq.fixed_total_cost_usd,
                        "setup_fee_usd": tq.setup_fee_usd,
                        "slot_start_date": tq.slot_start_date,
                        "stated_result_deadline": tq.stated_result_deadline,
                    },
                    source_id=tq.source_id,
                    provenance=tq.provenance,
                )
            )

        creative_intent = _detect_creative_intent(request.question)
        exp_mode = _detect_experiment_mode(request.question, bundle)
        if test_quotes:
            if exp_mode == "none":
                exp_mode = "proposed_experiment"
            elif exp_mode == "completed_ab_test":
                exp_mode = "both"
        creative_ev = _detect_creative_evidence_types(request.question, bundle)
        scope_reqs = _build_scope_requirements(bundle)
        requested_decision = _summarize_requested_decision(request)
        mode = "deterministic"

        if use_llm:
            if self.llm_client is None:
                raise ValueError("use_llm=True requires an llm_client instance.")
            overlay = self._run_llm_overlay(request, bundle)
            mode = "hybrid_llm"
            requested_decision = overlay.requested_decision
            if overlay.market_audience_placement_requirements:
                scope_reqs.extend(
                    r for r in overlay.market_audience_placement_requirements if r not in scope_reqs
                )
            creative_intent = creative_intent or overlay.requests_creative_recommendations
            if overlay.relevant_experiment_mode != "none" and exp_mode == "none":
                exp_mode = overlay.relevant_experiment_mode
            for ce in overlay.requested_creative_evidence:
                if ce not in creative_ev:
                    creative_ev.append(ce)
            inferred.extend(overlay.inferred_interpretations)
            assumptions.extend(a for a in overlay.assumptions if a not in assumptions)
            unknown_values.extend(u for u in overlay.unknown_values if u not in unknown_values)
            ambiguities.extend(a for a in overlay.ambiguities if a not in ambiguities)

            if overlay.claimed_objective and overlay.claimed_objective != request.objective:
                all_conflicts.append(
                    ConflictFlag(
                        field="primary_objective",
                        authoritative_value=request.objective,
                        conflicting_value=overlay.claimed_objective,
                        conflicting_source="llm_interpretation",
                        severity="error",
                        detail=f"LLM claimed objective '{overlay.claimed_objective}' conflicts with CSV '{request.objective}'.",
                    )
                )
            if (
                overlay.claimed_budget_usd is not None
                and abs(overlay.claimed_budget_usd - request.budget_usd) > 1e-6
            ):
                all_conflicts.append(
                    ConflictFlag(
                        field="budget_usd",
                        authoritative_value=request.budget_usd,
                        conflicting_value=overlay.claimed_budget_usd,
                        conflicting_source="llm_interpretation",
                        severity="error",
                        detail=f"LLM claimed budget {overlay.claimed_budget_usd} conflicts with CSV {request.budget_usd}.",
                    )
                )
            if (
                overlay.claimed_secondary_operator
                and overlay.claimed_secondary_operator != request.secondary_operator
            ):
                all_conflicts.append(
                    ConflictFlag(
                        field="secondary_operator",
                        authoritative_value=request.secondary_operator,
                        conflicting_value=overlay.claimed_secondary_operator,
                        conflicting_source="llm_interpretation",
                        severity="error",
                        detail=f"LLM claimed operator '{overlay.claimed_secondary_operator}' conflicts with CSV '{request.secondary_operator}'.",
                    )
                )
            if (
                overlay.claimed_secondary_limit_pct is not None
                and abs(overlay.claimed_secondary_limit_pct - request.secondary_limit_pct) > 1e-6
            ):
                all_conflicts.append(
                    ConflictFlag(
                        field="secondary_limit_pct",
                        authoritative_value=request.secondary_limit_pct,
                        conflicting_value=overlay.claimed_secondary_limit_pct,
                        conflicting_source="llm_interpretation",
                        severity="error",
                        detail=(
                            f"LLM claimed limit {overlay.claimed_secondary_limit_pct}% conflicts with CSV "
                            f"{request.secondary_limit_pct}%."
                        ),
                    )
                )

        is_complete = (
            econ_spec.formula_type != "unresolved"
            and len(ambiguities) == 0
            and len(unknown_values) == 0
            and not any(c.severity == "error" for c in all_conflicts)
        )
        decision_ready = is_complete and _compute_decision_readiness(econ_spec, bundle)

        return InterpretedRequest(
            case_id=request.case_id,
            campaign_id=request.campaign_id,
            original_question=request.question,
            primary_objective=request.objective,  # type: ignore[arg-type]
            success_event=request.success_event,
            requested_decision=requested_decision,
            as_of=request.as_of,
            decision_deadline=request.decision_deadline,
            budget_usd=request.budget_usd,
            market_audience_placement_requirements=scope_reqs,
            secondary_metric=request.secondary_metric,
            secondary_operator=request.secondary_operator,  # type: ignore[arg-type]
            secondary_limit_pct=request.secondary_limit_pct,
            requests_creative_recommendations=creative_intent,
            relevant_experiment_mode=exp_mode,  # type: ignore[arg-type]
            requested_creative_evidence=creative_ev,  # type: ignore[arg-type]
            economic_formula=econ_spec,
            min_confirmed_outcomes_constraint=min_confirmed_constraint,
            test_quotes=test_quotes,
            explicit_facts=explicit_facts,
            inferred_interpretations=inferred,
            assumptions=assumptions,
            unknown_values=unknown_values,
            ambiguities=ambiguities,
            conflicts=all_conflicts,
            interpretation_mode=mode,  # type: ignore[arg-type]
            is_economic_formula_complete=is_complete,
            is_decision_ready=decision_ready,
        )

    def _run_llm_overlay(
        self,
        request: MarketingRequest,
        bundle: CaseEvidenceBundle,
    ) -> LLMInterpretationOverlay:
        """Ask the configured BaseLLMClient for a structured LLMInterpretationOverlay."""
        assert self.llm_client is not None
        schema = json.dumps(LLMInterpretationOverlay.model_json_schema(), indent=2)
        sys_msg = (
            "You interpret marketing requests into JSON matching LLMInterpretationOverlay. "
            "Never invent economic values. Flag unknown values or ambiguities explicitly."
        )
        usr_msg = (
            f"case_id: {request.case_id}\n"
            f"campaign_id: {request.campaign_id}\n"
            f"question: {request.question}\n"
            f"brief: {bundle.brief.about if bundle.brief else ''}\n"
            f"schema:\n{schema}"
        )
        resp = self.llm_client.generate(
            messages=[
                LLMMessage(role="system", content=sys_msg),
                LLMMessage(role="user", content=usr_msg),
            ],
            expect_json=True,
        )
        if not resp.text:
            raise MalformedResponseError("LLM returned empty interpretation overlay.")
        try:
            overlay = LLMInterpretationOverlay.model_validate_json(resp.text)
        except ValidationError as exc:
            raise MalformedResponseError(
                f"LLM overlay failed validation: {exc}"
            ) from exc
        if overlay.case_id != request.case_id:
            raise MalformedResponseError(
                f"LLM overlay case_id '{overlay.case_id}' != '{request.case_id}'."
            )
        return overlay
