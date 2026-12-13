"""Comprehensive pytest suite for the Phase 1 deterministic marketing data engine."""

from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path

import pytest

from data_engine import (
    AllocationCandidate,
    MarketingDataEngine,
    MarketingRequest,
)
from data_engine.budget import compute_capacity_summary, reconcile_allocations
from data_engine.metrics import (
    compute_primary_metric,
    compute_secondary_metric,
    evaluate_secondary_guardrail,
)
from data_engine.models import (
    AdCreative,
    AdLimit,
    CaseScope,
    DeliveryRecord,
    SecondaryReport,
)


def _create_synthetic_dataset(root: Path) -> Path:
    """Create a minimal synthetic dataset directory for isolated unit tests."""
    ds = root / "dataset"
    briefs_dir = ds / "campaign_briefs"
    briefs_dir.mkdir(parents=True, exist_ok=True)
    (ds / "media").mkdir(parents=True, exist_ok=True)

    (briefs_dir / "demo.md").write_text(
        "# Demo · Launch Product\n\n"
        "- **Campaign ID** `campaign_demo`\n\n"
        "## What the campaign is about\n\n"
        "Drive qualified purchases.\n\n"
        "## Success criteria\n\n"
        "- **Primary metric** Cost per purchase.\n"
        "- **Qualifying outcome** One fulfilled purchase.\n\n"
        "## Budget\n\n"
        "- **Total budget** USD 500.\n"
        "- **Testing allowance** Up to USD 200 of the total.\n"
        "- **Decision deadline** Within 48 hours of cutoff.\n",
        encoding="utf-8",
    )

    with (ds / "marketing_requests.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "case_id", "campaign_id", "question", "as_of", "decision_deadline",
            "budget_usd", "objective", "success_event", "outcome_value_usd",
            "incentive_cost_usd", "secondary_metric", "secondary_operator",
            "secondary_limit_pct",
        ])
        writer.writerow([
            "case_syn_1", "campaign_demo", "Allocate budget safely.",
            "2026-05-10", "2026-05-12", "150", "cost_per_outcome",
            "fulfilled_order", "", "", "return_rate", "<=", "10",
        ])

    with (ds / "sample_marketing_requests.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "case_id", "campaign_id", "question", "as_of", "decision_deadline",
            "budget_usd", "objective", "success_event", "outcome_value_usd",
            "incentive_cost_usd", "secondary_metric", "secondary_operator",
            "secondary_limit_pct",
        ])

    # ads.sqlite
    with sqlite3.connect(ds / "ads.sqlite") as conn:
        conn.execute("""
            CREATE TABLE ads (
                ad_id TEXT PRIMARY KEY NOT NULL,
                campaign_id TEXT NOT NULL,
                ad_copy TEXT,
                cta TEXT,
                media_path TEXT NOT NULL DEFAULT '',
                ad_source TEXT NOT NULL CHECK (ad_source IN ('campaign','peer')),
                brand TEXT NOT NULL
            )
        """)
        conn.executemany(
            "INSERT INTO ads VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                ("ad_c1", "campaign_demo", "Buy now", "Shop", "media/a.jpg\nmedia/b.jpg", "campaign", "Demo"),
                ("ad_c2", "campaign_demo", "Fast shipping", "Shop", "", "campaign", "Demo"),
                ("ad_p1", "campaign_demo", "Peer offer", "Buy", "media/p.jpg", "peer", "PeerBrand"),
            ],
        )

    # case_scopes.sqlite
    with sqlite3.connect(ds / "case_scopes.sqlite") as conn:
        conn.execute("""
            CREATE TABLE case_scopes (
                scope_id TEXT PRIMARY KEY NOT NULL,
                case_id TEXT,
                country TEXT NOT NULL,
                region TEXT,
                audience TEXT NOT NULL,
                platform TEXT NOT NULL,
                channel TEXT NOT NULL,
                device TEXT,
                os TEXT,
                language TEXT,
                age_band TEXT,
                eligible INTEGER,
                max_spend_usd REAL
            )
        """)
        conn.executemany(
            "INSERT INTO case_scopes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                ("scope_elig", "case_syn_1", "US", "East", "buyers", "Facebook", "facebook_feed", "mobile", "iOS", "en-US", "25-44", 1, 100.0),
                ("scope_inelig", "case_syn_1", "US", "West", "buyers", "Facebook", "facebook_feed", "mobile", "iOS", "en-US", "25-44", 0, None),
                ("scope_peer", None, "US", "National", "peer audience", "Instagram", "instagram_feed", "mobile", "iOS", "en-US", "18+", None, None),
            ],
        )

    # delivery_report.sqlite
    with sqlite3.connect(ds / "delivery_report.sqlite") as conn:
        conn.execute("""
            CREATE TABLE delivery_report (
                delivery_id TEXT PRIMARY KEY NOT NULL,
                scope_id TEXT NOT NULL,
                delivery_date TEXT NOT NULL,
                impressions INTEGER NOT NULL,
                clicks INTEGER NOT NULL,
                interactions INTEGER,
                video_starts INTEGER,
                spend_usd REAL NOT NULL,
                ad_id TEXT NOT NULL
            )
        """)
        conn.executemany(
            "INSERT INTO delivery_report VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                ("del_1", "scope_elig", "2026-05-01", 1000, 50, 60, None, 40.0, "ad_c1"),
                ("del_2", "scope_elig", "2026-05-03", 1000, 50, 70, None, 60.0, "ad_c1"),
                ("del_3", "scope_elig", "2026-05-02", 800, 30, 35, None, 50.0, "ad_c2"),
                ("del_inelig", "scope_inelig", "2026-05-02", 900, 40, 45, None, 30.0, "ad_c1"),
                ("del_peer", "scope_peer", "2026-05-02", 1200, 60, 75, None, 55.0, "ad_p1"),
            ],
        )

    # outcome_reports.sqlite (includes snapshot revision + post-cutoff leak + pending)
    with sqlite3.connect(ds / "outcome_reports.sqlite") as conn:
        conn.execute("""
            CREATE TABLE outcome_reports (
                report_id TEXT PRIMARY KEY NOT NULL,
                delivery_id TEXT NOT NULL,
                event TEXT NOT NULL,
                stage TEXT NOT NULL,
                count INTEGER,
                reported_on TEXT NOT NULL,
                settles_on TEXT,
                measurement_definition TEXT
            )
        """)
        conn.executemany(
            "INSERT INTO outcome_reports VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                # del_1: initial pending -> settled on 2026-05-08 -> post-cutoff revision on 2026-05-12
                ("or_1a", "del_1", "fulfilled_order", "outcome", None, "2026-05-04", "2026-05-08", None),
                ("or_1b", "del_1", "fulfilled_order", "outcome", 4, "2026-05-08", None, None),
                ("or_1_leak", "del_1", "fulfilled_order", "outcome", 99, "2026-05-12", None, None),
                # del_2: settled 6 by 2026-05-09 (pooled with del_1 -> spend 100, outcomes 10)
                ("or_2", "del_2", "fulfilled_order", "outcome", 6, "2026-05-09", None, None),
                # del_3: pending at cutoff 2026-05-10, settled later on 2026-05-11
                ("or_3_pend", "del_3", "fulfilled_order", "outcome", None, "2026-05-09", "2026-05-11", None),
                ("or_3_leak", "del_3", "fulfilled_order", "outcome", 10, "2026-05-11", None, None),
                # ineligible & peer
                ("or_inelig", "del_inelig", "fulfilled_order", "outcome", 15, "2026-05-08", None, None),
                ("or_peer", "del_peer", "fulfilled_order", "outcome", 20, "2026-05-08", None, None),
            ],
        )

    # secondary_reports.sqlite
    with sqlite3.connect(ds / "secondary_reports.sqlite") as conn:
        conn.execute("""
            CREATE TABLE secondary_reports (
                report_id TEXT PRIMARY KEY NOT NULL,
                delivery_id TEXT NOT NULL,
                metric TEXT NOT NULL,
                numerator INTEGER,
                denominator INTEGER,
                window_days INTEGER NOT NULL,
                reported_on TEXT NOT NULL,
                settles_on TEXT
            )
        """)
        conn.executemany(
            "INSERT INTO secondary_reports VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                # del_1: 1/10, del_2: 1/10 -> pooled 2/20 = 10.0% (inclusive <= 10% pass)
                ("sr_1", "del_1", "return_rate", 1, 10, 7, "2026-05-09", None),
                ("sr_2", "del_2", "return_rate", 1, 10, 7, "2026-05-10", None),
                ("sr_2_leak", "del_2", "return_rate", 9, 10, 7, "2026-05-11", None),
                # del_3: pending at cutoff
                ("sr_3_pend", "del_3", "return_rate", None, 12, 7, "2026-05-09", "2026-05-12"),
                ("sr_inelig", "del_inelig", "return_rate", 0, 15, 7, "2026-05-09", None),
                ("sr_peer", "del_peer", "return_rate", 0, 20, 7, "2026-05-09", None),
            ],
        )

    # ad_limits.sqlite (tests both reported_on <= as_of and effective_on <= as_of)
    with sqlite3.connect(ds / "ad_limits.sqlite") as conn:
        conn.execute("""
            CREATE TABLE ad_limits (
                limit_id TEXT PRIMARY KEY NOT NULL,
                scope_id TEXT NOT NULL,
                ad_id TEXT NOT NULL,
                max_spend_usd REAL,
                remaining_capacity INTEGER,
                effective_on TEXT NOT NULL,
                reported_on TEXT NOT NULL,
                reason TEXT NOT NULL
            )
        """)
        conn.executemany(
            "INSERT INTO ad_limits VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                ("lim_old", "scope_elig", "ad_c1", 90.0, None, "2026-05-05", "2026-05-05", "Initial cap"),
                ("lim_cur", "scope_elig", "ad_c1", 80.0, 10, "2026-05-09", "2026-05-09", "Updated cap"),
                # effective_on > as_of -> MUST be ignored even though reported_on <= as_of
                ("lim_future_eff", "scope_elig", "ad_c1", 20.0, 2, "2026-05-12", "2026-05-09", "Future effective"),
                # reported_on > as_of -> MUST be ignored
                ("lim_future_rep", "scope_elig", "ad_c1", 10.0, 1, "2026-05-09", "2026-05-12", "Future reported"),
            ],
        )

    # ab_tests.sqlite
    with sqlite3.connect(ds / "ab_tests.sqlite") as conn:
        conn.execute("""
            CREATE TABLE ab_tests (
                comparison_id TEXT NOT NULL,
                arm_id TEXT NOT NULL,
                delivery_id TEXT NOT NULL,
                assignment_method TEXT NOT NULL,
                changed_element TEXT NOT NULL,
                held_fixed TEXT NOT NULL,
                reported_on TEXT NOT NULL,
                PRIMARY KEY (comparison_id, arm_id, delivery_id)
            )
        """)
        conn.executemany(
            "INSERT INTO ab_tests VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                ("ab_1", "arm_01", "del_1", "random", "copy A", "audience", "2026-05-10"),
                ("ab_1", "arm_02", "del_3", "random", "copy B", "audience", "2026-05-10"),
            ],
        )

    # video_segment_metrics.sqlite
    with sqlite3.connect(ds / "video_segment_metrics.sqlite") as conn:
        conn.execute("""
            CREATE TABLE video_segment_metrics (
                segment_report_id TEXT PRIMARY KEY NOT NULL,
                delivery_id TEXT NOT NULL,
                segment_start_ms INTEGER NOT NULL,
                segment_end_ms INTEGER NOT NULL,
                playbacks_at_start INTEGER NOT NULL,
                playbacks_at_end INTEGER NOT NULL,
                cta_clicks INTEGER,
                reported_on TEXT NOT NULL
            )
        """)
        conn.executemany(
            "INSERT INTO video_segment_metrics VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                ("vs_1", "del_1", 0, 3000, 500, 400, 12, "2026-05-05"),
                ("vs_future", "del_1", 3000, 6000, 400, 300, 99, "2026-05-15"),
            ],
        )

    return ds


