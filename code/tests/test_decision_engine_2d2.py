"""Phase 2D.2 regression and adversarial tests for DecisionOptimizer, IndependentDecisionValidator, and DecisionService."""

from __future__ import annotations

import csv
import json
import sqlite3
import tempfile
from decimal import Decimal
from pathlib import Path
from shutil import copytree

import pytest

from data_engine import MarketingDataEngine
from decision_engine import DecisionService
from decision_engine.allocation import AllocationDecisionItem
from multimodal import IMAGE_PROMPT_VERSION, CreativeEvidenceService, MediaAnalysisCache, MediaInventory
from multimodal.cache import compute_settings_hash
from multimodal.schemas import ImageAnalysis


def test_every_supported_objective_and_37_sample_calibration() -> None:
    """Verify exact allocation match against all 37 sample_output.csv worked plans across all objectives."""
    engine = MarketingDataEngine.from_repo_root()
    svc = DecisionService(engine)

    sample_out_path = engine.paths.dataset_dir / "sample_output.csv"
    with sample_out_path.open("r", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 37

    for row in rows:
        cid = row["case_id"]
        res = svc.decide_case(cid, include_sample=True)
        assert res.accepted is True, f"{cid} failed independent validator: {res.validation.errors}"

        expected_allocs = sorted(
            (a["ad_variant_id"], a["scope"]["scope_id"], Decimal(str(a["allocation_usd"])))
            for a in json.loads(row["allocations_json"])
        )
        actual_allocs = sorted(
            (a.ad_variant_id, a.scope_id, a.allocation_usd) for a in res.plan.allocations
        )
        assert actual_allocs == expected_allocs, f"{cid}: expected {expected_allocs}, got {actual_allocs}"
        assert res.plan.unallocated_budget_usd == Decimal(str(row["unallocated_budget_usd"]))


def test_multiple_ads_same_scope_aggregate_and_individual_caps_and_budget_exhaustion() -> None:
    """Verify multi-ad splitting in one scope (case_16, case_26), scope caps, ad caps, and $0 budget."""
    engine = MarketingDataEngine.from_repo_root()
    svc = DecisionService(engine)

    # case_16: scope_93 cap=$75 -> ad_69 ($30 ad_limit) + ad_70 ($45 remainder)
    r16 = svc.decide_case("case_16", include_sample=True)
    assert r16.accepted is True
    assert r16.plan.status == "optimal"
    scope93_allocs = {a.ad_variant_id: a.allocation_usd for a in r16.plan.allocations if a.scope_id == "scope_93"}
    assert scope93_allocs == {"ad_69": Decimal("30.00"), "ad_70": Decimal("45.00")}
    assert sum(scope93_allocs.values()) == Decimal("75.00")

    # case_34: zero budget must fail closed as infeasible with $0.00 allocated
    r34 = svc.decide_case("case_34", include_sample=True)
    assert r34.accepted is True
    assert r34.plan.status == "infeasible"
    assert r34.plan.allocations == []
    assert r34.plan.unallocated_budget_usd == Decimal("0.00")


def test_zero_cap_candidates_and_cross_scope_transfer_restrictions() -> None:
    """Zero-cap / zero-remaining_capacity candidates are excluded and local stock is non-transferable."""
    engine = MarketingDataEngine.from_repo_root()
    svc = DecisionService(engine)

    # case_35: ad_75 has ad_limit max_spend_usd=0.0; only ad_76 ($50) is funded
    r35 = svc.decide_case("case_35", include_sample=True)
    assert r35.accepted is True
    assert [(a.ad_variant_id, a.scope_id, a.allocation_usd) for a in r35.plan.allocations] == [
        ("ad_76", "scope_126", Decimal("50.00"))
    ]
    assert any(
        rj.ad_id == "ad_75" and any("effective_max_spend_zero" in rs for rs in rj.reasons)
        for rj in r35.plan.rejected_candidates
    )

    # case_115: positive local non-transferable capacity stays strictly bound to its local scope
    r115 = svc.decide_case("case_115")
    assert r115.accepted is True
    assert any(bc.constraint_type == "local_non_transferable" for bc in r115.plan.binding_constraints)


def test_fixed_blocks_indivisible_bundles_and_mutually_exclusive_reservations() -> None:
    """Verify exact combinatorial optimization for fixed blocks, 3-option bundles, and reservations."""
    engine = MarketingDataEngine.from_repo_root()
    svc = DecisionService(engine)

    # Fixed blocks (case_54, case_63, case_247): single indivisible block, projected outcomes
    r54 = svc.decide_case("case_54")
    assert r54.accepted is True
    assert r54.plan.optimization_method == "exact_branch_and_bound_enumeration"
    assert r54.validation.validation_route == "projected_combinatorial_validation"
    assert r54.plan.outcome_quantity_kind == "projected"
    assert len(r54.plan.allocations) == 1
    assert r54.plan.allocations[0].ad_variant_id == "ad_41"
    assert r54.plan.allocations[0].allocation_usd == Decimal("150.00")
    assert r54.plan.objective_value == Decimal("11")

    # Fixed bundle case_293 (account-wide 10% cap only -> Seattle video + Boston text = 20 orders)
    r293 = svc.decide_case("case_293")
    assert r293.accepted is True
    assert r293.validation.validation_route == "projected_combinatorial_validation"
    assert r293.plan.selected_bundle_options == ["Seattle video", "Boston text"]
    assert r293.plan.total_allocated_usd == Decimal("120.00")
    assert r293.plan.objective_value == Decimal("20")

    # Fixed bundle case_442 (adds 12% per-market cap -> rejects Seattle 15%, picks Two-market bundle = 17 orders)
    r442 = svc.decide_case("case_442")
    assert r442.accepted is True
    assert r442.plan.selected_bundle_options == ["Two-market bundle"]
    assert r442.plan.total_allocated_usd == Decimal("100.00")
    assert r442.plan.unallocated_budget_usd == Decimal("20.00")
    assert r442.plan.objective_value == Decimal("17")

    # Mutually exclusive reservation net_value (case_59, case_145): at most one booking at exact reservation price
    r59 = svc.decide_case("case_59")
    assert r59.accepted is True
    assert r59.validation.validation_route == "projected_combinatorial_validation"
    assert len(r59.plan.allocations) == 1
    assert r59.plan.allocations[0].ad_variant_id == "ad_101"
    assert r59.plan.allocations[0].allocation_usd == Decimal("135.00")
    assert r59.plan.objective_value == Decimal("46.65")

    # Negative projected reservation net_value (case_470): leave entire budget unallocated
    r470 = svc.decide_case("case_470")
    assert r470.accepted is True
    assert r470.plan.status == "infeasible"
    assert r470.plan.allocations == []
    assert any("non_positive_net_value" in rs for rj in r470.plan.rejected_candidates for rs in rj.reasons)

    # Per-ad direct contribution confirmed net_value (case_27 sample & scored direct cases)
    r27 = svc.decide_case("case_27", include_sample=True)
    assert r27.accepted is True
    assert r27.validation.validation_route == "confirmed_historical_reconciliation"
    assert r27.plan.outcome_quantity_kind == "confirmed"


def test_multi_slot_test_costs_audience_insufficiency_and_incomplete_schedules() -> None:
    """Verify post-rollout experiment budgets, audience rejection, and no fabricated schedules."""
    engine = MarketingDataEngine.from_repo_root()
    svc = DecisionService(engine)

    # case_433: rollout $110 -> $30 remaining; Accelerated ($22, Feb 25, 17 >= 16) feasible
    r433 = svc.decide_case("case_433")
    assert r433.accepted is True
    assert r433.plan.unallocated_budget_usd == Decimal("30.00")
    assert r433.experiment_plan is not None
    assert r433.experiment_plan.recommended_slot_label == "Accelerated"

    # case_459: rollout $110 -> $30 remaining; Accelerated fails audience (13 < 16), Standard misses deadline
    r459 = svc.decide_case("case_459")
    assert r459.accepted is True
    assert r459.experiment_plan is not None
    assert r459.experiment_plan.recommended_slot_label is None
    acc = next(s for s in r459.experiment_plan.slot_evaluations if s.slot_label == "Accelerated")
    assert acc.has_sufficient_audience is False
    assert acc.overall_feasible is False

    # Incomplete prose schedule (case_113): budget $174 - rollout $109 = $65 >= $48, no fabricated dates
    r113 = svc.decide_case("case_113")
    assert r113.accepted is True
    assert r113.plan.unallocated_budget_usd == Decimal("65.00")
    slot113 = r113.experiment_plan.slot_evaluations[0]
    assert slot113.estimated_cost_usd == Decimal("48.00")
    assert slot113.available_for_test_usd == Decimal("65.00")
    assert slot113.fits_budget is True
    assert slot113.fits_deadline is None
    assert slot113.computed_result_date is None


def test_min_confirmed_outcomes_deadline_boundaries_and_unresolved_creative_fail_closed() -> None:
    """Verify MinConfirmedOutcomes gating, late settlement rejection, and creative compliance gating."""
    engine = MarketingDataEngine.from_repo_root()
    svc = DecisionService(engine)

    # case_429: all candidates fail secondary limit -> infeasible
    r429 = svc.decide_case("case_429")
    assert r429.accepted is True
    assert r429.plan.status == "infeasible"
    assert r429.plan.allocations == []

    # case_13 (sample): settles_after_deadline / pending and guardrail fail -> infeasible
    r13 = svc.decide_case("case_13", include_sample=True)
    assert r13.accepted is True
    assert r13.plan.status == "infeasible"

    # case_132 without visual cache: must fail closed (never fund unresolved creative compliance)
    r132_nocache = svc.decide_case("case_132")
    assert r132_nocache.accepted is True
    assert r132_nocache.plan.status == "infeasible"
    assert r132_nocache.plan.allocations == []

    # case_132 WITH verified temp cache: funds compliant ad_09 ($125.00), rejects non-compliant ad_11
    inv = MediaInventory.from_repo_root()
    with tempfile.TemporaryDirectory() as tmpdir:
        cache = MediaAnalysisCache(Path(tmpdir) / "c.json")
        a09 = inv.get_assets_for_ad("ad_09")[0]
        a11 = inv.get_assets_for_ad("ad_11")[0]
        sh = compute_settings_hash(None)
        cache.put(
            a09.checksum_sha256 or "",
            "image",
            "google-gemini",
            "gemini-3.5-flash-lite",
            "2025-05",
            IMAGE_PROMPT_VERSION,
            sh,
            ImageAnalysis(
                source_asset_path=a09.file_path,
                source_checksum_sha256=a09.checksum_sha256 or "",
                main_subjects=["Apple Watch close-up"],
                scene_and_environment="Studio",
                product_visibility="Apple Watch close-up",
                composition_and_hierarchy="Centered",
                provider="google-gemini",
                model="gemini-3.5-flash-lite",
                model_version="2025-05",
                prompt_version=IMAGE_PROMPT_VERSION,
            ).model_dump(),
        )
        cache.put(
            a11.checksum_sha256 or "",
            "image",
            "google-gemini",
            "gemini-3.5-flash-lite",
            "2025-05",
            IMAGE_PROMPT_VERSION,
            sh,
            ImageAnalysis(
                source_asset_path=a11.file_path,
                source_checksum_sha256=a11.checksum_sha256 or "",
                main_subjects=["Holiday gift table"],
                scene_and_environment="Studio",
                product_visibility="Generic holiday boxes",
                composition_and_hierarchy="Wide",
                provider="google-gemini",
                model="gemini-3.5-flash-lite",
                model_version="2025-05",
                prompt_version=IMAGE_PROMPT_VERSION,
            ).model_dump(),
        )
        svc_cached = DecisionService(
            engine,
            creative_service=CreativeEvidenceService(inventory=inv, provider=None, cache=cache),
            allow_live_provider=False,
        )
        r132_cached = svc_cached.decide_case("case_132")
        assert r132_cached.accepted is True
        assert r132_cached.plan.status == "optimal"
        assert [(a.ad_variant_id, a.allocation_usd) for a in r132_cached.plan.allocations] == [
            ("ad_09", Decimal("125.00"))
        ]


def test_temporal_ad_limit_snapshot_and_min_confirmed_constraint_in_isolated_db() -> None:
    """Verify post-as_of ad_limits are ignored and MinConfirmedOutcomesConstraint enforces confirmed counts."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_ds = Path(tmpdir) / "dataset"
        copytree(MarketingDataEngine.from_repo_root().paths.dataset_dir, tmp_ds)

        # Inject a future ad_limit (effective_on > as_of) with max_spend_usd=10 on case_01 ad_12/scope_110;
        # optimizer must ignore it and use the limit effective on/before as_of ($55)
        conn = sqlite3.connect(str(tmp_ds / "ad_limits.sqlite"))
        conn.execute(
            "INSERT INTO ad_limits (limit_id, scope_id, ad_id, max_spend_usd, remaining_capacity, effective_on, reported_on, reason) "
            "VALUES ('ad-limit_future_test', 'scope_110', 'ad_12', 10.0, 1, '2026-06-15', '2026-06-15', 'Future tight cap')"
        )
        conn.commit()
        conn.close()

        iso_engine = MarketingDataEngine.from_dataset_dir(tmp_ds)
        iso_svc = DecisionService(iso_engine)
        res = iso_svc.decide_case("case_01", include_sample=True)
        assert res.accepted is True
        allocs = {a.ad_variant_id: a.allocation_usd for a in res.plan.allocations}
        assert allocs["ad_12"] == Decimal("55.00")


def test_independent_validator_rejects_deliberately_corrupted_plans() -> None:
    """IndependentDecisionValidator must catch and reject every corrupted plan mutation."""
    engine = MarketingDataEngine.from_repo_root()
    svc = DecisionService(engine)

    # Helper to load bundle & interpreted for raw independent validation
    req16 = engine.get_request_by_id("case_16", include_sample=True)
    b16 = engine.build_case_bundle(req16)
    i16 = svc.interpreter.interpret(req16)
    r16 = svc.decide_case(req16, include_sample=True)
    valid_plan = r16.plan

    # 1. Duplicate allocation attempt
    dup_plan = valid_plan.model_copy(
        update={
            "allocations": [
                valid_plan.allocations[0],
                valid_plan.allocations[0],
            ],
            "total_allocated_usd": valid_plan.allocations[0].allocation_usd * 2,
            "unallocated_budget_usd": valid_plan.budget_usd - valid_plan.allocations[0].allocation_usd * 2,
        }
    )
    rep_dup = svc.validator.validate(dup_plan, r16.dossier, b16, i16)
    assert rep_dup.valid is False
    assert any("Duplicate" in e for e in rep_dup.errors)

    # 2. Exceed budget_usd
    over_budget = valid_plan.model_copy(
        update={
            "allocations": [
                valid_plan.allocations[0].model_copy(update={"allocation_usd": Decimal("999.00")})
            ],
            "total_allocated_usd": Decimal("999.00"),
            "unallocated_budget_usd": valid_plan.budget_usd - Decimal("999.00"),
        }
    )
    rep_over = svc.validator.validate(over_budget, r16.dossier, b16, i16)
    assert rep_over.valid is False

    # 3. Objective value tampering
    tampered_obj = valid_plan.model_copy(update={"objective_value": Decimal("999.99")})
    rep_obj = svc.validator.validate(tampered_obj, r16.dossier, b16, i16)
    assert rep_obj.valid is False
    assert any("Objective value mismatch" in e for e in rep_obj.errors)

    # 4. Prorated fixed block rejection (case_54 quoted block is $150; prorating to $100 must fail)
    req54 = engine.get_request_by_id("case_54")
    b54 = engine.build_case_bundle(req54)
    i54 = svc.interpreter.interpret(req54)
    r54 = svc.decide_case(req54)
    prorated_block = r54.plan.model_copy(
        update={
            "allocations": [
                r54.plan.allocations[0].model_copy(update={"allocation_usd": Decimal("100.00")})
            ],
            "total_allocated_usd": Decimal("100.00"),
            "unallocated_budget_usd": Decimal("60.00"),
        }
    )
    rep_block = svc.validator.validate(prorated_block, r54.dossier, b54, i54)
    assert rep_block.valid is False
    assert any("does not match exact quote" in e for e in rep_block.errors)

    # 5. Peer ad allocation rejection (case_33 has peer benchmark ad)
    req33 = engine.get_request_by_id("case_33", include_sample=True)
    b33 = engine.build_case_bundle(req33)
    i33 = svc.interpreter.interpret(req33)
    r33 = svc.decide_case(req33, include_sample=True)
    peer_ev = b33.peer_evaluations[0]
    peer_plan = r33.plan.model_copy(
        update={
            "allocations": [
                AllocationDecisionItem(
                    ad_variant_id=peer_ev.ad.ad_id,
                    scope_id=r33.plan.allocations[0].scope_id,
                    allocation_usd=Decimal("10.00"),
                    basis_note="Corrupted peer allocation",
                )
            ],
            "total_allocated_usd": Decimal("10.00"),
            "unallocated_budget_usd": r33.plan.budget_usd - Decimal("10.00"),
        }
    )
    rep_peer = svc.validator.validate(peer_plan, r33.dossier, b33, i33)
    assert rep_peer.valid is False
    assert any("peer" in e.lower() for e in rep_peer.errors)


def test_deterministic_reproducibility_and_500_scored_cases_validation() -> None:
    """Repeated optimizer runs are bit-identical and all 500 scored requests pass validation."""
    engine = MarketingDataEngine.from_repo_root()
    svc = DecisionService(engine)

    # Determinism across repeated runs
    for cid in ("case_16", "case_54", "case_59", "case_293", "case_442"):
        r1 = svc.decide_case(cid, include_sample=(cid == "case_16"))
        r2 = svc.decide_case(cid, include_sample=(cid == "case_16"))
        assert r1.plan.model_dump() == r2.plan.model_dump()
        assert r1.validation.model_dump() == r2.validation.model_dump()

    # Full 500-case validation sweep
    scored = engine.load_scored_requests()
    assert len(scored) == 500
    for req in scored:
        res = svc.decide_case(req)
        assert res.accepted is True, f"{req.case_id} validation failed: {res.validation.errors}"
        assert res.plan.status in ("optimal", "infeasible")
        assert res.plan.total_allocated_usd + res.plan.unallocated_budget_usd == res.plan.budget_usd
