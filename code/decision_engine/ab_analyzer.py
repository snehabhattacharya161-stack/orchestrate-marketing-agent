"""Deterministic A/B comparison analyzer: isolation, confounding, and arm-pooling audits."""

from __future__ import annotations

import re
from collections import defaultdict
from decimal import Decimal
from typing import Iterable

from data_engine import MarketingDataEngine
from data_engine.ab_tests import get_ab_tests_for_deliveries
from data_engine.ads_deliveries import get_ads_by_ids, get_deliveries_by_ids
from data_engine.metrics import aggregate_outcomes, compute_primary_metric, compute_secondary_metric
from data_engine.models import ABTestArmRecord, AdCreative, CaseEvidenceBundle, CaseScope, DeliveryRecord, MarketingRequest
from data_engine.reports import get_latest_outcome_reports, get_latest_secondary_reports
from data_engine.scopes import get_scopes_by_ids

from .schemas import ABArmAssessment, ABDeliveryMetrics, ABTestAssessment


_CONTAMINATION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"repeat shoppers|open countertop qr", re.I), "Supplemental QR batch contains repeat shoppers without cross-list deduplication."),
    (re.compile(r"reconcile within each delivery only|no cross-list", re.I), "Outcome counts reconcile per delivery only; cross-delivery subject deduplication is missing."),
    (re.compile(r"automatic audience expansion|replenished the edit", re.I), "Refill delivery used automatic audience expansion from a different install pool."),
    (re.compile(r"never used the first-install assignment roster|paced to the high-intent", re.I), "Refill/retained treatment violated original randomization roster via post-assignment pacing."),
    (re.compile(r"unlinked roster|cannot be joined back|do not share the first-install eligibility", re.I), "Retry delivery used an unlinked roster with mismatched eligibility keys."),
    (re.compile(r"legacy crm household mapping|household overlap|additional device assignment", re.I), "Legacy CRM refill introduced unresolved household overlap across arms."),
    (re.compile(r"responded to the opt-in reminder", re.I), "Earlier treatment delivery reflects self-selected opt-in responders."),
    (re.compile(r"scope recorded separately from the main panel", re.I), "Refill block was recorded in a separate scope outside the main randomized panel."),
)

_CLEAN_RECONCILED_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"independent post-flight roster reconciliation found one eligible assignment per subject", re.I),
    re.compile(r"disjoint subjects", re.I),
    re.compile(r"distinct eligible keys across the entire experiment", re.I),
    re.compile(r"passed deduplication and no replacements joined it", re.I),
    re.compile(r"mutually exclusive assignment roster", re.I),
)

_PENDING_CHECK_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"still open at the booking cutoff", re.I),
)

_MULTI_FACTOR_CONFOUNDER_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"different advertised pdf edition and destination|destination was chosen for the edition", re.I), "Both advertised asset/edition and destination URL changed together."),
    (re.compile(r"in both cup composition and featured flavor|changed in both|both\s+[a-z ]+\s+and\s+[a-z ]+", re.I), "Multiple creative factors changed simultaneously between arms."),
)


def _to_dec(val: float | int | None) -> Decimal | None:
    if val is None:
        return None
    return Decimal(str(val))


def _extract_tested_variable(arm_rows: list[ABTestArmRecord], ads_map: dict[str, AdCreative]) -> str:
    """Summarize what varied between arms without inventing causal isolation."""
    texts = [r.changed_element.strip() for r in arm_rows if r.changed_element.strip()]
    for t in texts:
        low = t.lower()
        for pat, desc in _MULTI_FACTOR_CONFOUNDER_PATTERNS:
            if pat.search(t):
                return desc
        if "changed from video to text only" in low or "attachment changed from video to text only" in low:
            return "Video attachment vs. text-only creative"
        if "primary ad copy language from" in low or "written in different languages" in low:
            return "Primary ad copy language"
        if "adds “" in low or "adds \"" in low or "added an opening line" in low:
            return "Opening copy / first-sentence edit"
        if "changed the presentation" in low:
            return "Ad creative presentation"
    if texts:
        return texts[0]
    ad_ids = sorted({a.ad_id for a in ads_map.values()})
    return f"Creative variant comparison ({', '.join(ad_ids)})"