def test_temporal_cutoff_latest_snapshots_and_joins(tmp_path: Path) -> None:
    """Verify joins, as_of cutoff filtering, latest snapshots, and pending handling."""
    ds = _create_synthetic_dataset(tmp_path)
    engine = MarketingDataEngine.from_dataset_dir(ds)
    req = engine.get_request_by_id("case_syn_1", include_sample=False)
    bundle = engine.build_case_bundle(req)

    assert bundle.brief is not None
    assert bundle.brief.campaign_id == "campaign_demo"
    assert len(bundle.client_scopes) == 2

    eval_map = {(e.ad.ad_id, e.scope.scope_id): e for e in bundle.client_evaluations}

    # ad_c1 in scope_elig pools del_1 + del_2, ignores post-cutoff or_1_leak & sr_2_leak
    ev_c1 = eval_map[("ad_c1", "scope_elig")]
    assert ev_c1.ad.media_files == ("media/a.jpg", "media/b.jpg")
    assert ev_c1.spend_usd == 100.0
    assert ev_c1.qualifying_outcomes == 10
    assert ev_c1.primary.value == 10.0
    assert ev_c1.primary.status == "confirmed"
    assert ev_c1.secondary.value == 10.0
    assert ev_c1.secondary.status == "confirmed"
    assert ev_c1.secondary.meets_limit is True  # inclusive <= 10.0%
    assert ev_c1.ad_limit is not None
    assert ev_c1.ad_limit.limit_id == "lim_cur"
    assert ev_c1.capacity.effective_max_spend_usd == 80.0
    assert "or_1b" in ev_c1.source_ids
    assert "or_1_leak" not in ev_c1.source_ids
    assert "lim_future_eff" not in ev_c1.source_ids
    assert "lim_future_rep" not in ev_c1.source_ids
    assert [v.segment_report_id for v in ev_c1.video_segments] == ["vs_1"]

    # ad_c2 in scope_elig is pending at cutoff (not treated as zero!)
    ev_c2 = eval_map[("ad_c2", "scope_elig")]
    assert ev_c2.qualifying_outcomes is None
    assert ev_c2.primary.status == "pending"
    assert ev_c2.primary.value is None
    assert ev_c2.secondary.status == "pending"
    assert ev_c2.secondary.value is None
    assert ev_c2.secondary.meets_limit is None

    # Ineligible scope and peer ad are excluded from funding
    ev_inelig = eval_map[("ad_c1", "scope_inelig")]
    assert ev_inelig.capacity.fundable is False
    assert "ineligible_scope" in ev_inelig.capacity.ineligible_reasons

    assert len(bundle.peer_evaluations) == 1
    assert bundle.peer_evaluations[0].ad.is_peer is True
    assert bundle.peer_evaluations[0].capacity.fundable is False
    assert "peer_ad_excluded" in bundle.peer_evaluations[0].capacity.ineligible_reasons

    # A/B test retrieved cleanly
    assert len(bundle.ab_tests) == 1
    assert bundle.ab_tests[0].comparison_id == "ab_1"


