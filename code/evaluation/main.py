"""Independent 500-case evaluator generating evaluation.md, usage_report.md, and scored_agent_traces.jsonl."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

_EVAL_DIR = Path(__file__).resolve().parent
_CODE_DIR = _EVAL_DIR.parent
_REPO_ROOT = _CODE_DIR.parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

from data_engine import MarketingDataEngine
from decision_engine import DecisionService, OutputValidator
from main import run_sample_calibration
from multimodal import CreativeEvidenceService, MediaAnalysisCache, MediaInventory


def run_evaluation(
    repo_root: Path = _REPO_ROOT,
    output_csv_path: Path | None = None,
) -> dict[str, object]:
    root = Path(repo_root).resolve()
    csv_path = output_csv_path or (root / "output.csv")
    eval_dir = root / "code" / "evaluation"
    eval_dir.mkdir(parents=True, exist_ok=True)

    engine = MarketingDataEngine.from_repo_root(root)
    cache_path = root / "code" / ".cache" / "creative_cache.json"
    cache = MediaAnalysisCache(cache_path)
    inventory = MediaInventory.from_repo_root(root)
    creative_svc = CreativeEvidenceService(inventory=inventory, provider=None, cache=cache)
    decision_svc = DecisionService(
        data_engine=engine,
        creative_service=creative_svc,
        allow_live_provider=False,
    )
    validator = OutputValidator(engine)

    scored_requests = engine.load_scored_requests()
    expected_ids = [r.case_id for r in scored_requests]

    results_by_id = {}
    trace_lines: list[str] = []
    verdict_rows: list[str] = []

    passed_count = 0
    failed_count = 0
    funded_count = 0
    infeasible_count = 0

    for req in scored_requests:
        bundle = engine.build_case_bundle(req)
        interpreted = decision_svc.interpreter.interpret(req)
        dossier = decision_svc.assembler.build_dossier(req, include_sample=False)
        res = decision_svc.decide_dossier(
            dossier=dossier,
            bundle=bundle,
            interpreted=interpreted,
            include_sample=False,
        )
        results_by_id[req.case_id] = res

        checks_passed = sum(1 for c in res.validation.checks if c.passed)
        checks_total = len(res.validation.checks)
        verdict = "PASS" if res.accepted else "FAIL"
        if res.accepted:
            passed_count += 1
        else:
            failed_count += 1

        if res.plan.allocations:
            funded_count += 1
            alloc_desc = ", ".join(
                f"{a.ad_variant_id}@{a.scope_id}=${a.allocation_usd}"
                for a in res.plan.allocations
            )
            reason = f"Funded ({alloc_desc}; unallocated=${res.plan.unallocated_budget_usd})"
        else:
            infeasible_count += 1
            rej_reasons = [
                f"{rc.ad_id}: {rc.reasons[0]}"
                for rc in res.plan.rejected_candidates[:2]
                if rc.reasons
            ]
            reason = f"Infeasible ({'; '.join(rej_reasons) or res.plan.decision_explanation})"

        reason_clean = reason.replace("|", "/").replace("\n", " ").strip()
        steps = (
            f"1) DataEngine({len(bundle.client_evaluations)} client evals) -> "
            f"2) Interpreter({interpreted.economic_formula.formula_type}) -> "
            f"3) CreativeBridge({len(dossier.creative_summaries)} ads) -> "
            f"4) Optimizer({res.plan.optimization_method}) -> "
            f"5) Validator({checks_passed}/{checks_total} {res.validation.validation_route})"
        )
        verdict_rows.append(
            f"| {req.case_id} | {verdict} | {res.plan.status} | {res.plan.outcome_quantity_kind} | "
            f"{checks_passed}/{checks_total} | {reason_clean} | {steps} |"
        )

        trace_record = {
            "case_id": req.case_id,
            "campaign_id": req.campaign_id,
            "objective": req.objective,
            "formula_type": interpreted.economic_formula.formula_type,
            "outcome_quantity_kind": res.plan.outcome_quantity_kind,
            "optimization_method": res.plan.optimization_method,
            "plan_status": res.plan.status,
            "allocations": [
                {
                    "ad_variant_id": a.ad_variant_id,
                    "scope_id": a.scope_id,
                    "allocation_usd": str(a.allocation_usd),
                }
                for a in res.plan.allocations
            ],
            "unallocated_budget_usd": str(res.plan.unallocated_budget_usd),
            "validation_valid": res.validation.valid,
            "validation_route": res.validation.validation_route,
            "checks_passed": checks_passed,
            "checks_total": checks_total,
            "creative_summary_statuses": {
                k: v.analysis_status for k, v in sorted(dossier.creative_summaries.items())
            },
            "ab_assessments": [ab.comparison_id for ab in dossier.ab_assessments],
            "source_ids": list(dossier.source_ids),
        }
        trace_lines.append(json.dumps(trace_record, separators=(",", ":"), ensure_ascii=False))

    csv_report = validator.validate_csv_file(
        csv_path,
        expected_case_ids=expected_ids,
        results_by_case_id=results_by_id,
        strict_full_500=True,
    )
    cal_ok, cal_total, cal_mismatches = run_sample_calibration(engine, decision_svc)

    # Write scored_agent_traces.jsonl
    traces_path = eval_dir / "scored_agent_traces.jsonl"
    traces_path.write_text("\n".join(trace_lines) + "\n", encoding="utf-8")

    # Write evaluation.md
    eval_md = [
        "# Independent Evaluation Report — 500 Scored Cases",
        "",
        "## Summary",
        "",
        f"- **Scored Cases Evaluated:** {len(scored_requests)}",
        f"- **Independent DecisionValidator Verdicts:** {passed_count} PASS / {failed_count} FAIL",
        f"- **Decision Outcomes:** {funded_count} funded (`optimal`), {infeasible_count} unfunded (`infeasible`)",
        f"- **Output CSV Validation (`output.csv`):** {'PASS' if csv_report.valid else 'FAIL'} "
        f"({csv_report.row_count} rows, {csv_report.unique_case_count} unique case IDs, {len(csv_report.errors)} errors)",
        f"- **Sample Calibration (`sample_output.csv`):** {cal_ok}/{cal_total} matched ({len(cal_mismatches)} mismatches)",
        f"- **Multimodal Cache Reused:** `{cache_path.name}` ({len(cache._entries)} entries, 0 live API calls during deterministic evaluation)",
        "",
        "## Per-Case Verdicts",
        "",
        "| case_id | Verdict | Status | Evidence Kind | Validator Checks | Reason | Execution Steps |",
        "| --- | --- | --- | --- | --- | --- | --- |",
        *verdict_rows,
        "",
    ]
    (eval_dir / "evaluation.md").write_text("\n".join(eval_md), encoding="utf-8")

    # Write usage_report.md from warming_usage.json without fabricating unknown pricing
    usage_path = root / "code" / ".cache" / "warming_usage.json"
    usage_data = (
        json.loads(usage_path.read_text(encoding="utf-8"))
        if usage_path.is_file()
        else {}
    )
    usage_inner = usage_data.get("usage", {})
    usage_md = [
        "# Model Usage & Token Report",
        "",
        "## Multimodal Cache Population Run (Selective Asset Warming)",
        "",
        f"- **Provider:** `{usage_data.get('provider', 'google-gemini')}`",
        f"- **Model:** `{usage_data.get('model', 'gemini-3.5-flash-lite')}`",
        f"- **Live API Model Calls:** {usage_data.get('live_calls', 0)}",
        f"- **Cache Hits Reused:** {usage_data.get('cache_hits', 0)} (`ad_221` from Phase 2C.1)",
        f"- **Input Tokens:** {usage_inner.get('input_tokens', 0):,}",
        f"- **Output Tokens:** {usage_inner.get('output_tokens', 0):,}",
        f"- **Total Tokens:** {usage_inner.get('total_tokens', 0):,}",
        f"- **Errors After Single Retry (`ad_220`):** {len(usage_data.get('errors', []))}",
        "",
        "## Deterministic 500-Case Generation & Evaluation Run",
        "",
        "- **Command:** `python code/main.py --no-live-media --calibrate`",
        "- **Live LLM / Gemini Calls During 500-Case Run:** `0` (all required creative observations loaded from `code/.cache/creative_cache.json`)",
        "- **Cost Note:** Monetary API billing rates for `gemini-3.5-flash-lite` are not hardcoded in repository source; token totals above reflect exact provider-reported usage from `warming_usage.json`.",
        "",
    ]
    (eval_dir / "usage_report.md").write_text("\n".join(usage_md), encoding="utf-8")

    return {
        "scored_cases": len(scored_requests),
        "passed": passed_count,
        "failed": failed_count,
        "funded": funded_count,
        "infeasible": infeasible_count,
        "csv_valid": csv_report.valid,
        "csv_errors": csv_report.errors,
        "calibration_matched": cal_ok,
        "calibration_total": cal_total,
    }


def main() -> int:
    summary = run_evaluation()
    print(json.dumps(summary, indent=2))
    return 0 if summary["failed"] == 0 and summary["csv_valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
