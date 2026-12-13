"""Deterministic economic prose extraction and Decimal-exact formula evaluation (no eval/exec)."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, ROUND_FLOOR, ROUND_HALF_EVEN
from typing import Iterable

from data_engine.models import CaseEvidenceBundle, MarketingRequest
from data_engine.temporal import is_on_or_before

from .interpretation_schemas import (
    ConflictFlag,
    EconomicEvaluationResult,
    EconomicFormulaSpec,
    FixedBlockOptionSpec,
    FixedBlockProjectionSpec,
    FixedBundleLegSpec,
    FixedBundleOptionSpec,
    FixedBundlePlanSpec,
    MinConfirmedOutcomesConstraint,
    PerAdContributionTerm,
    TestQuoteSpec,
)


_TWO_DP = Decimal("0.01")

_EFFECTIVE_DATE_RE = re.compile(
    r"(?:published and )?effective on (\d{4}-\d{2}-\d{2})",
    re.IGNORECASE,
)
_INLINE_AD_CONTRIB_RE = re.compile(
    r"\$(\d+(?:\.\d+)?)\s+(?:per\s+qualifying\s+(?:unit|order|outcome)\s+)?for\s+(ad_\d+)",
    re.IGNORECASE,
)
_LIMIT_BOOKING_CONTRIB_RE = re.compile(
    r"Signed account finance terms for this full \$(\d+(?:\.\d+)?)\s+booking\.\s*"
    r"Contribution is \$(\d+(?:\.\d+)?)\s+per qualifying (?:order|unit|outcome)"
    r"([^.]*)\.",
    re.IGNORECASE,
)
_INDIVISIBLE_BLOCK_RE = re.compile(
    r"Signed indivisible booking for the next flight:\s*\$(\d+(?:\.\d+)?)\s+total",
    re.IGNORECASE,
)
_STANDALONE_BUNDLE_OPT_RE = re.compile(
    r"([A-Za-z][A-Za-z0-9 -]+?):\s*spend \$(\d+(?:\.\d+)?)\s+on\s+(ad_\d+)\s+in\s+([A-Za-z ]+?)\s+"
    r"for\s+(\d+)\s+qualifying\s+orders\s+from\s+(\d+)\s+installs\s+with\s+(\d+)\s+expected\s+uninstalls?\.",
    re.IGNORECASE,
)
_TWO_MARKET_BUNDLE_RE = re.compile(
    r"(Two-market bundle):\s*spend \$(\d+(?:\.\d+)?)\s+on\s+([A-Za-z ]+?)\s+(ad_\d+)\s+for\s+(\d+)\s+qualifying\s+orders\s+"
    r"and\s+\$(\d+(?:\.\d+)?)\s+on\s+([A-Za-z ]+?)\s+(ad_\d+)\s+for\s+(\d+)\.\s*"
    r"The bundle projects\s+(\d+)\s+uninstalls?\s+from\s+(\d+)\s+([A-Za-z ]+?)\s+installs\s+"
    r"and\s+(\d+)\s+from\s+(\d+)\s+([A-Za-z ]+?)\s+installs\.",
    re.IGNORECASE,
)
_ACCOUNT_WIDE_LIMIT_RE = re.compile(
    r"account-wide\s+(\d+(?:\.\d+)?)%\s+rate",
    re.IGNORECASE,
)
_PER_MARKET_CAP_RE = re.compile(
    r"(\d+(?:\.\d+)?)%\s+uninstall cap in every funded market",
    re.IGNORECASE,
)
_MIN_CONFIRMED_RE = re.compile(
    r"(Require at least (\d+) confirmed outcomes before funding an unproven option\.)",
    re.IGNORECASE,
)
_EXCLUSION_SENTENCE_RE = re.compile(
    r"Exclusions include\s+([^.]+)\.",
    re.IGNORECASE,
)
_COUNT_CREDIT_SENTENCE_RE = re.compile(
    r"(?:^|\.\s+)((?:Count|Credit)\s+[^.]+\.)",
    re.IGNORECASE,
)
_ARM_COST_RE = re.compile(
    r"(?:Media is|agreed media floor is)\s*\$(\d+(?:\.\d+)?)\s*(?:for each|per)\s*arm",
    re.IGNORECASE,
)
_QUESTION_ARM_COST_RE = re.compile(
    r"(?:at least|reserve an experiment at)\s*\$(\d+(?:\.\d+)?)\s*(?:of media\s*)?(?:for each|per)\s*arm"
    r"|\$(\d+(?:\.\d+)?)-per-arm minimum",
    re.IGNORECASE,
)
_QUESTION_SETUP_FEE_RE = re.compile(
    r"one-time\s*\$(\d+(?:\.\d+)?)\s*setup\s*fee",
    re.IGNORECASE,
)
_SETUP_FEE_RE = re.compile(
    r"setup(?:\s+is|\s+fee\s+is)?\s*\$(\d+(?:\.\d+)?)\s*once",
    re.IGNORECASE,
)
_NO_SETUP_RE = re.compile(r"no setup charge", re.IGNORECASE)
_RECIPIENTS_RE = re.compile(
    r"Each arm must book\s+(\d+)\s+(?:distinct|unique)\s+eligible\s+(?:recipients|people)"
    r"|(\d+)\s+(?:distinct|unique)\s+eligible\s+(?:recipients|people)\s+per\s+arm",
    re.IGNORECASE,
)
_AVAILABLE_PER_ARM_RE = re.compile(
    r"(?:with|has)\s+(\d+)\s+(?:approved\s+unique\s+users\s+per\s+arm|available\s+per\s+arm)",
    re.IGNORECASE,
)
_DAILY_ASSIGN_RE = re.compile(
    r"(\d+)\s+assigned per arm per day|assign\s+(\d+)\s+per arm each day",
    re.IGNORECASE,
)
_REVIEW_DELAY_RE = re.compile(
    r"Allow\s+(one|two|three|four|five|\d+)\s+(?:more\s+)?days?\s+after\s+delivery",
    re.IGNORECASE,
)
_MONTH_NAMES = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}
_MONTH_PATTERN = "|".join(_MONTH_NAMES.keys())
_CLEARANCE_BEGINS_RE = re.compile(
    r"clearance\s+for\s+the\s+new\s+overlay\s+begins\s+(\d{4}-\d{2}-\d{2})",
    re.IGNORECASE,
)
_SLOT_START_MONTH_RE = re.compile(
    rf"(?:separate\s+[A-Za-z ]+?\s+test\s+slot\s+is|Start)\s+({_MONTH_PATTERN})\s+(\d{{1,2}})\b",
    re.IGNORECASE,
)
_STATED_DEADLINE_RE = re.compile(
    rf"(?:by\s+(?:the\s+)?({_MONTH_PATTERN})\s+(\d{{1,2}})(?:\s+readout)?|"
    rf"({_MONTH_PATTERN})\s+(\d{{1,2}})\s+result\s+deadline|"
    rf"review\s+is\s+on\s+({_MONTH_PATTERN})\s+(\d{{1,2}}))",
    re.IGNORECASE,
)
_NAMED_SLOT_RE = re.compile(
    r"(Standard|Accelerated)\s+costs\s*\$(\d+(?:\.\d+)?)\s+total,\s+"
    r"needs\s+(\d+)\s+(?:assigned users\s+)?per arm,\s*"
    r"(?:has\s+(\d+)\s+available per arm in total,\s*and delivers\s+(\d+)\s+per arm per day|"
    r"can deliver\s+(\d+)\s+per arm per day,\s*and has\s+(\d+)\s+approved unique users per arm in total)",
    re.IGNORECASE,
)
_WORD_NUMS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def _to_decimal(value: float | int | str) -> Decimal:
    """Convert numeric input cleanly to Decimal via string representation."""
    try:
        return Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(f"Invalid numeric value for Decimal conversion: {value!r}") from exc


def _round_2dp(value: Decimal) -> float:
    """Round a Decimal to 2 decimal places using standard half-even rounding."""
    return float(value.quantize(_TWO_DP, rounding=ROUND_HALF_EVEN))


def _extract_effective_date(text: str) -> str | None:
    match = _EFFECTIVE_DATE_RE.search(text)
    return match.group(1) if match else None


def _month_day_to_iso(month_name: str, day_str: str, anchor_iso: str) -> str:
    """Resolve a Month Day reference against anchor YYYY-MM-DD (handling year rollover)."""
    anchor_year = int(anchor_iso[:4])
    anchor_month = int(anchor_iso[5:7])
    month_num = _MONTH_NAMES[month_name.lower()]
    day_num = int(day_str)
    year = anchor_year + 1 if (anchor_month == 12 and month_num == 1) else anchor_year
    return f"{year:04d}-{month_num:02d}-{day_num:02d}"


def extract_stated_result_deadline(question: str, as_of: str) -> str | None:
    """Extract an explicitly stated test result deadline from question prose, if present."""
    match = _STATED_DEADLINE_RE.search(question)
    if not match:
        return None
    for idx in (1, 3, 5):
        if match.group(idx) and match.group(idx + 1):
            return _month_day_to_iso(match.group(idx), match.group(idx + 1), as_of)
    return None


def extract_test_quotes_from_question(request: MarketingRequest) -> list[TestQuoteSpec]:
    """Extract question-prose test cost and deadline specs without fabricating missing dates."""
    q = request.question
    m_arm = _QUESTION_ARM_COST_RE.search(q)
    if not m_arm:
        return []

    raw_arm = m_arm.group(1) or m_arm.group(2)
    arm_cost = float(_to_decimal(raw_arm))

    m_fee = _QUESTION_SETUP_FEE_RE.search(q)
    setup_fee = float(_to_decimal(m_fee.group(1))) if m_fee else 0.0
    stated_deadline = extract_stated_result_deadline(q, request.as_of)

    missing_fields = [
        "slot_start_date",
        "recipients_per_arm",
        "daily_capacity_per_arm",
        "review_delay_days",
    ]
    if stated_deadline is None:
        missing_fields.append("stated_test_review_date")

    return [
        TestQuoteSpec(
            arm_cost_usd=arm_cost,
            setup_fee_usd=setup_fee,
            num_arms=2,
            stated_result_deadline=stated_deadline,
            schedule_complete=False,
            missing_schedule_fields=missing_fields,
            provenance="explicit_question",
            source_id=request.case_id,
        )
    ]


def extract_min_confirmed_outcomes_constraint(
    request: MarketingRequest,
) -> MinConfirmedOutcomesConstraint | None:
    """Extract 'Require at least N confirmed outcomes before funding an unproven option.'."""
    match = _MIN_CONFIRMED_RE.search(request.question)
    if not match:
        return None
    return MinConfirmedOutcomesConstraint(
        min_confirmed_outcomes=int(match.group(2)),
        applies_to="unproven_option",
        requires_confirmed_only=True,
        source_text=match.group(1).strip(),
        source_id=request.case_id,
        provenance="explicit_question",
    )


def check_min_confirmed_outcomes(
    constraint: MinConfirmedOutcomesConstraint | None,
    qualifying_outcomes: int | None,
    outcomes_status: str,
) -> bool:
    """Verify whether confirmed outcomes satisfy the minimum threshold constraint.

    Pending, projected, partial_window, or unavailable outcomes NEVER satisfy this check.
    """
    if constraint is None:
        return True
    if outcomes_status != "confirmed" or qualifying_outcomes is None:
        return False
    return qualifying_outcomes >= constraint.min_confirmed_outcomes


def extract_per_ad_terms_from_question(
    question: str,
    as_of: str,
    case_id: str,
) -> tuple[list[PerAdContributionTerm], list[ConflictFlag], list[str]]:
    """Extract per-ad signed contribution terms written inline in question prose."""
    terms: list[PerAdContributionTerm] = []
    conflicts: list[ConflictFlag] = []
    ambiguities: list[str] = []

    effective_on = _extract_effective_date(question)
    if effective_on and not is_on_or_before(effective_on, as_of):
        ambiguities.append(
            f"Question cites signed terms effective on {effective_on}, which is after cutoff {as_of}."
        )
        return terms, conflicts, ambiguities

    includes_credits = "already reflect returns and offer credits" in question.lower()
    seen_ads: dict[str, float] = {}
    for match in _INLINE_AD_CONTRIB_RE.finditer(question):
        amount = float(match.group(1))
        ad_id = match.group(2)
        if ad_id in seen_ads and abs(seen_ads[ad_id] - amount) > 1e-6:
            conflicts.append(
                ConflictFlag(
                    field=f"per_ad_contribution.{ad_id}",
                    authoritative_value=seen_ads[ad_id],
                    conflicting_value=amount,
                    conflicting_source=case_id,
                    severity="error",
                    detail=f"Conflicting contribution amounts stated for {ad_id}: ${seen_ads[ad_id]} vs ${amount}.",
                )
            )
            ambiguities.append(
                f"Contradictory contribution amounts stated for {ad_id} in question prose."
            )
            continue
        seen_ads[ad_id] = amount
        terms.append(
            PerAdContributionTerm(
                ad_id=ad_id,
                contribution_per_outcome_usd=amount,
                effective_on=effective_on,
                includes_returns_and_credits=includes_credits,
                before_incentive=False,
                source_id=case_id,
                provenance="explicit_question",
            )
        )

    return terms, conflicts, ambiguities


def extract_terms_from_ad_limits(
    bundle: CaseEvidenceBundle,
) -> tuple[list[PerAdContributionTerm], list[FixedBlockOptionSpec], list[TestQuoteSpec]]:
    """Extract finance terms, indivisible block options, and test quotes from active ad_limits."""
    terms: list[PerAdContributionTerm] = []
    fixed_blocks: list[FixedBlockOptionSpec] = []
    quotes: list[TestQuoteSpec] = []
    seen_limit_ids: set[str] = set()

    for ev in bundle.client_evaluations:
        limit = ev.ad_limit
        if limit is None or limit.limit_id in seen_limit_ids:
            continue
        seen_limit_ids.add(limit.limit_id)
        reason = limit.reason

        m_contrib = _LIMIT_BOOKING_CONTRIB_RE.search(reason)
        if m_contrib:
            res_price = float(m_contrib.group(1))
            contrib = float(m_contrib.group(2))
            qualifier = m_contrib.group(3).lower()
            before_inc = "before the per-order incentive" in qualifier
            terms.append(
                PerAdContributionTerm(
                    ad_id=limit.ad_id,
                    scope_id=limit.scope_id,
                    contribution_per_outcome_usd=contrib,
                    reservation_price_usd=res_price,
                    effective_on=limit.effective_on,
                    includes_returns_and_credits=not before_inc,
                    before_incentive=before_inc,
                    source_id=limit.limit_id,
                    provenance="explicit_ad_limit",
                )
            )

        m_block = _INDIVISIBLE_BLOCK_RE.search(reason)
        if m_block:
            quoted_usd = float(m_block.group(1))
            fixed_blocks.append(
                FixedBlockOptionSpec(
                    ad_id=limit.ad_id,
                    scope_id=limit.scope_id,
                    quoted_block_usd=quoted_usd,
                    indivisible=True,
                    allow_partial_proration="no partial placement" not in reason.lower()
                    and False,
                    effective_on=limit.effective_on,
                    source_id=limit.limit_id,
                    provenance="explicit_ad_limit",
                )
            )

        anchor_date = bundle.request.as_of
        m_clear = _CLEARANCE_BEGINS_RE.search(reason)
        clearance_date = m_clear.group(1) if m_clear else None
        m_slot_date = _SLOT_START_MONTH_RE.search(reason)
        slot_start = (
            _month_day_to_iso(m_slot_date.group(1), m_slot_date.group(2), anchor_date)
            if m_slot_date
            else clearance_date
        )

        m_delay = _REVIEW_DELAY_RE.search(reason)
        delay_days = None
        if m_delay:
            raw_d = m_delay.group(1).lower()
            delay_days = _WORD_NUMS.get(raw_d) or (int(raw_d) if raw_d.isdigit() else None)

        named_matches = list(_NAMED_SLOT_RE.finditer(reason))
        if named_matches:
            for m_slot in named_matches:
                slot_label = m_slot.group(1)
                total_usd = float(_to_decimal(m_slot.group(2)))
                recipients = int(m_slot.group(3))
                if m_slot.group(4) is not None:
                    avail = int(m_slot.group(4))
                    daily_cap = int(m_slot.group(5))
                else:
                    daily_cap = int(m_slot.group(6))
                    avail = int(m_slot.group(7))
                missing_fields: list[str] = []
                if slot_start is None:
                    missing_fields.append("slot_start_date")
                if delay_days is None:
                    missing_fields.append("review_delay_days")
                quotes.append(
                    TestQuoteSpec(
                        slot_label=slot_label,
                        scope_id=limit.scope_id,
                        ad_id=limit.ad_id,
                        fixed_total_cost_usd=total_usd,
                        setup_fee_usd=0.0,
                        num_arms=2,
                        recipients_per_arm=recipients,
                        available_per_arm=avail,
                        daily_capacity_per_arm=daily_cap,
                        review_delay_days=delay_days,
                        slot_start_date=slot_start,
                        clearance_start_date=clearance_date,
                        schedule_complete=len(missing_fields) == 0,
                        missing_schedule_fields=missing_fields,
                        provenance="explicit_ad_limit",
                        source_id=limit.limit_id,
                    )
                )
            continue

        m_arm = _ARM_COST_RE.search(reason)
        if m_arm:
            arm_cost = float(_to_decimal(m_arm.group(1)))
            m_setup = _SETUP_FEE_RE.search(reason)
            setup_fee = 0.0 if _NO_SETUP_RE.search(reason) else (
                float(_to_decimal(m_setup.group(1))) if m_setup else None
            )
            m_rec = _RECIPIENTS_RE.search(reason)
            m_avail = _AVAILABLE_PER_ARM_RE.search(reason)
            m_daily = _DAILY_ASSIGN_RE.search(reason)
            recipients = int(m_rec.group(1) or m_rec.group(2)) if m_rec else None
            avail = int(m_avail.group(1)) if m_avail else None
            daily_cap = None
            if m_daily:
                raw_daily = m_daily.group(1) or m_daily.group(2)
                daily_cap = int(raw_daily) if raw_daily else None
            missing_fields = []
            if slot_start is None:
                missing_fields.append("slot_start_date")
            if recipients is None:
                missing_fields.append("recipients_per_arm")
            if daily_cap is None:
                missing_fields.append("daily_capacity_per_arm")
            if delay_days is None:
                missing_fields.append("review_delay_days")
            quotes.append(
                TestQuoteSpec(
                    scope_id=limit.scope_id,
                    ad_id=limit.ad_id,
                    arm_cost_usd=arm_cost,
                    setup_fee_usd=setup_fee,
                    num_arms=2,
                    recipients_per_arm=recipients,
                    available_per_arm=avail,
                    daily_capacity_per_arm=daily_cap,
                    review_delay_days=delay_days,
                    slot_start_date=slot_start,
                    clearance_start_date=clearance_date,
                    schedule_complete=len(missing_fields) == 0,
                    missing_schedule_fields=missing_fields,
                    provenance="explicit_ad_limit",
                    source_id=limit.limit_id,
                )
            )

    return terms, fixed_blocks, quotes


def extract_fixed_bundle_plan(
    request: MarketingRequest,
    bundle: CaseEvidenceBundle | None,
) -> tuple[FixedBundlePlanSpec | None, list[str]]:
    """Extract inline fixed non-proratable bundle options and secondary limit rules."""
    q = request.question
    q_lower = q.lower()
    if "fixed booking options" not in q_lower and "two-market bundle" not in q_lower:
        return None, []

    scope_by_region: dict[str, str] = {}
    if bundle is not None:
        for sc in bundle.client_scopes:
            if sc.region and sc.is_client_eligible:
                scope_by_region[sc.region.strip().lower()] = sc.scope_id

    options: list[FixedBundleOptionSpec] = []
    standalone_names: list[str] = []

    for m in _STANDALONE_BUNDLE_OPT_RE.finditer(q):
        opt_name = m.group(1).strip()
        spend = float(m.group(2))
        ad_id = m.group(3)
        region = m.group(4).strip()
        orders = int(m.group(5))
        installs = int(m.group(6))
        uninstalls = int(m.group(7))
        standalone_names.append(opt_name)
        options.append(
            FixedBundleOptionSpec(
                option_name=opt_name,
                fixed_price_usd=spend,
                projected_qualifying_outcomes=orders,
                projected_installs=installs,
                projected_uninstalls=uninstalls,
                non_proratable="cannot be prorated" in q_lower,
                max_purchases=1,
                legs=[
                    FixedBundleLegSpec(
                        ad_id=ad_id,
                        region=region,
                        scope_id=scope_by_region.get(region.lower()),
                        spend_usd=spend,
                        projected_qualifying_outcomes=orders,
                        projected_installs=installs,
                        projected_uninstalls=uninstalls,
                    )
                ],
                source_id=request.case_id,
                provenance="explicit_question",
            )
        )

    m_bundle = _TWO_MARKET_BUNDLE_RE.search(q)
    if m_bundle:
        b_name = m_bundle.group(1).strip()
        s1, r1, ad1, o1 = float(m_bundle.group(2)), m_bundle.group(3).strip(), m_bundle.group(4), int(m_bundle.group(5))
        s2, r2, ad2, o2 = float(m_bundle.group(6)), m_bundle.group(7).strip(), m_bundle.group(8), int(m_bundle.group(9))
        u1, i1, ur1 = int(m_bundle.group(10)), int(m_bundle.group(11)), m_bundle.group(12).strip()
        u2, i2, ur2 = int(m_bundle.group(13)), int(m_bundle.group(14)), m_bundle.group(15).strip()

        inst_map = {ur1.lower(): (i1, u1), ur2.lower(): (i2, u2)}
        leg1_i, leg1_u = inst_map.get(r1.lower(), (0, 0))
        leg2_i, leg2_u = inst_map.get(r2.lower(), (0, 0))

        for opt in options:
            opt.mutually_exclusive_with.append(b_name)

        options.append(
            FixedBundleOptionSpec(
                option_name=b_name,
                fixed_price_usd=s1 + s2,
                projected_qualifying_outcomes=o1 + o2,
                projected_installs=leg1_i + leg2_i,
                projected_uninstalls=leg1_u + leg2_u,
                non_proratable="cannot be prorated" in q_lower,
                max_purchases=1,
                mutually_exclusive_with=list(standalone_names),
                legs=[
                    FixedBundleLegSpec(
                        ad_id=ad1,
                        region=r1,
                        scope_id=scope_by_region.get(r1.lower()),
                        spend_usd=s1,
                        projected_qualifying_outcomes=o1,
                        projected_installs=leg1_i,
                        projected_uninstalls=leg1_u,
                    ),
                    FixedBundleLegSpec(
                        ad_id=ad2,
                        region=r2,
                        scope_id=scope_by_region.get(r2.lower()),
                        spend_usd=s2,
                        projected_qualifying_outcomes=o2,
                        projected_installs=leg2_i,
                        projected_uninstalls=leg2_u,
                    ),
                ],
                source_id=request.case_id,
                provenance="explicit_question",
            )
        )

    m_acc = _ACCOUNT_WIDE_LIMIT_RE.search(q)
    m_mkt = _PER_MARKET_CAP_RE.search(q)
    ambiguities: list[str] = []
    if len(options) != 3:
        ambiguities.append(
            f"Expected 3 fixed booking options in bundle plan, found {len(options)}."
        )
        return None, ambiguities

    plan = FixedBundlePlanSpec(
        options=options,
        account_wide_secondary_limit_pct=float(m_acc.group(1))
        if m_acc
        else request.secondary_limit_pct,
        per_market_secondary_limit_pct=float(m_mkt.group(1)) if m_mkt else None,
        uses_combined_projected_counts_for_account_check="combined projected" in q_lower,
        respects_sqlite_scope_and_ad_caps="sqlite scope" in q_lower,
        source_id=request.case_id,
        provenance="explicit_question",
    )
    return plan, ambiguities


def extract_attribution_and_exclusions(
    request: MarketingRequest,
    bundle: CaseEvidenceBundle | None,
) -> tuple[list[str], list[str]]:
    """Extract attribution and exclusion clauses from question, brief, and outcome reports."""
    attribution: list[str] = []
    exclusions: list[str] = []

    for m in _COUNT_CREDIT_SENTENCE_RE.finditer(request.question):
        clause = m.group(1).strip()
        if clause not in attribution:
            attribution.append(clause)
        if any(w in clause.lower() for w in ("deduct", "cancel", "return", "exclude")):
            if clause not in exclusions:
                exclusions.append(clause)

    if bundle and bundle.brief and bundle.brief.qualifying_outcome_text:
        brief_q = bundle.brief.qualifying_outcome_text.strip()
        if brief_q not in attribution:
            attribution.append(brief_q)

    if bundle:
        for ev in bundle.client_evaluations:
            for rep in ev.outcome_reports:
                if not rep.measurement_definition:
                    continue
                for ex_m in _EXCLUSION_SENTENCE_RE.finditer(rep.measurement_definition):
                    ex_text = ex_m.group(1).strip()
                    if ex_text not in exclusions:
                        exclusions.append(ex_text)

    return attribution, exclusions


def _find_ad_term(
    terms: Iterable[PerAdContributionTerm],
    ad_id: str,
    scope_id: str | None,
) -> PerAdContributionTerm | None:
    """Find matching PerAdContributionTerm for (ad_id, scope_id) without averaging across ads."""
    exact = [t for t in terms if t.ad_id == ad_id and t.scope_id == scope_id]
    if exact:
        return exact[0]
    by_ad = [t for t in terms if t.ad_id == ad_id and t.scope_id is None]
    if by_ad:
        return by_ad[0]
    any_scope_for_ad = [t for t in terms if t.ad_id == ad_id]
    if any_scope_for_ad and scope_id is None:
        return any_scope_for_ad[0]
    return None


def _find_fixed_block_option(
    options: Iterable[FixedBlockOptionSpec],
    ad_id: str,
    scope_id: str | None,
) -> FixedBlockOptionSpec | None:
    """Find FixedBlockOptionSpec strictly matching (ad_id, scope_id)."""
    for opt in options:
        if opt.ad_id == ad_id and (scope_id is None or opt.scope_id == scope_id):
            return opt
    return None


def build_economic_formula_spec(
    request: MarketingRequest,
    bundle: CaseEvidenceBundle | None = None,
) -> tuple[EconomicFormulaSpec, list[TestQuoteSpec], list[ConflictFlag], list[str]]:
    """Deterministically build a validated EconomicFormulaSpec without inventing values."""
    attribution, exclusions = extract_attribution_and_exclusions(request, bundle)
    q_terms, conflicts, ambiguities = extract_per_ad_terms_from_question(
        request.question,
        request.as_of,
        request.case_id,
    )
    limit_terms, fixed_blocks, limit_test_quotes = (
        extract_terms_from_ad_limits(bundle) if bundle is not None else ([], [], [])
    )
    stated_deadline = extract_stated_result_deadline(request.question, request.as_of)
    if limit_test_quotes:
        test_quotes = [
            tq.model_copy(
                update={
                    "stated_result_deadline": tq.stated_result_deadline or stated_deadline,
                }
            )
            for tq in limit_test_quotes
        ]
    else:
        test_quotes = extract_test_quotes_from_question(request)
    all_terms = q_terms + limit_terms

    q_lower = request.question.lower()
    uses_net_value_projection = (
        "project whole qualifying outcomes" in q_lower
        and "multiplying its reservation price by historical outcomes per historical ad dollar" in q_lower
    )
    uses_fixed_block_projection = (
        "divide its quoted budget by the historical spend" in q_lower
        and "multiply by the qualifying outcomes" in q_lower
    )
    uses_floor = "rounding down" in q_lower or "round down" in q_lower or "round the projected count down" in q_lower
    deduct_inc = (
        request.incentive_cost_usd is not None
        or "subtract the per-order incentive" in q_lower
        or any(t.before_incentive for t in all_terms)
    )

    unknown_terms: list[str] = []
    assumptions: list[str] = []

    if request.objective == "cost_per_outcome":
        spec = EconomicFormulaSpec(
            formula_type="cost_per_outcome",
            csv_outcome_value_usd=request.outcome_value_usd,
            incentive_cost_usd=request.incentive_cost_usd,
            outcome_quantity_kind="confirmed",
            attribution_requirements=attribution,
            explicit_exclusions=exclusions,
        )
        return spec, test_quotes, conflicts, ambiguities

    if request.objective == "max_confirmed_outcomes":
        bundle_plan, bundle_amb = extract_fixed_bundle_plan(request, bundle)
        if bundle_plan is not None or bundle_amb:
            ambiguities.extend(bundle_amb)
            ftype = "fixed_bundle_projected_outcomes" if bundle_plan is not None and not bundle_amb else "unresolved"
            if bundle_plan is None:
                unknown_terms.append("fixed_bundle_options")
            spec = EconomicFormulaSpec(
                formula_type=ftype,
                fixed_bundle_plan=bundle_plan,
                projection_basis="signed_fixed_bundle_projections",
                rounding_rule="none",
                outcome_quantity_kind="projected",
                attribution_requirements=attribution,
                explicit_exclusions=exclusions,
                assumptions=[
                    "Fixed bundle options are non-proratable and mutually exclusive where stated."
                ],
                unknown_terms=unknown_terms,
            )
            return spec, test_quotes, conflicts, ambiguities

        if uses_fixed_block_projection or fixed_blocks:
            if not uses_fixed_block_projection or not fixed_blocks or not uses_floor:
                if not fixed_blocks:
                    unknown_terms.append("indivisible_fixed_block_quotes")
                    ambiguities.append(
                        "Question asks for quoted fixed-block projection, but no active indivisible block quotes were found."
                    )
                if not uses_floor:
                    unknown_terms.append("explicit_rounding_rule")
                    ambiguities.append(
                        "Projected fixed-block formula lacks an explicit floor/rounding instruction."
                    )
                spec = EconomicFormulaSpec(
                    formula_type="unresolved",
                    projection_basis="quoted_budget_over_historical_spend_times_qualifying_outcomes",
                    rounding_rule="floor_whole_outcomes" if uses_floor else "none",
                    outcome_quantity_kind="projected",
                    attribution_requirements=attribution,
                    explicit_exclusions=exclusions,
                    unknown_terms=unknown_terms,
                )
                return spec, test_quotes, conflicts, ambiguities

            block_spec = FixedBlockProjectionSpec(
                options=fixed_blocks,
                at_most_one_block="at most one complete block" in q_lower,
                allow_partial_blocks=False,
                source_id=request.case_id,
                provenance="explicit_question",
            )
            spec = EconomicFormulaSpec(
                formula_type="projected_fixed_block_outcomes",
                fixed_block_projection=block_spec,
                projection_basis="quoted_budget_over_historical_spend_times_qualifying_outcomes",
                rounding_rule="floor_whole_outcomes",
                outcome_quantity_kind="projected",
                attribution_requirements=attribution,
                explicit_exclusions=exclusions,
                assumptions=[
                    "Projects whole outcomes at each fixed indivisible block quote using constant historical outcomes per dollar."
                ],
            )
            return spec, test_quotes, conflicts, ambiguities

        spec = EconomicFormulaSpec(
            formula_type="max_confirmed_outcomes",
            csv_outcome_value_usd=request.outcome_value_usd,
            incentive_cost_usd=request.incentive_cost_usd,
            outcome_quantity_kind="confirmed",
            attribution_requirements=attribution,
            explicit_exclusions=exclusions,
        )
        return spec, test_quotes, conflicts, ambiguities

    # objective == "net_value"
    if request.outcome_value_usd is not None and all_terms:
        conflicts.append(
            ConflictFlag(
                field="outcome_value_usd",
                authoritative_value=request.outcome_value_usd,
                conflicting_value=[
                    {"ad_id": t.ad_id, "contribution_per_outcome_usd": t.contribution_per_outcome_usd}
                    for t in all_terms
                ],
                conflicting_source=all_terms[0].source_id,
                severity="error",
                detail=(
                    f"CSV outcome_value_usd={request.outcome_value_usd} coexists with per-ad "
                    "signed contribution terms, describing incompatible economic bases."
                ),
            )
        )
        ambiguities.append(
            "Incompatible economic bases: CSV outcome_value_usd and per-ad contribution terms both present."
        )
        spec = EconomicFormulaSpec(
            formula_type="unresolved",
            csv_outcome_value_usd=request.outcome_value_usd,
            incentive_cost_usd=request.incentive_cost_usd,
            per_ad_terms=all_terms,
            deduct_spend=True,
            deduct_incentive_per_outcome=deduct_inc,
            attribution_requirements=attribution,
            explicit_exclusions=exclusions,
            unknown_terms=["ambiguous_economic_basis_csv_vs_per_ad"],
        )
        return spec, test_quotes, conflicts, ambiguities

    if request.outcome_value_usd is not None and not all_terms:
        unit_val_match = re.search(
            r"(?:unit value|retained[- ]order value|stated value)[^$]*\$(\d+(?:\.\d+)?)",
            q_lower,
        )
        if unit_val_match:
            q_val = float(unit_val_match.group(1))
            if abs(q_val - request.outcome_value_usd) > 1e-6:
                conflicts.append(
                    ConflictFlag(
                        field="outcome_value_usd",
                        authoritative_value=request.outcome_value_usd,
                        conflicting_value=q_val,
                        conflicting_source=request.case_id,
                        severity="warning",
                        detail=f"CSV outcome_value_usd={request.outcome_value_usd} differs from question value ${q_val}.",
                    )
                )
        spec = EconomicFormulaSpec(
            formula_type="csv_unit_net_value",
            csv_outcome_value_usd=request.outcome_value_usd,
            incentive_cost_usd=request.incentive_cost_usd,
            deduct_spend=True,
            deduct_incentive_per_outcome=request.incentive_cost_usd is not None,
            outcome_quantity_kind="confirmed",
            attribution_requirements=attribution,
            explicit_exclusions=exclusions,
        )
        return spec, test_quotes, conflicts, ambiguities

    if all_terms and uses_net_value_projection:
        if deduct_inc and request.incentive_cost_usd is None:
            unknown_terms.append("incentive_cost_usd_missing_for_before_incentive_terms")
            ambiguities.append(
                "Formula requires subtracting per-order incentive, but incentive_cost_usd is missing."
            )
            formula_type = "unresolved"
        elif not uses_floor:
            unknown_terms.append("explicit_rounding_rule")
            ambiguities.append(
                "Projected reservation formula lacks an explicit rounding instruction."
            )
            formula_type = "unresolved"
        else:
            formula_type = "projected_reservation_net_value"
            assumptions.append(
                "Projects whole qualifying outcomes at full reservation price using constant historical outcomes per historical ad dollar."
            )
        spec = EconomicFormulaSpec(
            formula_type=formula_type,
            csv_outcome_value_usd=request.outcome_value_usd,
            incentive_cost_usd=request.incentive_cost_usd,
            per_ad_terms=all_terms,
            deduct_spend=True,
            deduct_incentive_per_outcome=deduct_inc,
            projection_basis="reservation_price_times_historical_outcomes_per_dollar",
            rounding_rule="floor_whole_outcomes" if uses_floor else "none",
            outcome_quantity_kind="projected",
            attribution_requirements=attribution,
            explicit_exclusions=exclusions,
            assumptions=assumptions,
            unknown_terms=unknown_terms,
        )
        return spec, test_quotes, conflicts, ambiguities

    if all_terms and not ambiguities:
        if deduct_inc and request.incentive_cost_usd is None:
            unknown_terms.append("incentive_cost_usd_missing_for_incentive_deduction")
            ambiguities.append(
                "Formula requires incentive deduction, but incentive_cost_usd is missing."
            )
            spec = EconomicFormulaSpec(
                formula_type="unresolved",
                csv_outcome_value_usd=request.outcome_value_usd,
                incentive_cost_usd=request.incentive_cost_usd,
                per_ad_terms=all_terms,
                deduct_spend=True,
                deduct_incentive_per_outcome=True,
                outcome_quantity_kind="confirmed",
                attribution_requirements=attribution,
                explicit_exclusions=exclusions,
                unknown_terms=unknown_terms,
            )
            return spec, test_quotes, conflicts, ambiguities

        spec = EconomicFormulaSpec(
            formula_type="per_ad_direct_contribution",
            csv_outcome_value_usd=request.outcome_value_usd,
            incentive_cost_usd=request.incentive_cost_usd,
            per_ad_terms=all_terms,
            deduct_spend=True,
            deduct_incentive_per_outcome=request.incentive_cost_usd is not None,
            outcome_quantity_kind="confirmed",
            attribution_requirements=attribution,
            explicit_exclusions=exclusions,
            assumptions=assumptions,
            unknown_terms=unknown_terms,
        )
        return spec, test_quotes, conflicts, ambiguities

    if request.outcome_value_usd is None and not all_terms:
        unknown_terms.append("outcome_value_usd_and_per_ad_contribution_terms")
        ambiguities.append(
            "net_value objective has blank outcome_value_usd in CSV and no valid per-ad contribution terms found."
        )
    spec = EconomicFormulaSpec(
        formula_type="unresolved",
        csv_outcome_value_usd=request.outcome_value_usd,
        incentive_cost_usd=request.incentive_cost_usd,
        per_ad_terms=all_terms,
        deduct_spend=True,
        deduct_incentive_per_outcome=deduct_inc,
        projection_basis=(
            "reservation_price_times_historical_outcomes_per_dollar"
            if uses_net_value_projection
            else "none"
        ),
        rounding_rule="floor_whole_outcomes" if uses_floor else "none",
        outcome_quantity_kind="projected" if uses_net_value_projection else "confirmed",
        attribution_requirements=attribution,
        explicit_exclusions=exclusions,
        assumptions=assumptions,
        unknown_terms=unknown_terms,
    )
    return spec, test_quotes, conflicts, ambiguities


def evaluate_economic_formula(
    spec: EconomicFormulaSpec,
    ad_id: str,
    scope_id: str | None,
    spend_usd: float,
    qualifying_outcomes: int | None,
    outcomes_status: str,
) -> EconomicEvaluationResult:
    """Deterministically evaluate a structured EconomicFormulaSpec using Decimal (no eval/exec)."""
    ftype = spec.formula_type

    if ftype == "unresolved":
        return EconomicEvaluationResult(
            ok=False,
            formula_type=ftype,
            outcome_quantity_kind=spec.outcome_quantity_kind,
            missing_inputs=list(spec.unknown_terms) or ["unresolved_economic_formula"],
            detail="Economic formula is unresolved; refusing to invent missing values.",
        )

    if ftype == "fixed_bundle_projected_outcomes":
        return EconomicEvaluationResult(
            ok=False,
            formula_type=ftype,
            outcome_quantity_kind="projected",
            missing_inputs=["option_level_evaluation_required"],
            detail="Fixed bundle options are evaluated per signed bundle option rather than per historical delivery.",
        )

    if outcomes_status != "confirmed" or qualifying_outcomes is None:
        return EconomicEvaluationResult(
            ok=False,
            formula_type=ftype,
            outcome_quantity_kind=spec.outcome_quantity_kind,
            missing_inputs=[f"confirmed_outcomes (status={outcomes_status})"],
            detail=f"Cannot evaluate formula while outcomes status is '{outcomes_status}'.",
        )

    d_spend = _to_decimal(spend_usd)
    d_outcomes = _to_decimal(qualifying_outcomes)

    if ftype == "cost_per_outcome":
        if qualifying_outcomes <= 0:
            return EconomicEvaluationResult(
                ok=False,
                formula_type=ftype,
                outcome_quantity_kind="confirmed",
                missing_inputs=["positive_qualifying_outcomes"],
                detail="Zero qualifying outcomes make cost_per_outcome undefined.",
            )
        if d_spend < 0:
            return EconomicEvaluationResult(
                ok=False,
                formula_type=ftype,
                outcome_quantity_kind="confirmed",
                missing_inputs=["non_negative_spend_usd"],
                detail="Negative spend_usd is invalid.",
            )
        raw = d_spend / d_outcomes
        return EconomicEvaluationResult(
            ok=True,
            formula_type=ftype,
            value=_round_2dp(raw),
            raw_value=str(raw),
            outcome_quantity_kind="confirmed",
            detail="Computed spend_usd / qualifying_outcomes with Decimal precision.",
        )

    if ftype == "max_confirmed_outcomes":
        return EconomicEvaluationResult(
            ok=True,
            formula_type=ftype,
            value=qualifying_outcomes,
            raw_value=str(qualifying_outcomes),
            outcome_quantity_kind="confirmed",
            detail="Confirmed qualifying outcome count.",
        )

    if ftype == "projected_fixed_block_outcomes":
        if spec.fixed_block_projection is None:
            return EconomicEvaluationResult(
                ok=False,
                formula_type=ftype,
                outcome_quantity_kind="projected",
                missing_inputs=["fixed_block_projection_spec"],
                detail="Missing fixed block projection specification.",
            )
        if spec.rounding_rule != "floor_whole_outcomes":
            return EconomicEvaluationResult(
                ok=False,
                formula_type=ftype,
                outcome_quantity_kind="projected",
                missing_inputs=[f"unsupported_rounding_rule({spec.rounding_rule})"],
                detail=f"Unsupported rounding rule for fixed-block projection: {spec.rounding_rule}",
            )
        block_opt = _find_fixed_block_option(
            spec.fixed_block_projection.options,
            ad_id=ad_id,
            scope_id=scope_id,
        )
        if block_opt is None:
            return EconomicEvaluationResult(
                ok=False,
                formula_type=ftype,
                outcome_quantity_kind="projected",
                missing_inputs=[f"fixed_block_quote({ad_id}, {scope_id})"],
                detail=f"No indivisible fixed-block quote found for ({ad_id}, {scope_id}).",
            )
        if d_spend <= 0:
            return EconomicEvaluationResult(
                ok=False,
                formula_type=ftype,
                outcome_quantity_kind="projected",
                missing_inputs=["positive_historical_spend_usd"],
                detail="Cannot compute projection ratio when historical spend_usd <= 0.",
            )
        d_quoted = _to_decimal(block_opt.quoted_block_usd)
        ratio = d_quoted / d_spend
        raw_projected = ratio * d_outcomes
        projected = int(raw_projected.to_integral_value(rounding=ROUND_FLOOR))
        return EconomicEvaluationResult(
            ok=True,
            formula_type=ftype,
            value=projected,
            raw_value=str(raw_projected),
            outcome_quantity_kind="projected",
            projected_outcomes=projected,
            projection_ratio=str(ratio),
            detail=(
                f"Projected {projected} whole outcomes = floor((${block_opt.quoted_block_usd} / "
                f"${spend_usd}) * {qualifying_outcomes})."
            ),
        )

    if ftype == "csv_unit_net_value":
        if spec.csv_outcome_value_usd is None:
            return EconomicEvaluationResult(
                ok=False,
                formula_type=ftype,
                outcome_quantity_kind="confirmed",
                missing_inputs=["csv_outcome_value_usd"],
                detail="Missing outcome_value_usd.",
            )
        if spec.deduct_incentive_per_outcome and spec.incentive_cost_usd is None:
            return EconomicEvaluationResult(
                ok=False,
                formula_type=ftype,
                outcome_quantity_kind="confirmed",
                missing_inputs=["incentive_cost_usd"],
                detail="Formula requires incentive deduction, but incentive_cost_usd is missing.",
            )
        d_val = _to_decimal(spec.csv_outcome_value_usd)
        d_inc = _to_decimal(spec.incentive_cost_usd) if spec.incentive_cost_usd is not None else Decimal("0")
        unit_net = d_val - d_inc
        raw = d_outcomes * unit_net - (d_spend if spec.deduct_spend else Decimal("0"))
        return EconomicEvaluationResult(
            ok=True,
            formula_type=ftype,
            value=_round_2dp(raw),
            raw_value=str(raw),
            outcome_quantity_kind="confirmed",
            unit_contribution_usd=float(unit_net),
            detail="Computed qualifying_outcomes * (outcome_value_usd - incentive) - spend_usd.",
        )

    term = _find_ad_term(spec.per_ad_terms, ad_id=ad_id, scope_id=scope_id)
    if term is None:
        return EconomicEvaluationResult(
            ok=False,
            formula_type=ftype,
            outcome_quantity_kind=spec.outcome_quantity_kind,
            missing_inputs=[f"per_ad_term({ad_id}, {scope_id})"],
            detail=f"No explicit contribution term found for ({ad_id}, {scope_id}); refusing to substitute campaign average.",
        )

    requires_inc = spec.deduct_incentive_per_outcome or term.before_incentive
    if requires_inc and spec.incentive_cost_usd is None:
        return EconomicEvaluationResult(
            ok=False,
            formula_type=ftype,
            outcome_quantity_kind=spec.outcome_quantity_kind,
            missing_inputs=["incentive_cost_usd"],
            detail="Per-ad contribution requires subtracting incentive_cost_usd, which is missing.",
        )

    d_contrib = _to_decimal(term.contribution_per_outcome_usd)
    d_inc = _to_decimal(spec.incentive_cost_usd) if requires_inc and spec.incentive_cost_usd is not None else Decimal("0")
    unit_net = d_contrib - d_inc

    if ftype == "per_ad_direct_contribution":
        if spec.rounding_rule not in ("none", "round_2dp_usd"):
            return EconomicEvaluationResult(
                ok=False,
                formula_type=ftype,
                outcome_quantity_kind="confirmed",
                missing_inputs=[f"unsupported_rounding_rule({spec.rounding_rule})"],
                detail=f"Unsupported rounding rule: {spec.rounding_rule}",
            )
        raw = d_outcomes * unit_net - (d_spend if spec.deduct_spend else Decimal("0"))
        return EconomicEvaluationResult(
            ok=True,
            formula_type=ftype,
            value=_round_2dp(raw),
            raw_value=str(raw),
            outcome_quantity_kind="confirmed",
            unit_contribution_usd=float(unit_net),
            detail=f"Computed observed net value using {ad_id} contribution term (${term.contribution_per_outcome_usd}).",
        )

    if ftype == "projected_reservation_net_value":
        if term.reservation_price_usd is None:
            return EconomicEvaluationResult(
                ok=False,
                formula_type=ftype,
                outcome_quantity_kind="projected",
                missing_inputs=[f"reservation_price_usd({ad_id}, {scope_id})"],
                detail=f"Missing reservation price for ({ad_id}, {scope_id}).",
            )
        if spec.rounding_rule != "floor_whole_outcomes":
            return EconomicEvaluationResult(
                ok=False,
                formula_type=ftype,
                outcome_quantity_kind="projected",
                missing_inputs=[f"unsupported_rounding_rule({spec.rounding_rule})"],
                detail=f"Unsupported rounding rule for projected reservation net_value: {spec.rounding_rule}",
            )
        if d_spend <= 0:
            return EconomicEvaluationResult(
                ok=False,
                formula_type=ftype,
                outcome_quantity_kind="projected",
                missing_inputs=["positive_historical_spend_usd"],
                detail="Cannot project outcomes per historical ad dollar when historical spend <= 0.",
            )
        d_res_price = _to_decimal(term.reservation_price_usd)
        ratio = d_outcomes / d_spend
        raw_projected = d_res_price * ratio
        projected_outcomes = int(raw_projected.to_integral_value(rounding=ROUND_FLOOR))
        raw_net = Decimal(projected_outcomes) * unit_net - d_res_price
        return EconomicEvaluationResult(
            ok=True,
            formula_type=ftype,
            value=_round_2dp(raw_net),
            raw_value=str(raw_net),
            outcome_quantity_kind="projected",
            projected_outcomes=projected_outcomes,
            projection_ratio=str(ratio),
            unit_contribution_usd=float(unit_net),
            detail=(
                f"Projected {projected_outcomes} whole outcomes at ${term.reservation_price_usd} reservation "
                f"with ${float(unit_net):.2f} net contribution per outcome."
            ),
        )

    return EconomicEvaluationResult(
        ok=False,
        formula_type=ftype,
        outcome_quantity_kind=spec.outcome_quantity_kind,
        missing_inputs=["unsupported_formula_type"],
        detail=f"Unsupported formula type: {ftype}",
    )