def test_secondary_guardrail_inclusive_operators() -> None:
    """Verify both <= and >= inclusive secondary guardrail comparisons."""
    assert evaluate_secondary_guardrail(10.0, "<=", 10.0) is True
    assert evaluate_secondary_guardrail(10.01, "<=", 10.0) is False
    assert evaluate_secondary_guardrail(94.0, ">=", 94.0) is True
    assert evaluate_secondary_guardrail(93.99, ">=", 94.0) is False


def test_secondary_zero_denominator_is_unavailable() -> None:
    """Ensure zero denominator returns unavailable with meets_limit=None."""
    req = MarketingRequest(
        case_id="c1", campaign_id="camp", question="", as_of="2026-05-10",
        decision_deadline="2026-05-12", budget_usd=100.0, objective="cost_per_outcome",
        success_event="order", outcome_value_usd=None, incentive_cost_usd=None,
        secondary_metric="ret", secondary_operator="<=", secondary_limit_pct=10.0,
    )
    delivs = [DeliveryRecord("d1", "s1", "2026-05-01", 100, 10, None, None, 20.0, "a1")]
    sec, _ = compute_secondary_metric(
        req,
        delivs,
        {("d1", "ret"): SecondaryReport("sr1", "d1", "ret", 0, 0, 7, "2026-05-05", None)},
    )
    assert sec.status == "unavailable"
    assert sec.value is None
    assert sec.meets_limit is None


