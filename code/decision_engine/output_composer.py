"""Phase 2D.3 OutputComposer and independent OutputValidator matching dataset/output_json.md."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
from pathlib import Path
from typing import Any, Mapping, Sequence

from agent.interpretation_schemas import InterpretedRequest
from data_engine import MarketingDataEngine
from data_engine.models import AdScopeEvaluation, CaseEvidenceBundle

from .allocation import ValidatedDecisionResult
from .schemas import CandidateOptionEvidence, CreativeEvidenceSummary, IntegratedCaseDossier


REQUIRED_HEADERS: tuple[str, ...] = (
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale",
)

_ALLOWED_PRIMARY_STATUS = frozenset({"confirmed", "pending", "unavailable", "projected"})
_ALLOWED_SECONDARY_STATUS = frozenset({"confirmed", "pending", "unavailable", "partial_window"})
_ALLOWED_OPERATORS = frozenset({"<=", ">="})
_TWO_DP = Decimal("0.01")


def _compact_json(payload: Any) -> str:
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def _json_number(val: Decimal | float | int) -> int | float:
    dec = val if isinstance(val, Decimal) else Decimal(str(val))
    q = dec.quantize(_TWO_DP, rounding=ROUND_HALF_EVEN)
    if q == q.to_integral_value():
        return int(q)
    return float(q)


def _json_float(val: Decimal | float | int | None) -> float | int | None:
    if val is None:
        return None
    dec = val if isinstance(val, Decimal) else Decimal(str(val))
    q = dec.quantize(_TWO_DP, rounding=ROUND_HALF_EVEN)
    if q == q.to_integral_value() and isinstance(val, int) and not isinstance(val, bool):
        return int(q)
    return float(q)


def _build_decision_metrics(
    bundle: CaseEvidenceBundle,
    dossier: IntegratedCaseDossier,
) -> list[dict[str, Any]]:
    options_by_key: dict[tuple[str, str], CandidateOptionEvidence] = {
        (opt.ad_id, opt.scope_id): opt for opt in dossier.client_options
    }
    rows: list[dict[str, Any]] = []
    for ev in bundle.client_evaluations:
        opt = options_by_key.get((ev.ad.ad_id, ev.scope.scope_id))
        primary_status = ev.primary.status
        primary_value: float | int | None = _json_float(ev.primary.value)
        qualifying_outcomes: int | None = (
            int(ev.qualifying_outcomes)
            if (ev.outcomes_status == "confirmed" and ev.qualifying_outcomes is not None)
            else None
        )

        if opt is not None:
            if opt.primary_status == "projected":
                primary_status = "projected"
                primary_value = _json_float(opt.primary_value)
            elif (
                ev.outcomes_status == "confirmed"
                and opt.primary_status == "confirmed"
                and opt.primary_value is not None
            ):
                primary_status = "confirmed"
                primary_value = _json_float(opt.primary_value)
            elif opt.primary_status in ("pending", "unavailable"):
                primary_status = opt.primary_status
                primary_value = None

        if dossier.primary_objective == "max_confirmed_outcomes" and primary_status == "confirmed":
            if qualifying_outcomes is not None:
                primary_value = qualifying_outcomes

        if primary_status not in ("confirmed", "projected"):
            primary_value = None

        sec_status = ev.secondary.status
        sec_value = _json_float(ev.secondary.value) if sec_status in ("confirmed", "partial_window") else None
        sec_meets = ev.secondary.meets_limit if sec_status == "confirmed" else None

        secondary_obj: dict[str, Any] = {
            "name": ev.secondary.name,
            "unit": ev.secondary.unit,
            "value": sec_value,
            "status": sec_status,
            "limit": _json_float(ev.secondary.limit),
            "operator": ev.secondary.operator,
            "meets_limit": sec_meets,
        }
        if ev.secondary.numerator is not None:
            secondary_obj["numerator"] = int(ev.secondary.numerator)
        if ev.secondary.denominator is not None:
            secondary_obj["denominator"] = int(ev.secondary.denominator)

        rows.append(
            {
                "ad_variant_id": ev.ad.ad_id,
                "scope": {"scope_id": ev.scope.scope_id},
                "spend_usd": float(ev.spend_usd),
                "qualifying_outcomes": qualifying_outcomes,
                "primary": {
                    "name": ev.primary.name,
                    "unit": ev.primary.unit,
                    "value": primary_value,
                    "status": primary_status,
                },
                "secondary": secondary_obj,
            }
        )
    return rows


def _build_creative_recommendations(
    dossier: IntegratedCaseDossier,
    interpreted: InterpretedRequest,
    bundle: CaseEvidenceBundle,
) -> list[dict[str, Any]]:
    """Build grounded creative recommendations only when creative edits are requested."""
    if not interpreted.requests_creative_recommendations:
        return []

    recs: list[dict[str, Any]] = []
    seen_keys: set[tuple[str | None, str, str]] = set()

    def _add(
        ad_variant_id: str | None,
        element: str,
        proposed_change: str,
        reference: str,
        reason: str,
        source_id: str,
    ) -> None:
        key = (ad_variant_id, element, source_id)
        if key in seen_keys:
            return
        seen_keys.add(key)
        recs.append(
            {
                "ad_variant_id": ad_variant_id,
                "element": element,
                "proposed_change": proposed_change,
                "reference": reference,
                "reason": reason,
                "source_id": source_id,
            }
        )

    # 1. Grounded creative/slot compliance remediations from restrictions
    for opt in dossier.client_options:
        for r in opt.restrictions:
            if r.resolution_status in ("resolved_non_compliant", "unresolved_pending_evidence"):
                _add(
                    ad_variant_id=opt.ad_id,
                    element="compliance_or_slot_alignment",
                    proposed_change=f"Align {opt.ad_id} creative/copy with requirement: {r.source_reason}",
                    reference=f"Restriction check for {opt.ad_id} in {opt.scope_id}",
                    reason=r.explanation,
                    source_id=r.source_id,
                )

    # 2. Grounded video playback retention / CTA window recommendations
    for ad_id in sorted(dossier.creative_summaries.keys()):
        cs: CreativeEvidenceSummary = dossier.creative_summaries[ad_id]
        if cs.ad_source != "campaign":
            continue
        if cs.video_segment_hotspots:
            spots = sorted(
                cs.video_segment_hotspots,
                key=lambda s: (s.start_ms, s.end_ms, s.segment_report_id),
            )
            low_ret = [s for s in spots if s.retention_pct is not None]
            if low_ret:
                worst = min(low_ret, key=lambda s: s.retention_pct or Decimal("100"))
                _add(
                    ad_variant_id=ad_id,
                    element="video_segment_pacing",
                    proposed_change=(
                        f"Tighten or surface the core offer before {worst.start_ms}-{worst.end_ms}ms "
                        f"and test an earlier CTA cue in an isolated A/B variant."
                    ),
                    reference=(
                        f"Video segment {worst.start_ms}-{worst.end_ms}ms recorded "
                        f"{worst.retention_pct}% retention"
                        + (
                            f" and {worst.cta_click_rate_pct}% CTA click rate."
                            if worst.cta_click_rate_pct is not None
                            else "."
                        )
                    ),
                    reason=(
                        "Measured segment drop-off identifies a hypothesis for an isolated test; "
                        "creative traits alone do not prove causal lift without post-test confirmation."
                    ),
                    source_id=worst.segment_report_id,
                )

    # 3. Grounded CTA/copy/visual comparison against peer or A/B evidence
    for ab in dossier.ab_assessments:
        if ab.is_isolated and ab.pooling_valid and ab.tested_variable:
            _add(
                ad_variant_id=None,
                element="ab_tested_creative_element",
                proposed_change=f"Carry forward the isolated element tested in {ab.comparison_id}: {ab.tested_variable}.",
                reference=f"{ab.comparison_id} ({ab.assignment_validity})",
                reason=ab.finding_summary,
                source_id=ab.comparison_id,
            )
        elif not recs:
            _add(
                ad_variant_id=None,
                element="isolated_creative_test_design",
                proposed_change=(
                    "Test one creative change at a time (e.g., CTA label, opening hook, or localized copy) "
                    "while holding audience, placement, and budget fixed."
                ),
                reference=f"{ab.comparison_id} ({ab.assignment_validity})",
                reason=ab.finding_summary,
                source_id=ab.comparison_id,
            )

    if not recs and bundle.peer_evaluations:
        peer = bundle.peer_evaluations[0]
        _add(
            ad_variant_id=None,
            element="directional_peer_creative_reference",
            proposed_change=(
                f"Evaluate an isolated test adapting observable CTA/copy framing from peer benchmark {peer.ad.ad_id} "
                f"(CTA='{peer.ad.cta}') on a clean client arm."
            ),
            reference=(
                f"Peer benchmark {peer.ad.ad_id} in "
                f"{peer.scope.region or peer.scope.country} ({peer.scope.platform}/{peer.scope.channel}) "
                "(directional only, non-fundable)"
            ),
            reason="Peer creative performance is observational/non-causal and requires an isolated client test before scaling.",
            source_id=peer.ad.ad_id,
        )

    return recs


def _build_comparisons(result: ValidatedDecisionResult) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    dossier = result.dossier
    for ab in dossier.ab_assessments:
        rows.append(
            {
                "status": "analyzed",
                "comparison_id": ab.comparison_id,
                "arms": [arm.arm_id for arm in ab.arm_assessments],
                "varied": [ab.tested_variable],
                "held_fixed": list(ab.held_fixed_variables),
                "finding": ab.finding_summary,
            }
        )

    exp = result.experiment_plan or dossier.experiment_plan
    if exp is not None and exp.experiment_mode in ("proposed_experiment", "both"):
        base_rule = exp.decision_rule or (
            "Fund the treatment arm only after both test arms settle and pass primary and secondary checks."
        )
        if exp.slot_evaluations:
            for slot in exp.slot_evaluations:
                entry: dict[str, Any] = {
                    "status": "proposed",
                    "comparison_id": None,
                    "arms": list(exp.arms) or ["Control", "Treatment"],
                    "varied": list(exp.varied) or ["Single isolated creative factor"],
                    "held_fixed": list(exp.held_fixed),
                    "decision_rule": base_rule,
                    "estimated_cost_usd": _json_number(slot.estimated_cost_usd),
                }
                if slot.slot_label:
                    entry["slot_label"] = slot.slot_label
                if slot.available_for_test_usd is not None:
                    entry["available_for_test_usd"] = _json_number(slot.available_for_test_usd)
                if slot.fits_budget is not None:
                    entry["fits_budget"] = slot.fits_budget
                if slot.has_sufficient_audience is not None:
                    entry["has_sufficient_audience"] = slot.has_sufficient_audience
                if slot.fits_deadline is not None:
                    entry["fits_deadline"] = slot.fits_deadline
                rows.append(entry)
        else:
            rows.append(
                {
                    "status": "proposed",
                    "comparison_id": None,
                    "arms": list(exp.arms) or ["Control", "Treatment"],
                    "varied": list(exp.varied) or ["Single isolated creative factor"],
                    "held_fixed": list(exp.held_fixed),
                    "decision_rule": base_rule,
                }
            )
    return rows


def _build_evidence_refs(
    bundle: CaseEvidenceBundle,
    result: ValidatedDecisionResult,
) -> list[dict[str, str]]:
    refs: list[dict[str, str]] = []
    seen: set[str] = set()

    def _add(source_id: str | None, detail: str) -> None:
        if not source_id or source_id in seen:
            return
        seen.add(source_id)
        refs.append({"source_id": source_id, "detail": detail})

    req = bundle.request
    _add(
        req.case_id,
        f"Objective={req.objective} ({req.success_event}); budget=${req.budget_usd:g}; as_of={req.as_of}; deadline={req.decision_deadline}.",
    )

    if bundle.brief is not None:
        _add(
            bundle.brief.campaign_id,
            f"Campaign brief '{bundle.brief.title}' loaded from {bundle.brief.file_path.name}.",
        )

    seen_scopes: set[str] = set()
    for ev in bundle.client_evaluations:
        sc = ev.scope
        sc_loc = sc.region or sc.country
        if sc.scope_id not in seen_scopes:
            seen_scopes.add(sc.scope_id)
            elig_txt = "Eligible" if sc.eligible == 1 else "Ineligible"
            cap_txt = f"${sc.max_spend_usd:g}" if sc.max_spend_usd is not None else "uncapped"
            _add(
                sc.scope_id,
                f"{elig_txt} scope in {sc_loc} ({sc.platform}/{sc.channel}); scope spend cap {cap_txt}.",
            )
        if ev.ad_limit is not None:
            _add(
                ev.ad_limit.limit_id,
                f"Ad limit for ({ev.ad.ad_id}, {ev.scope.scope_id}) max_spend_usd={ev.ad_limit.max_spend_usd}: {ev.ad_limit.reason}",
            )
        for rep in ev.outcome_reports:
            if rep.stage == "outcome":
                status_txt = "pending" if rep.is_pending else f"{rep.count} {rep.event}"
                _add(
                    rep.report_id,
                    f"Outcome report for ({ev.ad.ad_id}, {sc_loc}): {status_txt} (reported_on={rep.reported_on}).",
                )
        for srep in ev.secondary_reports:
            s_txt = (
                f"pending (settles_on={srep.settles_on})"
                if srep.is_pending
                else f"{srep.numerator}/{srep.denominator} over {srep.window_days}d"
            )
            _add(srep.report_id, f"{srep.metric}: {s_txt}.")
        for deliv in ev.deliveries:
            _add(
                deliv.delivery_id,
                f"{deliv.ad_id} ran in {sc_loc} on {deliv.delivery_date} (${deliv.spend_usd:g} spend).",
            )
        for vseg in ev.video_segments:
            _add(
                vseg.segment_report_id,
                f"Video segment {vseg.segment_start_ms}-{vseg.segment_end_ms}ms: {vseg.playbacks_at_start}->{vseg.playbacks_at_end} playbacks.",
            )
        media_desc = f"{len(ev.ad.media_files)} media file(s)" if ev.ad.media_files else "text-only creative"
        _add(ev.ad.ad_id, f"{ev.ad.brand} ad copy, CTA ('{ev.ad.cta}'), and {media_desc}.")

    for r in result.dossier.restrictions:
        _add(r.source_id, f"Restriction ({r.restriction_type}/{r.resolution_status}): {r.explanation}")

    for ab in result.dossier.ab_assessments:
        _add(ab.comparison_id, ab.finding_summary)

    for sid in result.plan.evidence_refs:
        _add(sid, f"Referenced in validated decision plan for {result.case_id}.")

    return refs


def _build_rationale(result: ValidatedDecisionResult) -> str:
    plan = result.plan
    parts: list[str] = [plan.decision_explanation.strip()]
    if plan.status == "feasible_suboptimal":
        parts.append("Status: feasible_suboptimal within configured search bounds.")
    if plan.allocations:
        alloc_summary = ", ".join(
            f"{a.ad_variant_id}@{a.scope_id}=${a.allocation_usd}"
            for a in plan.allocations
        )
        parts.append(
            f"Allocations ({plan.outcome_quantity_kind}): {alloc_summary}; unallocated=${plan.unallocated_budget_usd}."
        )
    if plan.unresolved_uncertainties:
        parts.append("Notes: " + "; ".join(plan.unresolved_uncertainties[:3]))
    exp = result.experiment_plan
    if exp is not None and exp.notes:
        parts.append("Experiment notes: " + "; ".join(exp.notes[:2]))
    return " ".join(p for p in parts if p).replace("\r", " ").replace("\n", " ").strip()


@dataclass(frozen=True)
class OutputRow:
    """Exact 8-column representation of one output.csv row."""

    case_id: str
    allocations_json: str
    unallocated_budget_usd: str
    decision_metrics_json: str
    creative_recommendations_json: str
    comparisons_json: str
    evidence_refs_json: str
    rationale: str

    def as_csv_tuple(self) -> tuple[str, ...]:
        return (
            self.case_id,
            self.allocations_json,
            self.unallocated_budget_usd,
            self.decision_metrics_json,
            self.creative_recommendations_json,
            self.comparisons_json,
            self.evidence_refs_json,
            self.rationale,
        )


@dataclass
class OutputValidationReport:
    """Result of independent CSV + schema + business-rule verification."""

    valid: bool
    row_count: int = 0
    unique_case_count: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    stats: dict[str, int] = field(default_factory=dict)


class OutputComposer:
    """Converts accepted ValidatedDecisionResult objects into exact dataset/output_json.md rows."""

    def compose_row(
        self,
        result: ValidatedDecisionResult,
        bundle: CaseEvidenceBundle,
        interpreted: InterpretedRequest,
    ) -> OutputRow:
        if not result.accepted or not result.validation.valid:
            raise ValueError(
                f"Refusing to compose output row for unaccepted DecisionPlan ({result.case_id}): "
                f"{'; '.join(result.validation.errors)}"
            )

        allocations_payload = [
            {
                "ad_variant_id": item.ad_variant_id,
                "scope": {"scope_id": item.scope_id},
                "allocation_usd": _json_number(item.allocation_usd),
            }
            for item in result.plan.allocations
        ]
        metrics_payload = _build_decision_metrics(bundle, result.dossier)
        creative_payload = _build_creative_recommendations(result.dossier, interpreted, bundle)
        comparisons_payload = _build_comparisons(result)
        evidence_payload = _build_evidence_refs(bundle, result)

        unalloc_num = _json_number(result.plan.unallocated_budget_usd)
        rationale_str = _build_rationale(result)

        return OutputRow(
            case_id=result.case_id,
            allocations_json=_compact_json(allocations_payload),
            unallocated_budget_usd=str(unalloc_num),
            decision_metrics_json=_compact_json(metrics_payload),
            creative_recommendations_json=_compact_json(creative_payload),
            comparisons_json=_compact_json(comparisons_payload),
            evidence_refs_json=_compact_json(evidence_payload),
            rationale=rationale_str,
        )

    @staticmethod
    def write_csv(rows: Sequence[OutputRow], output_path: str | Path) -> Path:
        """Atomically write UTF-8 LF CSV with exact required header and RFC 4180 quoting."""
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = target.with_suffix(target.suffix + ".tmp")
        with tmp_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
            writer.writerow(REQUIRED_HEADERS)
            for row in rows:
                writer.writerow(row.as_csv_tuple())
        tmp_path.replace(target)
        return target


class OutputValidator:
    """Independent validator auditing CSV schema, numeric consistency, and decision rules."""

    def __init__(self, data_engine: MarketingDataEngine | None = None) -> None:
        self.data_engine = data_engine

    def validate_csv_file(
        self,
        csv_path: str | Path,
        expected_case_ids: Sequence[str] | None = None,
        results_by_case_id: Mapping[str, ValidatedDecisionResult] | None = None,
        strict_full_500: bool = True,
    ) -> OutputValidationReport:
        path = Path(csv_path)
        errors: list[str] = []
        warnings: list[str] = []
        if not path.is_file():
            return OutputValidationReport(valid=False, errors=[f"Output CSV not found: {path}"])

        raw_bytes = path.read_bytes()
        if b"\r\n" in raw_bytes:
            errors.append("CSV must use LF line endings only, found CRLF.")

        try:
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            return OutputValidationReport(valid=False, errors=[f"CSV is not valid UTF-8: {exc}"])

        lines = list(csv.reader(text.splitlines()))
        if not lines:
            return OutputValidationReport(valid=False, errors=["CSV file is empty."])

        header = tuple(lines[0])
        if header != REQUIRED_HEADERS:
            errors.append(f"Header mismatch: expected {REQUIRED_HEADERS}, got {header}")

        data_rows = lines[1:]
        if strict_full_500 and len(data_rows) != 500:
            errors.append(f"Expected exactly 500 data rows, got {len(data_rows)}")

        reqs_by_id: dict[str, Any] = {}
        if self.data_engine is not None:
            all_reqs = (
                self.data_engine.load_scored_requests()
                + self.data_engine.load_sample_requests()
            )
            reqs_by_id = {r.case_id: r for r in all_reqs}

        seen_ids: list[str] = []
        seen_set: set[str] = set()
        funded_count = 0
        unfunded_count = 0
        evidence_blocked_count = 0
        infeasible_other_count = 0

        for idx, cols in enumerate(data_rows, start=2):
            if len(cols) != len(REQUIRED_HEADERS):
                errors.append(f"Row {idx}: expected {len(REQUIRED_HEADERS)} columns, got {len(cols)}")
                continue

            cid, alloc_s, unalloc_s, metrics_s, creative_s, comp_s, refs_s, rationale_s = cols
            if not cid:
                errors.append(f"Row {idx}: blank case_id")
                continue
            if cid in seen_set:
                errors.append(f"Row {idx}: duplicate case_id '{cid}'")
            seen_set.add(cid)
            seen_ids.append(cid)

            if not rationale_s.strip():
                errors.append(f"{cid}: blank rationale")

            try:
                unalloc_dec = Decimal(unalloc_s)
            except (InvalidOperation, ValueError):
                errors.append(f"{cid}: invalid unallocated_budget_usd '{unalloc_s}'")
                continue
            if unalloc_dec < Decimal("0"):
                errors.append(f"{cid}: negative unallocated_budget_usd {unalloc_dec}")

            # Parse 5 JSON columns
            try:
                allocs = json.loads(alloc_s)
                metrics = json.loads(metrics_s)
                creative_recs = json.loads(creative_s)
                comparisons = json.loads(comp_s)
                evidence_refs = json.loads(refs_s)
            except json.JSONDecodeError as exc:
                errors.append(f"{cid}: invalid JSON payload ({exc})")
                continue

            for col_name, obj in (
                ("allocations_json", allocs),
                ("decision_metrics_json", metrics),
                ("creative_recommendations_json", creative_recs),
                ("comparisons_json", comparisons),
                ("evidence_refs_json", evidence_refs),
            ):
                if not isinstance(obj, list):
                    errors.append(f"{cid}: {col_name} must be a JSON array")

            if not isinstance(allocs, list):
                continue

            if allocs:
                funded_count += 1
            else:
                unfunded_count += 1

            alloc_sum = Decimal("0")
            alloc_pairs: set[tuple[str, str]] = set()
            for item in allocs:
                if not isinstance(item, dict):
                    errors.append(f"{cid}: allocation entry must be object")
                    continue
                ad_id = item.get("ad_variant_id")
                sc_obj = item.get("scope")
                amt = item.get("allocation_usd")
                if not ad_id or not isinstance(sc_obj, dict) or not sc_obj.get("scope_id"):
                    errors.append(f"{cid}: allocation item missing ad_variant_id or scope.scope_id")
                    continue
                sc_id = sc_obj["scope_id"]
                if (ad_id, sc_id) in alloc_pairs:
                    errors.append(f"{cid}: duplicate allocation for ({ad_id}, {sc_id})")
                alloc_pairs.add((ad_id, sc_id))
                if not isinstance(amt, (int, float)) or isinstance(amt, bool) or amt <= 0:
                    errors.append(f"{cid}: invalid positive allocation_usd {amt}")
                    continue
                alloc_sum += Decimal(str(amt))

            req = reqs_by_id.get(cid)
            if req is not None:
                budget_dec = Decimal(str(req.budget_usd))
                if abs((alloc_sum + unalloc_dec) - budget_dec) > Decimal("0.02"):
                    errors.append(
                        f"{cid}: alloc_sum ({alloc_sum}) + unallocated ({unalloc_dec}) != budget ({budget_dec})"
                    )

            # Validate decision_metrics_json structure and pending/projected fidelity
            if isinstance(metrics, list):
                for m in metrics:
                    if not isinstance(m, dict):
                        errors.append(f"{cid}: decision_metrics entry must be object")
                        continue
                    prim = m.get("primary") or {}
                    sec = m.get("secondary") or {}
                    pstat = prim.get("status")
                    sstat = sec.get("status")
                    if pstat not in _ALLOWED_PRIMARY_STATUS:
                        errors.append(f"{cid}: invalid primary status '{pstat}'")
                    if pstat in ("pending", "unavailable") and prim.get("value") is not None:
                        errors.append(f"{cid}: primary {pstat} must have null value, got {prim.get('value')}")
                    if sstat not in _ALLOWED_SECONDARY_STATUS:
                        errors.append(f"{cid}: invalid secondary status '{sstat}'")
                    if sstat != "confirmed" and sec.get("meets_limit") is not None:
                        errors.append(f"{cid}: non-confirmed secondary ({sstat}) must have meets_limit=null")
                    if sec.get("operator") not in _ALLOWED_OPERATORS:
                        errors.append(f"{cid}: invalid secondary operator '{sec.get('operator')}'")

            # Validate comparisons_json proposed fits_deadline integrity
            if isinstance(comparisons, list):
                for cmp in comparisons:
                    if isinstance(cmp, dict) and cmp.get("status") == "proposed":
                        if "decision_rule" not in cmp or not cmp.get("decision_rule"):
                            errors.append(f"{cid}: proposed comparison missing decision_rule")

            # Cross-check against accepted ValidatedDecisionResult if supplied
            if results_by_case_id is not None:
                res = results_by_case_id.get(cid)
                if res is None:
                    errors.append(f"{cid}: missing ValidatedDecisionResult")
                else:
                    if not res.accepted or not res.validation.valid:
                        errors.append(f"{cid}: ValidatedDecisionResult not accepted by independent validator")
                    res_pairs = {
                        (a.ad_variant_id, a.scope_id): _json_number(a.allocation_usd)
                        for a in res.plan.allocations
                    }
                    csv_pairs = {
                        (a["ad_variant_id"], a["scope"]["scope_id"]): a["allocation_usd"]
                        for a in allocs
                        if isinstance(a, dict) and isinstance(a.get("scope"), dict)
                    }
                    if res_pairs != csv_pairs:
                        errors.append(f"{cid}: CSV allocations {csv_pairs} != validated plan {res_pairs}")
                    has_pending_creative = any(
                        r.resolution_status == "unresolved_pending_evidence"
                        for r in res.dossier.restrictions
                    )
                    if not allocs:
                        if has_pending_creative:
                            evidence_blocked_count += 1
                        else:
                            infeasible_other_count += 1
                    # Ensure no unresolved hard/creative restriction was funded
                    opt_map = {(o.ad_id, o.scope_id): o for o in res.dossier.client_options}
                    for ad_id, sc_id in alloc_pairs:
                        opt = opt_map.get((ad_id, sc_id))
                        if opt is None:
                            errors.append(f"{cid}: funded ({ad_id}, {sc_id}) not in client_options")
                        elif not opt.fundable_after_restrictions:
                            errors.append(f"{cid}: funded blocked candidate ({ad_id}, {sc_id})")
                        elif opt.ad_source == "peer" or not opt.scope_eligible or not opt.scope_owned_by_case:
                            errors.append(f"{cid}: funded ineligible/peer candidate ({ad_id}, {sc_id})")

        if expected_case_ids is not None:
            exp_list = list(expected_case_ids)
            if set(seen_ids) != set(exp_list):
                missing = sorted(set(exp_list) - set(seen_ids))
                extra = sorted(set(seen_ids) - set(exp_list))
                if missing:
                    errors.append(f"Missing expected case_ids ({len(missing)}): {missing[:10]}")
                if extra:
                    errors.append(f"Unexpected extra case_ids ({len(extra)}): {extra[:10]}")
            elif seen_ids != exp_list:
                warnings.append("CSV case_id ordering differs from expected_case_ids ordering.")

        return OutputValidationReport(
            valid=(len(errors) == 0),
            row_count=len(data_rows),
            unique_case_count=len(seen_set),
            errors=errors,
            warnings=warnings,
            stats={
                "funded_cases": funded_count,
                "unfunded_cases": unfunded_count,
                "evidence_blocked_unfunded": evidence_blocked_count,
                "infeasible_other_unfunded": infeasible_other_count,
            },
        )
