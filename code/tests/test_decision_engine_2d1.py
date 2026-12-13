"""Phase 2D.1 regression tests for parser extensions, evidence fusion, A/B audits, creative bridge, and test planning."""

from __future__ import annotations

import json
import tempfile
from decimal import Decimal
from pathlib import Path

import pytest

from agent import RequestInterpreter
from data_engine import MarketingDataEngine
from decision_engine import (
    ABTestAnalyzer,
    CaseDossierAssembler,
    CreativeEvidenceBridge,
    RestrictionClassifier,
)
from multimodal import (
    CAROUSEL_PROMPT_VERSION,
    IMAGE_PROMPT_VERSION,
    VIDEO_PROMPT_VERSION,
    CreativeEvidenceService,
    MediaAnalysisCache,
    MediaInventory,
)
from multimodal.cache import compute_settings_hash
from multimodal.schemas import ImageAnalysis


def test_all_14_prose_test_quote_cases_exact_cost_and_no_fabricated_dates() -> None:
    """All 14 prose test cases parse exact Decimal cost/fee & never fabricate schedule dates."""
    engine = MarketingDataEngine.from_repo_root()
    assembler = CaseDossierAssembler(engine)

    # (case_id, remaining_balance_after_rollout, expected_arm, expected_fee, expected_total, expected_fits_budget)
    expected_cases = [
        ("case_91", Decimal("27.00"), Decimal("24.00"), Decimal("0.00"), Decimal("48.00"), False),
        ("case_113", Decimal("65.00"), Decimal("24.00"), Decimal("0.00"), Decimal("48.00"), True),
        ("case_121", Decimal("62.00"), Decimal("27.00"), Decimal("6.00"), Decimal("60.00"), True),
        ("case_414", Decimal("41.00"), Decimal("27.00"), Decimal("6.00"), Decimal("60.00"), False),
        ("case_122", Decimal("37.00"), Decimal("27.00"), Decimal("0.00"), Decimal("54.00"), False),
        ("case_446", Decimal("54.00"), Decimal("27.00"), Decimal("0.00"), Decimal("54.00"), True),
        ("case_153", Decimal("43.00"), Decimal("24.00"), Decimal("12.00"), Decimal("60.00"), False),
        ("case_182", Decimal("63.00"), Decimal("24.00"), Decimal("12.00"), Decimal("60.00"), True),
        ("case_233", Decimal("44.00"), Decimal("32.00"), Decimal("0.00"), Decimal("64.00"), False),
        ("case_352", Decimal("71.00"), Decimal("32.00"), Decimal("0.00"), Decimal("64.00"), True),
        ("case_374", Decimal("37.00"), Decimal("20.00"), Decimal("16.00"), Decimal("56.00"), False),
        ("case_598", Decimal("65.00"), Decimal("20.00"), Decimal("16.00"), Decimal("56.00"), True),
        ("case_490", Decimal("41.00"), Decimal("28.00"), Decimal("0.00"), Decimal("56.00"), False),
        ("case_592", Decimal("57.00"), Decimal("28.00"), Decimal("0.00"), Decimal("56.00"), True),
    ]

    for case_id, rem_usd, exp_arm, exp_fee, exp_total, exp_fits in expected_cases:
        dossier = assembler.build_dossier(case_id, available_for_test_usd=rem_usd)
        plan = dossier.experiment_plan
        assert plan is not None, f"{case_id} missing ExperimentPlan"
        assert len(plan.slot_evaluations) == 1
        slot = plan.slot_evaluations[0]
        assert slot.arm_cost_usd == exp_arm
        assert slot.setup_fee_usd == exp_fee
        assert slot.estimated_cost_usd == exp_total
        assert slot.fits_budget is exp_fits
        assert slot.schedule_complete is False
        assert slot.slot_start_date is None
        assert slot.delivery_days is None
        assert slot.computed_result_date is None
        assert slot.fits_deadline is None
        assert "slot_start_date" in slot.missing_schedule_fields
        assert "stated_test_review_date" in slot.missing_schedule_fields


