"""Phase 2D.3 tests for creative compliance resolution, OutputComposer, OutputValidator, and main CLI."""

from __future__ import annotations

import csv
import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest

_CODE_DIR = Path(__file__).resolve().parents[1]
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

from data_engine import MarketingDataEngine
from decision_engine import (
    DecisionService,
    OutputComposer,
    OutputValidator,
    REQUIRED_HEADERS,
)
from main import execute_pipeline, run_sample_calibration
from multimodal import (
    IMAGE_PROMPT_VERSION,
    VIDEO_PROMPT_VERSION,
    CreativeEvidenceService,
    MediaAnalysisCache,
    MediaInventory,
)
from multimodal.cache import compute_settings_hash
from multimodal.schemas import (
    ImageAnalysis,
    VideoAnalysis,
    VideoSegmentObservation,
)


class _FakeIdentityProvider:
    provider_name = "google-gemini"
    model_name = "gemini-3.5-flash-lite"


def _make_isolated_cache_service(tmp_path: Path, cache: MediaAnalysisCache) -> CreativeEvidenceService:
    inv = MediaInventory.from_repo_root()
    return CreativeEvidenceService(
        inventory=inv,
        provider=_FakeIdentityProvider(),  # type: ignore[arg-type]
        cache=cache,
    )