def test_primary_objectives_and_missing_economic_terms() -> None:
    """Test cost_per_outcome, max_confirmed_outcomes, and net_value without inventing terms."""
    base_kwargs = dict(
        case_id="c1", campaign_id="camp", question="Signed term $25 in question",
        as_of="2026-05-10", decision_deadline="2026-05-12", budget_usd=100.0,
        success_event="order", secondary_metric="ret", secondary_operator="<=",
        secondary_limit_pct=10.0,
    )

    # net_value with explicit outcome_value_usd and incentive_cost_usd
    req_nv = MarketingRequest(
        **base_kwargs, objective="net_value", outcome_value_usd=30.0, incentive_cost_usd=2.0
    )
    res_nv = compute_primary_metric(req_nv, spend_usd=50.0, qualifying_outcomes=10, outcomes_status="confirmed")
    assert res_nv.value == 230.0  # 10 * (30 - 2) - 50
    assert res_nv.status == "confirmed"

    # net_value with missing outcome_value_usd MUST NOT invent values
    req_nv_missing = MarketingRequest(
        **base_kwargs, objective="net_value", outcome_value_usd=None, incentive_cost_usd=None
    )
    res_nv_missing = compute_primary_metric(req_nv_missing, spend_usd=50.0, qualifying_outcomes=10, outcomes_status="confirmed")
    assert res_nv_missing.value is None
    assert res_nv_missing.status == "unavailable"

    # max_confirmed_outcomes
    req_max = MarketingRequest(
        **base_kwargs, objective="max_confirmed_outcomes", outcome_value_usd=None, incentive_cost_usd=None
    )
    res_max = compute_primary_metric(req_max, spend_usd=50.0, qualifying_outcomes=14, outcomes_status="confirmed")
    assert res_max.value == 14
    assert res_max.unit == "count"

    # zero outcomes under cost_per_outcome
    req_cpo = MarketingRequest(
        **base_kwargs, objective="cost_per_outcome", outcome_value_usd=None, incentive_cost_usd=None
    )
    res_zero = compute_primary_metric(req_cpo, spend_usd=50.0, qualifying_outcomes=0, outcomes_status="confirmed")
    assert res_zero.value is None
    assert res_zero.status == "unavailable"


def test_budget_caps_capacity_and_reconciliation(tmp_path: Path) -> None:
    """Verify peer exclusion, ineligible scope exclusion, caps, zero capacity, and reconciliation."""
    ds = _create_synthetic_dataset(tmp_path)
    engine = MarketingDataEngine.from_dataset_dir(ds)
    req = engine.get_request_by_id("case_syn_1", include_sample=False)
    bundle = engine.build_case_bundle(req)

    # Valid allocation within lim_cur (80.0) and budget (150.0)
    ok = engine.reconcile_case_allocations(
        bundle,
        [AllocationCandidate(ad_variant_id="ad_c1", scope_id="scope_elig", allocation_usd=80.0)],
    )
    assert ok.valid is True
    assert ok.total_allocated_usd == 80.0
    assert ok.unallocated_budget_usd == 70.0

    # Exceeding ad limit (90 > 80)
    bad_cap = engine.reconcile_case_allocations(
        bundle,
        [AllocationCandidate(ad_variant_id="ad_c1", scope_id="scope_elig", allocation_usd=90.0)],
    )
    assert bad_cap.valid is False

    # Funding pending ad (ad_c2 has pending secondary)
    bad_pending = engine.reconcile_case_allocations(
        bundle,
        [AllocationCandidate(ad_variant_id="ad_c2", scope_id="scope_elig", allocation_usd=50.0)],
    )
    assert bad_pending.valid is False

    # Funding ineligible scope
    bad_scope = engine.reconcile_case_allocations(
        bundle,
        [AllocationCandidate(ad_variant_id="ad_c1", scope_id="scope_inelig", allocation_usd=50.0)],
    )
    assert bad_scope.valid is False

    # Funding peer ad
    bad_peer = engine.reconcile_case_allocations(
        bundle,
        [AllocationCandidate(ad_variant_id="ad_p1", scope_id="scope_elig", allocation_usd=50.0)],
        require_confirmed_secondary=False,
    )
    assert bad_peer.valid is False

    # Zero remaining_capacity blocks funding even if max_spend_usd > 0
    ad = AdCreative("ad_x", "campaign_demo", None, None, "", (), "campaign", "Demo")
    scope = CaseScope("s1", "case_syn_1", "US", None, "all", "Facebook", "facebook_feed", None, None, None, None, 1, 100.0)
    lim_zero_cap = AdLimit("l1", "s1", "ad_x", 50.0, 0, "2026-05-05", "2026-05-05", "Out of stock")
    cap = compute_capacity_summary(req, ad, scope, lim_zero_cap)
    assert cap.fundable is False
    assert "ad_limit_remaining_capacity_zero" in cap.ineligible_reasons