def test_case_433_and_case_459_dual_slot_total_quotes_and_audience_limits() -> None:
    """Verify multi-slot total-cost parsing, ceil calendar math, and audience thresholds."""
    engine = MarketingDataEngine.from_repo_root()
    assembler = CaseDossierAssembler(engine)

    # case_433: rollout 110 out of 140 -> 30 available; Accelerated fits Feb 25 and has 17 >= 16 users
    d433 = assembler.build_dossier("case_433", available_for_test_usd=Decimal("30.00"))
    assert d433.experiment_plan is not None
    assert d433.experiment_plan.recommended_slot_label == "Accelerated"
    slots_433 = {s.slot_label: s for s in d433.experiment_plan.slot_evaluations}
    assert set(slots_433.keys()) == {"Standard", "Accelerated"}

    std_433 = slots_433["Standard"]
    assert std_433.estimated_cost_usd == Decimal("28.00")
    assert std_433.fits_budget is True
    assert std_433.delivery_days == 2  # ceil(24 / 12)
    assert std_433.computed_result_date == "2026-02-26"
    assert std_433.fits_deadline is False
    assert std_433.has_sufficient_audience is True
    assert std_433.overall_feasible is False

    acc_433 = slots_433["Accelerated"]
    assert acc_433.estimated_cost_usd == Decimal("22.00")
    assert acc_433.fits_budget is True
    assert acc_433.delivery_days == 1  # ceil(16 / 16)
    assert acc_433.computed_result_date == "2026-02-25"
    assert acc_433.fits_deadline is True
    assert acc_433.available_per_arm == 17
    assert acc_433.has_sufficient_audience is True
    assert acc_433.overall_feasible is True

    # case_459: identical costs/dates, but Accelerated only has 13 approved users < 16 required
    d459 = assembler.build_dossier("case_459", available_for_test_usd=Decimal("30.00"))
    assert d459.experiment_plan is not None
    assert d459.experiment_plan.recommended_slot_label is None
    slots_459 = {s.slot_label: s for s in d459.experiment_plan.slot_evaluations}
    assert slots_459["Standard"].fits_deadline is False
    assert slots_459["Accelerated"].fits_deadline is True
    assert slots_459["Accelerated"].available_per_arm == 13
    assert slots_459["Accelerated"].has_sufficient_audience is False
    assert slots_459["Accelerated"].overall_feasible is False


def test_all_six_explicit_schedule_and_date_clearance_cases() -> None:
    """Verify exact schedule math & clearance dates for case_50, 88, 138, 426, 433, 459."""
    engine = MarketingDataEngine.from_repo_root()
    assembler = CaseDossierAssembler(engine)

    # case_50: 2*22 + 6 = 50 <= 51, start Jan 28 + ceil(15/18)=1 + 2 = Jan 31 <= Jan 31
    d50 = assembler.build_dossier("case_50", available_for_test_usd=Decimal("51.00"))
    s50 = d50.experiment_plan.slot_evaluations[0]
    assert s50.schedule_complete is True
    assert s50.estimated_cost_usd == Decimal("50.00")
    assert s50.fits_budget is True
    assert s50.delivery_days == 1
    assert s50.computed_result_date == "2026-01-31"
    assert s50.fits_deadline is True
    assert s50.overall_feasible is True

    # case_88: balance is 17 < 50
    d88 = assembler.build_dossier("case_88", available_for_test_usd=Decimal("17.00"))
    s88 = d88.experiment_plan.slot_evaluations[0]
    assert s88.estimated_cost_usd == Decimal("50.00")
    assert s88.fits_budget is False
    assert s88.computed_result_date == "2026-01-31"
    assert s88.fits_deadline is True
    assert s88.overall_feasible is False

    # case_138: talent clearance begins 2026-12-10 -> ceil(19/21)=1 + 2 = 2026-12-13 <= Dec 13
    d138 = assembler.build_dossier("case_138", available_for_test_usd=Decimal("46.00"))
    s138 = d138.experiment_plan.slot_evaluations[0]
    assert s138.clearance_start_date == "2026-12-10"
    assert s138.computed_result_date == "2026-12-13"
    assert s138.fits_deadline is True
    assert s138.overall_feasible is True
    # Existing booth cut rollout remains fundable despite date-gated experiment overlay
    ad21_opt = next(o for o in d138.client_options if o.ad_id == "ad_21")
    assert ad21_opt.fundable_after_restrictions is True
    assert any(r.restriction_type == "date_dependent_clearance" and r.clearance_date == "2026-12-10" for r in ad21_opt.restrictions)

    # case_426: talent clearance begins 2026-12-11 -> 2026-12-14 > Dec 13
    d426 = assembler.build_dossier("case_426", available_for_test_usd=Decimal("46.00"))
    s426 = d426.experiment_plan.slot_evaluations[0]
    assert s426.clearance_start_date == "2026-12-11"
    assert s426.computed_result_date == "2026-12-14"
    assert s426.fits_deadline is False
    assert s426.overall_feasible is False