def test_creative_bridge_negations_copy_and_video_window_slicing(tmp_path: Path) -> None:
    """Verify exclusions, copy-only rules, max_ms window bugfix, and segment overlap slicing."""
    engine = MarketingDataEngine.from_repo_root()
    inv = MediaInventory.from_repo_root()
    cache = MediaAnalysisCache(tmp_path / "cache.json")
    settings_h = compute_settings_hash(None)

    def _put_img(ad_id: str, subjects: list[str], ocr: list[str], dominant: list[str] | None = None) -> None:
        asset = inv.get_assets_for_ad(ad_id)[0]
        analysis = ImageAnalysis(
            source_asset_path=asset.file_path,
            source_checksum_sha256=asset.checksum_sha256 or "",
            main_subjects=subjects,
            scene_and_environment="Studio",
            product_visibility="; ".join(subjects),
            composition_and_hierarchy="Centered",
            dominant_visual_elements=dominant or [],
            visible_text_ocr=ocr,
            provider="google-gemini",
            model="gemini-3.5-flash-lite",
            model_version="2025-05",
            prompt_version=IMAGE_PROMPT_VERSION,
        )
        cache.put(
            checksum_sha256=asset.checksum_sha256 or "",
            media_type="image",
            provider="google-gemini",
            model="gemini-3.5-flash-lite",
            model_version="2025-05",
            prompt_version=IMAGE_PROMPT_VERSION,
            settings_hash=settings_h,
            payload_json=analysis.model_dump(mode="json"),
        )

    def _put_vid(ad_id: str, duration_ms: int, segments: list[tuple[int, int, str, list[str]]]) -> None:
        asset = inv.get_assets_for_ad(ad_id)[0]
        obs_objs = [
            VideoSegmentObservation(
                source_asset_path=asset.file_path,
                source_checksum_sha256=asset.checksum_sha256 or "",
                observation_type="scene",
                start_ms=st,
                end_ms=en,
                direct_visual_observation=obs,
                visible_text_ocr=ocr,
            )
            for st, en, obs, ocr in segments
        ]
        analysis = VideoAnalysis(
            source_asset_path=asset.file_path,
            source_checksum_sha256=asset.checksum_sha256 or "",
            duration_ms=duration_ms,
            opening_hook="Opening",
            main_visual_content="Main",
            product_visibility="Visible",
            closing_scene="Closing",
            segments=obs_objs,
            audio_transcript_status="unavailable_uninspectable",
            provider="google-gemini",
            model="gemini-3.5-flash-lite",
            model_version="2025-05",
            prompt_version=VIDEO_PROMPT_VERSION,
        )
        cache.put(
            checksum_sha256=asset.checksum_sha256 or "",
            media_type="video",
            provider="google-gemini",
            model="gemini-3.5-flash-lite",
            model_version="2025-05",
            prompt_version=VIDEO_PROMPT_VERSION,
            settings_hash=settings_h,
            payload_json=analysis.model_dump(mode="json"),
        )

    # 1. Negation check: case_101 requires Da Hong Pao ONLY, excluding Matcha (ad_101)
    _put_img("ad_101", ["Matcha Latte", "Two clear plastic cups"], ["CHAGEE", "Matcha tea base"])
    _put_img("ad_102", ["CHAGEE Tiramisu Da Hong Pao Milk tea with Cap"], ["Da Hong Pao tea"])

    # 2. Negation check: case_241 requires general edition PDF WITHOUT "for Financial Services"
    _put_img("ad_210", ["Guide cover for Financial Services"], ["Platform Engineering for Financial Services"])
    _put_img("ad_211", ["API Platform Engineering guide"], ["API Platform Engineering: From API Sprawl"])

    # 3. Video 4s max limit & played-window slicing: case_249 (ad_192 <= 4s, ad_193 > 4s) & case_127/case_612
    _put_vid(
        "ad_192",
        10006,
        [
            (1835, 3837, "Order ahead on phone", ["Order ahead"]),
            (3837, 7508, "Pickup time slot selector", ["Pickup time"]),
        ],
    )
    _put_vid(
        "ad_196",
        12005,
        [
            (500, 3000, "Same phones title", ["Same phones."]),
            (6000, 12005, "Offer price card", ["$25 mo per line", "for 4 lines"]),
        ],
    )

    svc = DecisionService(engine, creative_service=_make_isolated_cache_service(tmp_path, cache))

    # case_101: ad_101 excluded (Matcha), ad_102 funded
    r101 = svc.decide_case("case_101")
    assert r101.accepted and r101.plan.status == "optimal"
    assert {a.ad_variant_id for a in r101.plan.allocations} == {"ad_102"}

    # case_241: ad_210 excluded ("for Financial Services"), ad_211 funded
    r241 = svc.decide_case("case_241")
    assert r241.accepted and r241.plan.status == "optimal"
    assert {a.ad_variant_id for a in r241.plan.allocations} == {"ad_211"}

    # case_249: ad_193 played 10005ms (> 4000ms) so blocked; ad_192 (3900ms <= 4000ms) funded
    r249 = svc.decide_case("case_249")
    assert r249.accepted and r249.plan.status == "optimal"
    assert {a.ad_variant_id for a in r249.plan.allocations} == {"ad_192"}

    # case_127 vs case_612: played window slicing [1700..5400] vs [7200..11600]
    r127 = svc.decide_case("case_127")
    assert r127.accepted and {a.ad_variant_id for a in r127.plan.allocations} == {"ad_196"}
    r612 = svc.decide_case("case_612")
    assert r612.accepted and {a.ad_variant_id for a in r612.plan.allocations} == {"ad_197"}

    # 4. Copy/language deterministic checks even on text-only / copy-only clauses
    r388 = svc.decide_case("case_388")
    assert r388.accepted and {a.ad_variant_id for a in r388.plan.allocations} == {"ad_216"}
    r455 = svc.decide_case("case_455")
    assert r455.accepted and {a.ad_variant_id for a in r455.plan.allocations} == {"ad_217"}
    r326 = svc.decide_case("case_326")
    assert r326.accepted and {a.ad_variant_id for a in r326.plan.allocations} == {"ad_61"}
    r599 = svc.decide_case("case_599")
    assert r599.accepted and {a.ad_variant_id for a in r599.plan.allocations} == {"ad_58"}