def test_sample_requests_calibration_against_worked_plans() -> None:
    """Calibrate the data engine across all 37 sample requests and sample_output.csv."""
    engine = MarketingDataEngine.from_repo_root()
    sample_reqs = engine.load_sample_requests()
    assert len(sample_reqs) == 37

    with engine.paths.sample_output_csv.open("r", encoding="utf-8", newline="") as handle:
        sample_outputs = {row["case_id"]: row for row in csv.DictReader(handle)}

    for req in sample_reqs:
        bundle = engine.build_case_bundle(req)
        assert bundle.brief is not None, f"Missing brief for {req.campaign_id}"
        assert req.case_id in bundle.source_ids

        eval_map = {(e.ad.ad_id, e.scope.scope_id): e for e in bundle.client_evaluations}
        ref_metrics = json.loads(sample_outputs[req.case_id]["decision_metrics_json"])
        for item in ref_metrics:
            key = (item["ad_variant_id"], item["scope"]["scope_id"])
            assert key in eval_map, f"Missing evaluation {key} in {req.case_id}"
            ev = eval_map[key]
            assert ev.primary.status == item["primary"]["status"]
            assert ev.primary.value == item["primary"]["value"]
            assert ev.secondary.status == item["secondary"]["status"]
            assert ev.secondary.value == item["secondary"]["value"]
            assert ev.secondary.meets_limit == item["secondary"]["meets_limit"]

        ref_allocs = [
            AllocationCandidate(
                ad_variant_id=a["ad_variant_id"],
                scope_id=a["scope"]["scope_id"],
                allocation_usd=a["allocation_usd"],
            )
            for a in json.loads(sample_outputs[req.case_id]["allocations_json"])
        ]
        reconciliation = engine.reconcile_case_allocations(bundle, ref_allocs)
        assert reconciliation.valid is True, f"Failed reconciliation on {req.case_id}: {reconciliation.errors}"
        assert reconciliation.unallocated_budget_usd == pytest.approx(
            float(sample_outputs[req.case_id]["unallocated_budget_usd"]),
            abs=1e-6,
        )


def test_all_500_scored_requests_load_and_build_bundles() -> None:
    """Smoke-test that all 500 scored requests load and produce valid evidence bundles."""
    engine = MarketingDataEngine.from_repo_root()
    scored = engine.load_scored_requests()
    assert len(scored) == 500

    for req in scored:
        bundle = engine.build_case_bundle(req)
        assert bundle.brief is not None
        assert len(bundle.client_scopes) >= 1
        assert len(bundle.client_evaluations) >= 1
        for ev in bundle.client_evaluations:
            if ev.capacity.fundable:
                assert ev.scope.eligible == 1
                assert not ev.ad.is_peer


def test_duplicate_ad_scope_allocations_cannot_bypass_ad_cap(tmp_path: Path) -> None:
    """Regression 1: Duplicate (ad_id, scope_id) rows must aggregate and be rejected."""
    ds = _create_synthetic_dataset(tmp_path)
    engine = MarketingDataEngine.from_dataset_dir(ds)
    req = engine.get_request_by_id("case_syn_1", include_sample=False)
    bundle = engine.build_case_bundle(req)

    # Two $50 rows for (ad_c1, scope_elig) sum to $100 > ad_limit ($80)
    dup_over = engine.reconcile_case_allocations(
        bundle,
        [
            AllocationCandidate(ad_variant_id="ad_c1", scope_id="scope_elig", allocation_usd=50.0),
            AllocationCandidate(ad_variant_id="ad_c1", scope_id="scope_elig", allocation_usd=50.0),
        ],
    )
    assert dup_over.valid is False
    assert any("Duplicate allocation entry" in err for err in dup_over.errors)
    assert any("exceeds ad limit" in err for err in dup_over.errors)

    # Even if combined sum <= $80, duplicate entries for same (ad_id, scope_id) are rejected
    dup_under = engine.reconcile_case_allocations(
        bundle,
        [
            AllocationCandidate(ad_variant_id="ad_c1", scope_id="scope_elig", allocation_usd=30.0),
            AllocationCandidate(ad_variant_id="ad_c1", scope_id="scope_elig", allocation_usd=30.0),
        ],
    )
    assert dup_under.valid is False
    assert any("Duplicate allocation entry" in err for err in dup_under.errors)