def test_ab_test_contamination_clean_reconciliation_and_confounders() -> None:
    """Verify A/B analyzer detects ab-test_107 clean, ab-test_52/219/596 contaminated, ab-test_32 confounded."""
    engine = MarketingDataEngine.from_repo_root()
    analyzer = ABTestAnalyzer(engine)

    # ab-test_107 (case_107): clean multi-delivery post-flight reconciliation
    ab107 = analyzer.analyze_bundle(engine.build_case_bundle(engine.get_request_by_id("case_107")))[0]
    assert ab107.comparison_id == "ab-test_107"
    assert ab107.assignment_validity == "clean_reconciled_multi_delivery"
    assert ab107.pooling_valid is True
    assert ab107.is_isolated is True
    assert ab107.evidence_strength == "causal"
    arm2_107 = next(a for a in ab107.arm_assessments if a.arm_id == "arm_02")
    assert arm2_107.pooled_allowed is True
    assert arm2_107.pooled_primary_value == Decimal("3.47")
    assert len(arm2_107.delivery_breakdown) == 2

    # ab-test_52, ab-test_219, ab-test_596: contaminated multi-delivery arms must NEVER be pooled
    for cid, comp_id in [("case_52", "ab-test_52"), ("case_219", "ab-test_219"), ("case_596", "ab-test_596")]:
        ab = analyzer.analyze_bundle(engine.build_case_bundle(engine.get_request_by_id(cid)))[0]
        assert ab.comparison_id == comp_id
        assert ab.assignment_validity == "contaminated_unpoolable"
        assert ab.pooling_valid is False
        assert ab.evidence_strength == "invalid_contaminated"
        assert len(ab.contamination_reasons) >= 1
        arm2 = next(a for a in ab.arm_assessments if a.arm_id == "arm_02")
        assert arm2.pooled_allowed is False
        assert arm2.pooled_primary_value is None
        assert arm2.pooled_outcomes_status == "unpoolable_contaminated"
        assert len(arm2.delivery_breakdown) == 2

    # ab-test_32 (case_32): multi-factor confounder (flavor + cup composition)
    ab32 = analyzer.analyze_bundle(engine.build_case_bundle(engine.get_request_by_id("case_32")))[0]
    assert ab32.comparison_id == "ab-test_32"
    assert ab32.pooling_valid is True
    assert ab32.is_isolated is False
    assert ab32.evidence_strength == "directional_non_causal"
    assert len(ab32.confounders) >= 1

    # ab-test_58 (case_58): pending publisher check remains inconclusive
    ab58 = analyzer.analyze_bundle(engine.build_case_bundle(engine.get_request_by_id("case_58")))[0]
    assert ab58.comparison_id == "ab-test_58"
    assert ab58.assignment_validity == "clean_roster_pending_check"
    assert ab58.evidence_strength == "inconclusive_pending"


def test_creative_compliance_missing_evidence_blocks_and_cached_evidence_resolves() -> None:
    """Missing creative evidence must block ambiguous compliance; cached evidence verifies without API calls."""
    engine = MarketingDataEngine.from_repo_root()

    # 1. Without cached visual analysis, case_132 ("Apple Watch close-up") MUST stay unresolved & block fundability
    assembler_no_cache = CaseDossierAssembler(engine, allow_live_provider=False)
    d132_nocache = assembler_no_cache.build_dossier("case_132")
    assert all(
        r.resolution_status == "unresolved_pending_evidence" and r.blocks_fundability
        for r in d132_nocache.restrictions
    )
    assert all(not opt.fundable_after_restrictions for opt in d132_nocache.client_options)

    # 2. Populate an isolated temporary MediaAnalysisCache with verified observations for ad_09 (Apple Watch) vs ad_11 (generic holiday)
    inv = MediaInventory.from_repo_root()
    with tempfile.TemporaryDirectory() as tmpdir:
        cache_path = Path(tmpdir) / "creative_cache.json"
        cache = MediaAnalysisCache(cache_path)

        a09 = inv.get_assets_for_ad("ad_09")[0]
        a11 = inv.get_assets_for_ad("ad_11")[0]

        img09 = ImageAnalysis(
            source_asset_path=a09.file_path,
            source_checksum_sha256=a09.checksum_sha256 or "",
            main_subjects=["Apple Watch Series 12 close-up on wrist"],
            scene_and_environment="Studio product shot",
            product_visibility="Prominent Apple Watch close-up.",
            composition_and_hierarchy="Centered watch face",
            provider="google-gemini",
            model="gemini-3.5-flash-lite",
            model_version="2025-05",
            prompt_version=IMAGE_PROMPT_VERSION,
        )
        img11 = ImageAnalysis(
            source_asset_path=a11.file_path,
            source_checksum_sha256=a11.checksum_sha256 or "",
            main_subjects=["Holiday gift table with multiple Apple boxes"],
            scene_and_environment="Indoor festive display",
            product_visibility="Assorted Apple gift packaging.",
            composition_and_hierarchy="Wide table view",
            provider="google-gemini",
            model="gemini-3.5-flash-lite",
            model_version="2025-05",
            prompt_version=IMAGE_PROMPT_VERSION,
        )
        settings_h = compute_settings_hash(None)
        cache.put(
            checksum_sha256=a09.checksum_sha256 or "",
            media_type="image",
            provider="google-gemini",
            model="gemini-3.5-flash-lite",
            model_version="2025-05",
            prompt_version=IMAGE_PROMPT_VERSION,
            settings_hash=settings_h,
            payload_json=img09.model_dump(),
        )
        cache.put(
            checksum_sha256=a11.checksum_sha256 or "",
            media_type="image",
            provider="google-gemini",
            model="gemini-3.5-flash-lite",
            model_version="2025-05",
            prompt_version=IMAGE_PROMPT_VERSION,
            settings_hash=settings_h,
            payload_json=img11.model_dump(),
        )

        # Provider is None -> guaranteed zero live API calls; CreativeEvidenceBridge must still read cache!
        svc = CreativeEvidenceService(inventory=inv, provider=None, cache=cache)
        assembler_cached = CaseDossierAssembler(engine, creative_service=svc, allow_live_provider=False)
        d132_cached = assembler_cached.build_dossier("case_132")
        by_ad = {o.ad_id: o for o in d132_cached.client_options if o.scope_owned_by_case and o.scope_eligible}
        assert by_ad["ad_09"].fundable_after_restrictions is True
        assert by_ad["ad_09"].restrictions[0].resolution_status == "resolved_compliant"
        assert by_ad["ad_11"].fundable_after_restrictions is False
        assert by_ad["ad_11"].restrictions[0].resolution_status == "resolved_non_compliant"
        assert d132_cached.creative_summaries["ad_09"].analysis_status == "analyzed_cached"


