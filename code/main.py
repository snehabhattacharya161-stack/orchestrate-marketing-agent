"""CLI entrypoint for the HackerRank Orchestrate December 2026 Marketing Decision Pipeline."""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import sys
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Sequence

_CODE_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _CODE_DIR.parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

from agent.llm_client import LLMConfig
from data_engine import MarketingDataEngine
from decision_engine import (
    DecisionService,
    OutputComposer,
    OutputRow,
    OutputValidationReport,
    OutputValidator,
    ValidatedDecisionResult,
)
from multimodal import (
    CreativeEvidenceService,
    GeminiMultimodalProvider,
    MediaAnalysisCache,
    MediaInventory,
)


DEFAULT_CACHE_PATH = _CODE_DIR / ".cache" / "creative_cache.json"
DEFAULT_OUTPUT_PATH = _REPO_ROOT / "output.csv"


def _build_creative_service(
    repo_root: Path,
    cache_path: Path,
    no_live_media: bool,
) -> tuple[CreativeEvidenceService, bool]:
    """Create cache-first CreativeEvidenceService without exposing credentials."""
    inventory = MediaInventory.from_repo_root(repo_root)
    cache = MediaAnalysisCache(cache_path)
    provider = None
    allow_live = False

    if not no_live_media:
        try:
            cfg = LLMConfig.from_env(repo_root / ".env")
            if cfg.api_key:
                provider = GeminiMultimodalProvider(config=cfg)
                allow_live = True
        except Exception:
            provider = None
            allow_live = False

    return CreativeEvidenceService(inventory=inventory, provider=provider, cache=cache), allow_live


def run_sample_calibration(
    engine: MarketingDataEngine,
    decision_service: DecisionService,
) -> tuple[int, int, list[str]]:
    """Verify 37-case sample calibration against dataset/sample_output.csv."""
    sample_path = engine.paths.dataset_dir / "sample_output.csv"
    if not sample_path.is_file():
        return 0, 0, ["dataset/sample_output.csv not found"]

    with sample_path.open("r", encoding="utf-8", newline="") as f:
        rows = {r["case_id"]: r for r in csv.DictReader(f)}

    matched = 0
    mismatches: list[str] = []
    for req in engine.load_sample_requests():
        res = decision_service.decide_case(req, include_sample=True)
        expected_allocs = {
            (a["ad_variant_id"], a["scope"]["scope_id"]): Decimal(str(a["allocation_usd"]))
            for a in json.loads(rows[req.case_id]["allocations_json"])
        }
        actual_allocs = {
            (a.ad_variant_id, a.scope_id): a.allocation_usd for a in res.plan.allocations
        }
        expected_unalloc = Decimal(str(rows[req.case_id]["unallocated_budget_usd"]))
        if res.accepted and expected_allocs == actual_allocs and res.plan.unallocated_budget_usd == expected_unalloc:
            matched += 1
        else:
            mismatches.append(
                f"{req.case_id}: expected={expected_allocs} (unalloc={expected_unalloc}), "
                f"actual={actual_allocs} (unalloc={res.plan.unallocated_budget_usd}, accepted={res.accepted})"
            )
    return matched, len(rows), mismatches