def test_pending_primary_outcomes_rejected_even_if_secondary_confirmed(tmp_path: Path) -> None:
    """Regression 2: Pending primary outcomes must be rejected even when secondary passes."""
    ds = _create_synthetic_dataset(tmp_path)
    # Set del_3 secondary to confirmed passing while its outcome remains pending
    with sqlite3.connect(ds / "secondary_reports.sqlite") as conn:
        conn.execute(
            "UPDATE secondary_reports SET numerator = 0, settles_on = NULL WHERE report_id = 'sr_3_pend'"
        )
    engine = MarketingDataEngine.from_dataset_dir(ds)
    req = engine.get_request_by_id("case_syn_1", include_sample=False)
    bundle = engine.build_case_bundle(req)

    eval_map = {(e.ad.ad_id, e.scope.scope_id): e for e in bundle.client_evaluations}
    assert eval_map[("ad_c2", "scope_elig")].secondary.meets_limit is True
    assert eval_map[("ad_c2", "scope_elig")].primary.status == "pending"

    rec = engine.reconcile_case_allocations(
        bundle,
        [AllocationCandidate(ad_variant_id="ad_c2", scope_id="scope_elig", allocation_usd=40.0)],
    )
    assert rec.valid is False
    assert any("Primary outcome evidence is pending" in err for err in rec.errors)


def test_zero_confirmed_outcomes_cost_per_outcome_vs_other_objectives(tmp_path: Path) -> None:
    """Regression 3 & 4: Zero outcomes fail cost_per_outcome/negative net_value, pass max_confirmed_outcomes."""
    ds = _create_synthetic_dataset(tmp_path)
    # Make del_3 settled with 0 outcomes and 0/12 confirmed secondary returns
    with sqlite3.connect(ds / "outcome_reports.sqlite") as conn:
        conn.execute(
            "UPDATE outcome_reports SET count = 0, settles_on = NULL WHERE report_id = 'or_3_pend'"
        )
    with sqlite3.connect(ds / "secondary_reports.sqlite") as conn:
        conn.execute(
            "UPDATE secondary_reports SET numerator = 0, settles_on = NULL WHERE report_id = 'sr_3_pend'"
        )

    engine = MarketingDataEngine.from_dataset_dir(ds)

    # 3. cost_per_outcome rejects zero confirmed outcomes
    req_cpo = engine.get_request_by_id("case_syn_1", include_sample=False)
    b_cpo = engine.build_case_bundle(req_cpo)
    rec_cpo = engine.reconcile_case_allocations(
        b_cpo,
        [AllocationCandidate(ad_variant_id="ad_c2", scope_id="scope_elig", allocation_usd=40.0)],
    )
    assert rec_cpo.valid is False
    assert any("cost_per_outcome" in err for err in rec_cpo.errors)

    # 4a. max_confirmed_outcomes treats 0 as confirmed count and allows reconciliation
    req_max = MarketingRequest(
        case_id=req_cpo.case_id, campaign_id=req_cpo.campaign_id, question=req_cpo.question,
        as_of=req_cpo.as_of, decision_deadline=req_cpo.decision_deadline, budget_usd=req_cpo.budget_usd,
        objective="max_confirmed_outcomes", success_event=req_cpo.success_event,
        outcome_value_usd=None, incentive_cost_usd=None,
        secondary_metric=req_cpo.secondary_metric, secondary_operator=req_cpo.secondary_operator,
        secondary_limit_pct=req_cpo.secondary_limit_pct,
    )
    b_max = engine.build_case_bundle(req_max)
    ev_max = {(e.ad.ad_id, e.scope.scope_id): e for e in b_max.client_evaluations}[("ad_c2", "scope_elig")]
    assert ev_max.primary.status == "confirmed"
    assert ev_max.primary.value == 0
    rec_max = engine.reconcile_case_allocations(
        b_max,
        [AllocationCandidate(ad_variant_id="ad_c2", scope_id="scope_elig", allocation_usd=40.0)],
    )
    assert rec_max.valid is True

    # 4b. net_value with 0 outcomes and positive historical spend yields negative net value -> rejected
    req_nv = MarketingRequest(
        case_id=req_cpo.case_id, campaign_id=req_cpo.campaign_id, question=req_cpo.question,
        as_of=req_cpo.as_of, decision_deadline=req_cpo.decision_deadline, budget_usd=req_cpo.budget_usd,
        objective="net_value", success_event=req_cpo.success_event,
        outcome_value_usd=25.0, incentive_cost_usd=None,
        secondary_metric=req_cpo.secondary_metric, secondary_operator=req_cpo.secondary_operator,
        secondary_limit_pct=req_cpo.secondary_limit_pct,
    )
    b_nv = engine.build_case_bundle(req_nv)
    ev_nv = {(e.ad.ad_id, e.scope.scope_id): e for e in b_nv.client_evaluations}[("ad_c2", "scope_elig")]
    assert ev_nv.primary.status == "confirmed"
    assert ev_nv.primary.value == -50.0
    rec_nv = engine.reconcile_case_allocations(
        b_nv,
        [AllocationCandidate(ad_variant_id="ad_c2", scope_id="scope_elig", allocation_usd=40.0)],
    )
    assert rec_nv.valid is False
    assert any("non-positive" in err for err in rec_nv.errors)