def test_output_composer_and_validator_adversarial_checks(tmp_path: Path) -> None:
    """OutputComposer writes schema-valid LF CSV and OutputValidator rejects corruptions."""
    engine = MarketingDataEngine.from_repo_root()
    svc = DecisionService(engine)
    composer = OutputComposer()
    validator = OutputValidator(engine)

    # Test pending metrics (case_01) + projected outcomes (case_54) + incomplete/explicit tests (case_113, case_433)
    target_ids = ["case_01", "case_54", "case_113", "case_433"]
    rows = []
    results = {}
    for cid in target_ids:
        req = engine.get_request_by_id(cid, include_sample=True)
        bundle = engine.build_case_bundle(req)
        interp = svc.interpreter.interpret(req)
        res = svc.decide_case(req, include_sample=True)
        assert res.accepted
        results[cid] = res
        rows.append(composer.compose_row(res, bundle, interp))

    csv_path = tmp_path / "test_out.csv"
    composer.write_csv(rows, csv_path)
    report = validator.validate_csv_file(
        csv_path,
        expected_case_ids=target_ids,
        results_by_case_id=results,
        strict_full_500=False,
    )
    assert report.valid, f"Unexpected validation errors: {report.errors}"
    assert report.row_count == len(target_ids)

    # Verify case_54 projected status is preserved, never masqueraded as confirmed
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        parsed_rows = {r["case_id"]: r for r in csv.DictReader(f)}
    metrics_54 = json.loads(parsed_rows["case_54"]["decision_metrics_json"])
    assert any(m["primary"]["status"] == "projected" for m in metrics_54)

    # Verify case_113 omits fits_deadline because schedule is incomplete
    comp_113 = json.loads(parsed_rows["case_113"]["comparisons_json"])
    assert any(c.get("status") == "proposed" and "fits_deadline" not in c for c in comp_113)
    # Verify case_433 includes explicit fits_deadline
    comp_433 = json.loads(parsed_rows["case_433"]["comparisons_json"])
    assert any(c.get("status") == "proposed" and "fits_deadline" in c for c in comp_433)

    # Corrupt CSV: inject fake value for pending secondary or corrupt header -> validator MUST fail
    bad_csv = tmp_path / "bad_header.csv"
    bad_csv.write_text(csv_path.read_text(encoding="utf-8").replace("case_id,", "id,", 1), encoding="utf-8")
    assert not validator.validate_csv_file(bad_csv, strict_full_500=False).valid

    # Corrupt CSV: CRLF rejected
    crlf_csv = tmp_path / "crlf.csv"
    crlf_csv.write_bytes(csv_path.read_bytes().replace(b"\n", b"\r\n"))
    assert any("CRLF" in e for e in validator.validate_csv_file(crlf_csv, strict_full_500=False).errors)

    # Unaccepted plan refused by OutputComposer
    bad_res = results["case_01"].model_copy(update={"accepted": False})
    req01 = engine.get_request_by_id("case_01", include_sample=True)
    with pytest.raises(ValueError, match="unaccepted DecisionPlan"):
        composer.compose_row(bad_res, engine.build_case_bundle(req01), svc.interpreter.interpret(req01))


def test_sample_37_calibration_and_csv_composition(tmp_path: Path) -> None:
    """All 37 sample cases calibrate cleanly against sample_output.csv and compose valid CSV."""
    engine = MarketingDataEngine.from_repo_root()
    svc = DecisionService(engine)
    matched, total, mismatches = run_sample_calibration(engine, svc)
    assert total == 37
    assert matched == 37, f"Sample calibration mismatches: {mismatches}"


def test_main_cli_dry_run_and_safe_backup(tmp_path: Path) -> None:
    """main.py CLI dry-run skips write; real limited run validates, writes, and backs up cleanly."""
    repo_root = _CODE_DIR.parent
    out_file = tmp_path / "out.csv"
    cache_file = tmp_path / "empty_cache.json"

    dry_summary = execute_pipeline(
        repo_root=repo_root,
        output_path=out_file,
        cache_path=cache_file,
        dry_run=True,
        no_live_media=True,
        limit=10,
    )
    assert dry_summary["dry_run"] is True
    assert dry_summary["processed_cases"] == 10
    assert not out_file.exists()

    first_run = execute_pipeline(
        repo_root=repo_root,
        output_path=out_file,
        cache_path=cache_file,
        dry_run=False,
        no_live_media=True,
        limit=10,
    )
    assert out_file.is_file()
    assert first_run["preserved_backup"] is None
    assert first_run["validation"]["valid"] is True  # type: ignore[index]

    # Second run preserves existing valid output in backup before replacing without duplicate rows
    second_run = execute_pipeline(
        repo_root=repo_root,
        output_path=out_file,
        cache_path=cache_file,
        dry_run=False,
        no_live_media=True,
        limit=10,
    )
    assert second_run["preserved_backup"] is not None
    assert Path(str(second_run["preserved_backup"])).is_file()
    with out_file.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    assert tuple(rows[0]) == REQUIRED_HEADERS
    assert len(rows) == 11  # header + 10 unique cases