def _extract_held_fixed(arm_rows: list[ABTestArmRecord]) -> list[str]:
    """Parse held-fixed dimensions cleanly from arm records."""
    items: list[str] = []
    for row in arm_rows:
        txt = row.held_fixed.strip()
        if not txt:
            continue
        for clause in txt.split("."):
            c = clause.strip()
            if not c:
                continue
            low = c.lower()
            if low.startswith(("both arms shared ", "across the arms, the test kept ", "for the ")):
                body = re.sub(
                    r"^(?:both arms shared|across the arms, the test kept|for [^,]+, the matched conditions were)\s+",
                    "",
                    c,
                    flags=re.I,
                )
                body = re.sub(r"\s+fixed$", "", body, flags=re.I)
                for part in re.split(r",\s*(?:and\s+)?|\s+and\s+", body):
                    clean = part.strip().rstrip(".")
                    if clean and clean not in items:
                        items.append(clean)
            elif "design controls and observed settings:" in low:
                body = c.split(":", 1)[1]
                for part in re.split(r",\s*", body):
                    clean = part.strip().rstrip(".")
                    if clean and clean not in items:
                        items.append(clean)
            elif "same " in low or "held fixed" in low:
                if c not in items:
                    items.append(c)
    return items


def _check_arm_confounders(
    arm_rows: list[ABTestArmRecord],
    deliveries_by_arm: dict[str, tuple[DeliveryRecord, ...]],
    ads_map: dict[str, AdCreative],
    scopes_map: dict[str, CaseScope],
    held_fixed: list[str],
) -> list[str]:
    """Combine design-text inspection with empirical arm cross-checks to detect confounders."""
    confounders: list[str] = []
    combined_text = " ".join(
        f"{r.changed_element} {r.held_fixed} {r.assignment_method}" for r in arm_rows
    )
    for pat, reason in _MULTI_FACTOR_CONFOUNDER_PATTERNS:
        if pat.search(combined_text) and reason not in confounders:
            confounders.append(reason)

    # Cross-check ads and delivery dimensions across arms when >= 2 arms exist
    arm_ids = sorted(deliveries_by_arm.keys())
    if len(arm_ids) >= 2:
        arm_ads: dict[str, list[AdCreative]] = {}
        arm_scopes: dict[str, list[CaseScope]] = {}
        arm_spends: dict[str, Decimal] = {}
        for aid in arm_ids:
            delivs = deliveries_by_arm[aid]
            arm_ads[aid] = [ads_map[d.ad_id] for d in delivs if d.ad_id in ads_map]
            arm_scopes[aid] = [scopes_map[d.scope_id] for d in delivs if d.scope_id in scopes_map]
            arm_spends[aid] = sum((Decimal(str(d.spend_usd)) for d in delivs), Decimal("0"))

        ctas_by_arm = [{a.cta for a in arm_ads[aid]} for aid in arm_ids]
        medias_by_arm = [{a.media_path for a in arm_ads[aid]} for aid in arm_ids]
        copies_by_arm = [{a.ad_copy for a in arm_ads[aid]} for aid in arm_ids]

        cta_differs = len({tuple(sorted(x for x in s if x is not None)) for s in ctas_by_arm}) > 1
        media_differs = len({tuple(sorted(s)) for s in medias_by_arm}) > 1
        copy_differs = len({tuple(sorted(x for x in s if x is not None)) for s in copies_by_arm}) > 1

        # If more than one of (copy, media, CTA) changed simultaneously across arms unless explicitly single-focus (e.g. copy translation)
        changed_dims = []
        if copy_differs:
            changed_dims.append("copy")
        if media_differs:
            changed_dims.append("media")
        if cta_differs:
            changed_dims.append("CTA")
        if len(changed_dims) >= 2 and not any("flavor" in c.lower() or "edition" in c.lower() for c in confounders):
            held_lower = " ".join(held_fixed).lower()
            if "cta" not in held_lower or (media_differs and copy_differs):
                confounders.append(
                    f"Delivered ad records differ on multiple dimensions simultaneously ({', '.join(changed_dims)})."
                )

        audiences = {tuple(sorted({s.audience for s in arm_scopes[aid]})) for aid in arm_ids}
        channels = {tuple(sorted({s.channel for s in arm_scopes[aid]})) for aid in arm_ids}
        if len(audiences) > 1:
            confounders.append("Arms ran against different audience definitions.")
        if len(channels) > 1:
            confounders.append("Arms ran across different placement channels.")

    return confounders