def test_multi_delivery_ab_test_arms_no_double_counting(tmp_path: Path) -> None:
    """Regression 5: Multi-delivery A/B test arm pools deliveries and uses latest snapshot only."""
    ds = _create_synthetic_dataset(tmp_path)
    # Add del_2 into arm_01 so arm_01 spans (del_1, del_2), where del_1 has multiple snapshots
    with sqlite3.connect(ds / "ab_tests.sqlite") as conn:
        conn.execute(
            "INSERT INTO ab_tests VALUES ('ab_1', 'arm_01', 'del_2', 'random', 'copy A', 'audience', '2026-05-10')"
        )
    engine = MarketingDataEngine.from_dataset_dir(ds)
    req = engine.get_request_by_id("case_syn_1", include_sample=False)
    bundle = engine.build_case_bundle(req)

    assert len(bundle.ab_tests) == 1
    comp = bundle.ab_tests[0]
    arm1 = comp.arm_metrics["arm_01"]
    assert arm1["delivery_ids"] == ("del_1", "del_2")
    assert arm1["spend_usd"] == 100.0
    assert arm1["qualifying_outcomes"] == 10  # 4 (latest del_1) + 6 (del_2), not 4+99+6
    assert arm1["primary"].value == 10.0
    assert arm1["secondary"].value == 10.0


def test_settles_on_after_decision_deadline_flags(tmp_path: Path) -> None:
    """Regression 6: Verify settles_on and settles_after_deadline on primary and secondary results."""
    ds = _create_synthetic_dataset(tmp_path)
    # del_3 has decision_deadline 2026-05-12; outcome settles_on 2026-05-11 (<=), secondary settles_on 2026-05-12 (<=)
    # Move outcome settles_on to 2026-05-14 (> deadline) and secondary settles_on to 2026-05-15 (> deadline)
    with sqlite3.connect(ds / "outcome_reports.sqlite") as conn:
        conn.execute("UPDATE outcome_reports SET settles_on = '2026-05-14' WHERE report_id = 'or_3_pend'")
    with sqlite3.connect(ds / "secondary_reports.sqlite") as conn:
        conn.execute("UPDATE secondary_reports SET settles_on = '2026-05-15' WHERE report_id = 'sr_3_pend'")

    engine = MarketingDataEngine.from_dataset_dir(ds)
    req = engine.get_request_by_id("case_syn_1", include_sample=False)
    bundle = engine.build_case_bundle(req)
    ev_c2 = {(e.ad.ad_id, e.scope.scope_id): e for e in bundle.client_evaluations}[("ad_c2", "scope_elig")]

    assert ev_c2.primary.status == "pending"
    assert ev_c2.primary.settles_on == "2026-05-14"
    assert ev_c2.primary.settles_after_deadline is True
    assert ev_c2.secondary.status == "pending"
    assert ev_c2.secondary.settles_on == "2026-05-15"
    assert ev_c2.secondary.settles_after_deadline is True


def test_positive_remaining_capacity_not_treated_as_usd(tmp_path: Path) -> None:
    """Regression 7: Positive remaining_capacity is advisory via historical CPO unless explicit rule given."""
    ds = _create_synthetic_dataset(tmp_path)
    # ad_c1 in scope_elig has spend=100, outcomes=10 (CPO=$10), lim_cur max_spend=80, remaining_capacity=10
    # Lower remaining_capacity to 5 -> advisory estimate at historical CPO = 5 * $10 = $50 (< $80 monetary cap)
    with sqlite3.connect(ds / "ad_limits.sqlite") as conn:
        conn.execute("UPDATE ad_limits SET remaining_capacity = 5 WHERE limit_id = 'lim_cur'")

    engine = MarketingDataEngine.from_dataset_dir(ds)
    req = engine.get_request_by_id("case_syn_1", include_sample=False)
    bundle = engine.build_case_bundle(req)
    ev_c1 = {(e.ad.ad_id, e.scope.scope_id): e for e in bundle.client_evaluations}[("ad_c1", "scope_elig")]

    assert ev_c1.capacity.has_operational_capacity_cap is True
    assert ev_c1.capacity.remaining_capacity == 5
    assert ev_c1.capacity.effective_max_spend_usd == 80.0  # Monetary cap remains $80
    assert ev_c1.capacity.implied_capacity_spend_cap_usd == 50.0  # Advisory estimate: 5 * $10
    assert (
        ev_c1.capacity.implied_capacity_spend_cap_assumption
        == "advisory_estimate_assuming_constant_historical_cost_per_outcome"
    )

    # Allocation of $60 exceeds advisory historical-CPO estimate ($50) but is <= actual max_spend_usd ($80):
    # MUST NOT be rejected solely for exceeding the advisory estimate.
    rec_above_estimate = engine.reconcile_case_allocations(
        bundle,
        [AllocationCandidate(ad_variant_id="ad_c1", scope_id="scope_elig", allocation_usd=60.0)],
    )
    assert rec_above_estimate.valid is True

    # Actual hard ad_limit.max_spend_usd ($80) remains enforced ($85 > $80 fails).
    rec_above_hard_cap = engine.reconcile_case_allocations(
        bundle,
        [AllocationCandidate(ad_variant_id="ad_c1", scope_id="scope_elig", allocation_usd=85.0)],
    )
    assert rec_above_hard_cap.valid is False
    assert any("exceeds ad limit 80.0" in err for err in rec_above_hard_cap.errors)

    # When an explicit, defensible projected CPO is supplied from request/brief docs, enforce it.
    rec_explicit_fail = engine.reconcile_case_allocations(
        bundle,
        [AllocationCandidate(ad_variant_id="ad_c1", scope_id="scope_elig", allocation_usd=60.0)],
        explicit_capacity_cpo_by_key={("ad_c1", "scope_elig"): 10.0},
    )
    assert rec_explicit_fail.valid is False
    assert any("explicit operational capacity" in err for err in rec_explicit_fail.errors)

    rec_explicit_ok = engine.reconcile_case_allocations(
        bundle,
        [AllocationCandidate(ad_variant_id="ad_c1", scope_id="scope_elig", allocation_usd=50.0)],
        explicit_capacity_cpo_by_key={("ad_c1", "scope_elig"): 10.0},
    )
    assert rec_explicit_ok.valid is True