def execute_pipeline(
    repo_root: str | Path = _REPO_ROOT,
    output_path: str | Path = DEFAULT_OUTPUT_PATH,
    cache_path: str | Path = DEFAULT_CACHE_PATH,
    dry_run: bool = False,
    no_live_media: bool = False,
    limit: int | None = None,
    run_calibration: bool = False,
) -> dict[str, object]:
    """Run the full deterministic pipeline and return structured execution telemetry."""
    root = Path(repo_root).resolve()
    out_file = Path(output_path)
    if not out_file.is_absolute():
        out_file = root / out_file
    cache_file = Path(cache_path)
    if not cache_file.is_absolute():
        cache_file = root / cache_file

    engine = MarketingDataEngine.from_repo_root(root)
    creative_svc, allow_live = _build_creative_service(
        root,
        cache_file,
        no_live_media=no_live_media,
    )
    decision_service = DecisionService(
        data_engine=engine,
        creative_service=creative_svc,
        allow_live_provider=allow_live,
    )
    composer = OutputComposer()
    validator = OutputValidator(engine)

    scored_requests = engine.load_scored_requests()
    if limit is not None:
        if limit <= 0:
            raise ValueError("--limit must be a positive integer.")
        scored_requests = scored_requests[:limit]

    expected_case_ids = [r.case_id for r in scored_requests]
    results_by_id: dict[str, ValidatedDecisionResult] = {}
    composed_rows: list[OutputRow] = []
    status_counts: Counter[str] = Counter()
    tech_errors: list[str] = []

    for req in scored_requests:
        try:
            bundle = engine.build_case_bundle(req)
            interpreted = decision_service.interpreter.interpret(req)
            dossier = decision_service.assembler.build_dossier(req, include_sample=False)
            res = decision_service.decide_dossier(
                dossier=dossier,
                bundle=bundle,
                interpreted=interpreted,
                include_sample=False,
            )
            results_by_id[req.case_id] = res
            status_counts[res.plan.status] += 1
            if not res.accepted:
                tech_errors.append(
                    f"{req.case_id}: rejected by IndependentDecisionValidator ({'; '.join(res.validation.errors)})"
                )
                continue
            composed_rows.append(composer.compose_row(res, bundle, interpreted))
        except Exception as exc:
            tech_errors.append(f"{req.case_id}: {type(exc).__name__}: {exc}")

    if tech_errors:
        raise RuntimeError(
            f"Pipeline encountered {len(tech_errors)} execution/validation errors: {tech_errors[:5]}"
        )

    is_full_run = limit is None
    # Stage output into a temporary file for independent validation before any live overwrite
    staging_path = cache_file.parent / f".staging_{out_file.name}"
    composer.write_csv(composed_rows, staging_path)
    try:
        report: OutputValidationReport = validator.validate_csv_file(
            staging_path,
            expected_case_ids=expected_case_ids,
            results_by_case_id=results_by_id,
            strict_full_500=is_full_run,
        )
        if not report.valid:
            raise RuntimeError(
                f"Output validation failed ({len(report.errors)} errors): {report.errors[:5]}"
            )

        preserved_backup: str | None = None
        if not dry_run:
            if out_file.is_file():
                existing_check = validator.validate_csv_file(out_file, strict_full_500=False)
                if existing_check.valid:
                    backup_dir = cache_file.parent / "output_backups"
                    backup_dir.mkdir(parents=True, exist_ok=True)
                    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                    backup_target = backup_dir / f"{out_file.stem}_{stamp}{out_file.suffix}"
                    shutil.copy2(out_file, backup_target)
                    preserved_backup = str(backup_target)
            out_file.parent.mkdir(parents=True, exist_ok=True)
            staging_path.replace(out_file)
    finally:
        if staging_path.exists():
            staging_path.unlink()

    cal_summary: dict[str, object] | None = None
    if run_calibration:
        cal_ok, cal_total, cal_err = run_sample_calibration(engine, decision_service)
        cal_summary = {
            "matched": cal_ok,
            "total": cal_total,
            "mismatches": cal_err,
        }

    return {
        "dry_run": dry_run,
        "output_path": None if dry_run else str(out_file),
        "preserved_backup": preserved_backup if not dry_run else None,
        "no_live_media": no_live_media or not allow_live,
        "processed_cases": len(composed_rows),
        "plan_status_counts": dict(status_counts),
        "validation": {
            "valid": report.valid,
            "row_count": report.row_count,
            "unique_case_count": report.unique_case_count,
            "errors": report.errors,
            "warnings": report.warnings,
            "stats": report.stats,
        },
        "calibration": cal_summary,
    }


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the HackerRank Orchestrate December 2026 Marketing Decision Pipeline."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run pipeline and independent validation without writing output.csv.",
    )
    parser.add_argument(
        "--output",
        default=str(DEFAULT_OUTPUT_PATH),
        help="Destination path for output CSV (default: repository root output.csv).",
    )
    parser.add_argument(
        "--cache-file",
        default=str(DEFAULT_CACHE_PATH),
        help="Path to persistent creative evidence cache JSON.",
    )
    parser.add_argument(
        "--no-live-media",
        action="store_true",
        help="Disable live multimodal API calls and rely strictly on persisted cache/metadata.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Process only the first N scored requests (development smoke test only).",
    )
    parser.add_argument(
        "--calibrate",
        action="store_true",
        help="Also run 37-case sample calibration against dataset/sample_output.csv.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    summary = execute_pipeline(
        repo_root=_REPO_ROOT,
        output_path=args.output,
        cache_path=args.cache_file,
        dry_run=args.dry_run,
        no_live_media=args.no_live_media,
        limit=args.limit,
        run_calibration=args.calibrate,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