def test_restriction_categories_temporal_cutoff_and_multi_ad_scope_support() -> None:
    """Verify typed restriction categories, as_of filtering of ad_limits, and multi-ad scope preservation."""
    engine = MarketingDataEngine.from_repo_root()
    assembler = CaseDossierAssembler(engine)

    # Multi-ad scope support: sample case_16 scope_93 and case_26 scope_70 preserve multiple compliant candidates
    d16 = assembler.build_dossier("case_16", include_sample=True)
    scope93_opts = [
        o for o in d16.client_options
        if o.scope_id == "scope_93"
        and o.fundable_after_restrictions
        and o.secondary_meets_limit is True
    ]
    assert {o.ad_id for o in scope93_opts} == {"ad_69", "ad_70"}

    d26 = assembler.build_dossier("case_26", include_sample=True)
    scope70_opts = [
        o for o in d26.client_options
        if o.scope_id == "scope_70"
        and o.fundable_after_restrictions
        and o.secondary_meets_limit is True
    ]
    assert {o.ad_id for o in scope70_opts} == {"ad_120", "ad_117"}

    # Hard funding zero-cap restriction (case_62) and positive local non-transferable restriction (case_115)
    d62 = assembler.build_dossier("case_62")
    assert any(
        r.restriction_type == "hard_funding"
        and r.resolution_status == "resolved_blocked"
        and r.blocks_fundability
        and r.allows_cross_scope_transfer is False
        for r in d62.restrictions
    )
    d115 = assembler.build_dossier("case_115")
    assert any(
        r.restriction_type == "placement_slot" and r.allows_cross_scope_transfer is False
        for r in d115.restrictions
    )

    # All active restrictions respect request.as_of cutoff (reported_on <= as_of and effective_on <= as_of)
    for cid in ("case_50", "case_62", "case_63", "case_103", "case_138", "case_433"):
        d = assembler.build_dossier(cid)
        for rec in d.restrictions:
            if rec.reported_on:
                assert rec.reported_on <= d.as_of
            if rec.effective_on:
                assert rec.effective_on <= d.as_of


def test_all_500_scored_requests_and_37_samples_build_integrated_dossiers() -> None:
    """All 500 scored requests and 37 samples assemble IntegratedCaseDossiers cleanly with zero API calls."""
    engine = MarketingDataEngine.from_repo_root()
    assembler = CaseDossierAssembler(engine, allow_live_provider=False)

    scored = engine.load_scored_requests()
    assert len(scored) == 500
    for req in scored:
        dossier = assembler.build_dossier(req)
        assert dossier.case_id == req.case_id
        assert dossier.is_economic_formula_complete is True
        # No peer option may ever be marked fundable
        assert all(not p.fundable_after_restrictions for p in dossier.peer_benchmarks)
        # All active restrictions must strictly honor as_of cutoffs
        for rec in dossier.restrictions:
            if rec.reported_on:
                assert rec.reported_on <= req.as_of
            if rec.effective_on:
                assert rec.effective_on <= req.as_of

    samples = engine.load_sample_requests()
    assert len(samples) == 37
    for req in samples:
        dossier = assembler.build_dossier(req)
        assert dossier.case_id == req.case_id
        assert all(not p.fundable_after_restrictions for p in dossier.peer_benchmarks)