def test_end_to_end_incentive_cost_usd_in_net_value(tmp_path: Path) -> None:
    """Regression 8: End-to-end MarketingDataEngine calculation with incentive_cost_usd."""
    ds = _create_synthetic_dataset(tmp_path)
    with (ds / "marketing_requests.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "case_id", "campaign_id", "question", "as_of", "decision_deadline",
            "budget_usd", "objective", "success_event", "outcome_value_usd",
            "incentive_cost_usd", "secondary_metric", "secondary_operator",
            "secondary_limit_pct",
        ])
        writer.writerow([
            "case_syn_1", "campaign_demo", "Maximize net value.",
            "2026-05-10", "2026-05-12", "150", "net_value",
            "fulfilled_order", "30", "2.5", "return_rate", "<=", "10",
        ])

    engine = MarketingDataEngine.from_dataset_dir(ds)
    req = engine.get_request_by_id("case_syn_1", include_sample=False)
    bundle = engine.build_case_bundle(req)
    ev_c1 = {(e.ad.ad_id, e.scope.scope_id): e for e in bundle.client_evaluations}[("ad_c1", "scope_elig")]

    # 10 outcomes * (30.0 - 2.5) - 100.0 spend = 275.0 - 100.0 = 175.0
    assert ev_c1.primary.status == "confirmed"
    assert ev_c1.primary.value == 175.0


def test_partial_window_and_unavailable_evidence_distinct_and_nonfundable(tmp_path: Path) -> None:
    """Regression 9: Partial-window and unavailable states stay distinct and cannot be funded."""
    ds = _create_synthetic_dataset(tmp_path)
    # Set del_1 (delivery_date 2026-05-01) secondary reported_on to 2026-05-04 with window_days=7 -> elapsed 3 < 7
    with sqlite3.connect(ds / "secondary_reports.sqlite") as conn:
        conn.execute(
            "UPDATE secondary_reports SET reported_on = '2026-05-04' WHERE report_id = 'sr_1'"
        )
    # Remove outcome report for del_3 so ad_c2 has unavailable outcome evidence
    with sqlite3.connect(ds / "outcome_reports.sqlite") as conn:
        conn.execute("DELETE FROM outcome_reports WHERE delivery_id = 'del_3'")

    engine = MarketingDataEngine.from_dataset_dir(ds)
    req = engine.get_request_by_id("case_syn_1", include_sample=False)
    bundle = engine.build_case_bundle(req)
    eval_map = {(e.ad.ad_id, e.scope.scope_id): e for e in bundle.client_evaluations}

    ev_c1 = eval_map[("ad_c1", "scope_elig")]
    assert ev_c1.secondary.status == "partial_window"
    assert ev_c1.secondary.value == 10.0
    assert ev_c1.secondary.meets_limit is None

    ev_c2 = eval_map[("ad_c2", "scope_elig")]
    assert ev_c2.primary.status == "unavailable"
    assert ev_c2.outcomes_status == "unavailable"

    rec_partial = engine.reconcile_case_allocations(
        bundle,
        [AllocationCandidate(ad_variant_id="ad_c1", scope_id="scope_elig", allocation_usd=40.0)],
    )
    assert rec_partial.valid is False
    assert any("partial_window" in err for err in rec_partial.errors)

    rec_unavail = engine.reconcile_case_allocations(
        bundle,
        [AllocationCandidate(ad_variant_id="ad_c2", scope_id="scope_elig", allocation_usd=40.0)],
    )
    assert rec_unavail.valid is False
    assert any("unavailable" in err for err in rec_unavail.errors)