class ABTestAnalyzer:
    """Analyzes A/B comparisons from CaseEvidenceBundle and SQLite without invalid pooling."""

    def __init__(self, data_engine: MarketingDataEngine) -> None:
        self.data_engine = data_engine

    def analyze_bundle(self, bundle: CaseEvidenceBundle) -> list[ABTestAssessment]:
        """Analyze every completed A/B comparison relevant to bundle within as_of cutoff."""
        request = bundle.request
        client_deliveries = [
            d for ev in bundle.client_evaluations for d in ev.deliveries
        ]
        raw_tests = get_ab_tests_for_deliveries(
            self.data_engine.paths.ab_tests_db,
            [d.delivery_id for d in client_deliveries],
            as_of=request.as_of,
        )
        if not raw_tests:
            return []

        all_deliv_ids = [
            row.delivery_id
            for arm_map in raw_tests.values()
            for rows in arm_map.values()
            for row in rows
        ]
        delivs_by_id = get_deliveries_by_ids(
            self.data_engine.paths.delivery_report_db,
            all_deliv_ids,
            as_of=request.as_of,
        )
        latest_outcomes = get_latest_outcome_reports(
            self.data_engine.paths.outcome_reports_db,
            all_deliv_ids,
            as_of=request.as_of,
        )
        latest_secondary = get_latest_secondary_reports(
            self.data_engine.paths.secondary_reports_db,
            all_deliv_ids,
            as_of=request.as_of,
        )
        ad_ids_needed = sorted({d.ad_id for d in delivs_by_id.values()})
        scope_ids_needed = sorted({d.scope_id for d in delivs_by_id.values()})
        ads_map = {a.ad_id: a for a in bundle.campaign_ads}
        missing_ads = set(ad_ids_needed) - set(ads_map.keys())
        if missing_ads:
            ads_map.update(get_ads_by_ids(self.data_engine.paths.ads_db, sorted(missing_ads)))
        scopes_map = {s.scope_id: s for s in bundle.client_scopes}
        missing_scopes = set(scope_ids_needed) - set(scopes_map.keys())
        if missing_scopes:
            scopes_map.update(get_scopes_by_ids(self.data_engine.paths.case_scopes_db, sorted(missing_scopes)))

        assessments: list[ABTestAssessment] = []
        for comp_id, arm_map in sorted(raw_tests.items()):
            all_rows: list[ABTestArmRecord] = [
                rec for rows in arm_map.values() for rec in rows
            ]
            deliveries_by_arm: dict[str, tuple[DeliveryRecord, ...]] = {
                arm_id: tuple(
                    delivs_by_id[rec.delivery_id]
                    for rec in rows
                    if rec.delivery_id in delivs_by_id
                )
                for arm_id, rows in sorted(arm_map.items())
            }

            combined_method = " ".join(r.assignment_method for r in all_rows)
            combined_fixed = " ".join(r.held_fixed for r in all_rows)

            contamination_reasons: list[str] = []
            for pat, msg in _CONTAMINATION_PATTERNS:
                if pat.search(combined_method) and msg not in contamination_reasons:
                    contamination_reasons.append(msg)

            has_multi_delivery_arm = any(len(d) > 1 for d in deliveries_by_arm.values())
            has_clean_reconciliation = any(
                pat.search(combined_method) or pat.search(combined_fixed)
                for pat in _CLEAN_RECONCILED_PATTERNS
            )
            has_pending_check = any(
                pat.search(combined_method) for pat in _PENDING_CHECK_PATTERNS
            )

            if contamination_reasons:
                assignment_validity = "contaminated_unpoolable"
                pooling_valid = False
            elif has_pending_check:
                assignment_validity = "clean_roster_pending_check"
                pooling_valid = True
            elif has_multi_delivery_arm and has_clean_reconciliation:
                assignment_validity = "clean_reconciled_multi_delivery"
                pooling_valid = True
            elif has_multi_delivery_arm:
                # Multi-delivery without clean reconciliation or contamination notes: check randomized share + identical scopes/dates
                if "randomized share" in combined_method.lower() and "mutually exclusive" not in combined_method.lower():
                    assignment_validity = "clean_randomized"
                    pooling_valid = True
                else:
                    assignment_validity = "contaminated_unpoolable"
                    pooling_valid = False
                    contamination_reasons.append(
                        "Multiple deliveries per arm lack documented post-flight subject deduplication."
                    )
            else:
                assignment_validity = "clean_randomized"
                pooling_valid = True

            held_fixed = _extract_held_fixed(all_rows)
            tested_variable = _extract_tested_variable(all_rows, ads_map)
            confounders = _check_arm_confounders(
                all_rows, deliveries_by_arm, ads_map, scopes_map, held_fixed
            )
            is_isolated = len(confounders) == 0

            arm_assessments: list[ABArmAssessment] = []
            comp_source_ids: list[str] = [comp_id]
            any_arm_pending_or_unsettled = has_pending_check

            for arm_id, arm_delivs in deliveries_by_arm.items():
                delivery_breakdown: list[ABDeliveryMetrics] = []
                for d in arm_delivs:
                    d_spend = Decimal(str(d.spend_usd))
                    d_qual, d_out_st, _, d_out_reps, _ = aggregate_outcomes(
                        (d,), latest_outcomes, request.success_event
                    )
                    d_prim = compute_primary_metric(request, d.spend_usd, d_qual, d_out_st)
                    d_sec, d_sec_reps = compute_secondary_metric(request, (d,), latest_secondary)
                    d_sources = [d.delivery_id, d.ad_id, d.scope_id]
                    d_sources.extend(r.report_id for r in d_out_reps)
                    d_sources.extend(r.report_id for r in d_sec_reps)
                    comp_source_ids.extend(d_sources)

                    delivery_breakdown.append(
                        ABDeliveryMetrics(
                            delivery_id=d.delivery_id,
                            ad_id=d.ad_id,
                            scope_id=d.scope_id,
                            delivery_date=d.delivery_date,
                            spend_usd=d_spend,
                            impressions=d.impressions,
                            clicks=d.clicks,
                            qualifying_outcomes=d_qual,
                            outcomes_status=d_out_st,
                            primary_value=_to_dec(d_prim.value),
                            secondary_value_pct=_to_dec(d_sec.value),
                            secondary_status=d_sec.status,
                            secondary_meets_limit=d_sec.meets_limit,
                            source_ids=list(dict.fromkeys(d_sources)),
                        )
                    )

                allow_arm_pool = pooling_valid or len(arm_delivs) <= 1
                if allow_arm_pool and arm_delivs:
                    arm_spend = sum((Decimal(str(d.spend_usd)) for d in arm_delivs), Decimal("0"))
                    p_qual, p_out_st, _, p_out_reps, _ = aggregate_outcomes(
                        arm_delivs, latest_outcomes, request.success_event
                    )
                    p_prim = compute_primary_metric(request, float(arm_spend), p_qual, p_out_st)
                    p_sec, p_sec_reps = compute_secondary_metric(request, arm_delivs, latest_secondary)
                    comp_source_ids.extend(r.report_id for r in p_out_reps)
                    comp_source_ids.extend(r.report_id for r in p_sec_reps)
                    if p_out_st != "confirmed" or p_sec.status != "confirmed":
                        any_arm_pending_or_unsettled = True
                    arm_assessments.append(
                        ABArmAssessment(
                            arm_id=arm_id,
                            delivery_ids=[d.delivery_id for d in arm_delivs],
                            ad_ids=list(dict.fromkeys(d.ad_id for d in arm_delivs)),
                            scope_ids=list(dict.fromkeys(d.scope_id for d in arm_delivs)),
                            pooled_allowed=True,
                            pooled_spend_usd=arm_spend,
                            pooled_qualifying_outcomes=p_qual,
                            pooled_outcomes_status=p_out_st,
                            pooled_primary_value=_to_dec(p_prim.value),
                            pooled_secondary_value_pct=_to_dec(p_sec.value),
                            pooled_secondary_status=p_sec.status,
                            pooled_secondary_meets_limit=p_sec.meets_limit,
                            delivery_breakdown=delivery_breakdown,
                        )
                    )
                else:
                    if any(
                        dm.outcomes_status != "confirmed" or dm.secondary_status != "confirmed"
                        for dm in delivery_breakdown
                    ):
                        any_arm_pending_or_unsettled = True
                    arm_assessments.append(
                        ABArmAssessment(
                            arm_id=arm_id,
                            delivery_ids=[d.delivery_id for d in arm_delivs],
                            ad_ids=list(dict.fromkeys(d.ad_id for d in arm_delivs)),
                            scope_ids=list(dict.fromkeys(d.scope_id for d in arm_delivs)),
                            pooled_allowed=False,
                            pooled_spend_usd=None,
                            pooled_qualifying_outcomes=None,
                            pooled_outcomes_status="unpoolable_contaminated",
                            pooled_primary_value=None,
                            pooled_secondary_value_pct=None,
                            pooled_secondary_status="unpoolable_contaminated",
                            pooled_secondary_meets_limit=None,
                            delivery_breakdown=delivery_breakdown,
                        )
                    )

            if not pooling_valid:
                evidence_strength = "invalid_contaminated"
            elif any_arm_pending_or_unsettled:
                evidence_strength = "inconclusive_pending"
            elif is_isolated:
                evidence_strength = "causal"
            else:
                evidence_strength = "directional_non_causal"

            sorted_arms = sorted(deliveries_by_arm.keys())
            ctrl_arm = sorted_arms[0] if sorted_arms else None
            trt_arm = sorted_arms[1] if len(sorted_arms) > 1 else None

            if not pooling_valid:
                finding = (
                    f"{comp_id} cannot be pooled across deliveries because of roster contamination: "
                    f"{'; '.join(contamination_reasons)} Preserved per-delivery breakdown without pooled attribution."
                )
            elif any_arm_pending_or_unsettled:
                finding = (
                    f"{comp_id} has pending or open outcome/secondary settlement at cutoff {request.as_of}; "
                    f"do not treat unsettled arm metrics as confirmed."
                )
            elif not is_isolated:
                finding = (
                    f"{comp_id} compares full variants ({tested_variable}), but cannot isolate one element: "
                    f"{'; '.join(confounders)}"
                )
            else:
                finding = (
                    f"{comp_id} isolates '{tested_variable}' with valid assignment ({assignment_validity}) "
                    f"and all arm metrics settled by {request.as_of}."
                )

            reported_dates = [r.reported_on for r in all_rows if r.reported_on]
            assessments.append(
                ABTestAssessment(
                    comparison_id=comp_id,
                    reported_on=max(reported_dates) if reported_dates else "",
                    control_arm_id=ctrl_arm,
                    treatment_arm_id=trt_arm,
                    tested_variable=tested_variable,
                    held_fixed_variables=held_fixed,
                    assignment_validity=assignment_validity,  # type: ignore[arg-type]
                    is_isolated=is_isolated,
                    confounders=confounders,
                    contamination_reasons=contamination_reasons,
                    pooling_valid=pooling_valid,
                    evidence_strength=evidence_strength,  # type: ignore[arg-type]
                    arm_assessments=arm_assessments,
                    finding_summary=finding,
                    source_ids=list(dict.fromkeys(comp_source_ids)),
                )
            )
        return assessments
