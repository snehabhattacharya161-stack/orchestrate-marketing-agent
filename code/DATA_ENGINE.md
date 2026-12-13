# Deterministic Marketing Data Engine (`code/data_engine`)

Phase 1 provides a reusable, strictly deterministic Python data layer that retrieves, cutoff-filters, joins, and calculates marketing evidence for any request in `dataset/marketing_requests.csv` or `dataset/sample_marketing_requests.csv`. No LLM calls, multimodal inference, or final submission generation occur in this layer.

---

## 1. Module Architecture

```text
code/
├── requirements.txt             # Python dependencies (pytest>=8.0.0)
├── pytest.ini                   # Pytest discovery & pythonpath configuration
├── DATA_ENGINE.md               # Architecture and calculation reference
├── data_engine/
│   ├── __init__.py              # Public API exports (MarketingDataEngine, models, loaders)
│   ├── config.py                # Relative dataset path resolution (DatasetPaths)
│   ├── models.py                # Immutable typed dataclasses & CaseEvidenceBundle
│   ├── csv_loader.py            # CSV parsing for scored and sample request files
│   ├── db.py                    # Read-only SQLite connection and query helpers
│   ├── temporal.py              # ISO-date as_of cutoff & latest-snapshot selection
│   ├── briefs.py                # Markdown campaign brief parser (dataset/campaign_briefs/)
│   ├── scopes.py                # Client & peer scope retrieval (case_scopes.sqlite)
│   ├── ads_deliveries.py        # Ad catalog (with carousel path splitting) & deliveries
│   ├── reports.py               # Outcome & secondary report retrieval with cutoff filtering
│   ├── limits.py                # Ad-level spend & capacity limit retrieval
│   ├── ab_tests.py              # Completed A/B test retrieval (ab_tests.sqlite)
│   ├── video_segments.py        # Video segment playback/CTA metrics retrieval
│   ├── metrics.py               # Primary objectives & secondary guardrail calculations
│   ├── budget.py                # Scope/ad caps, remaining capacity, & budget reconciliation
│   └── service.py               # MarketingDataEngine facade building CaseEvidenceBundle
└── tests/
    ├── __init__.py
    └── test_data_engine.py      # Synthetic unit tests, 37-sample calibration, 500-case smoke test
```

---

## 2. Temporal Cutoff & Latest-Snapshot Rules

All evidence is strictly bounded by each request's `as_of` date (`YYYY-MM-DD`):

1. **Deliveries:** Filtered by `delivery_date <= as_of`.
2. **Outcome & Funnel Reports (`outcome_reports.sqlite`):** Filtered by `reported_on <= as_of`. When multiple snapshots exist for the same `(delivery_id, event, stage)`, the latest by `(reported_on, report_id)` is selected.
3. **Secondary Reports (`secondary_reports.sqlite`):** Filtered by `reported_on <= as_of`. When multiple snapshots exist for `(delivery_id, metric)`, the latest by `(reported_on, report_id)` is selected.
4. **Ad Limits (`ad_limits.sqlite`):** Filtered by **both** `reported_on <= as_of` and `effective_on <= as_of`. Latest active limit per `(scope_id, ad_id)` is selected by `(effective_on, reported_on, limit_id)`.
5. **A/B Tests & Video Segments:** Filtered by `reported_on <= as_of`.
6. **Status Distinction (`confirmed`, `pending`, `partial_window`, `unavailable`):**
   - Records where `outcome_reports.count IS NULL` or `secondary_reports.numerator IS NULL` retain `status = "pending"` (`value = None`, `meets_limit = None`) and expose `settles_on` and `settles_after_deadline` (`settles_on > request.decision_deadline`).
   - Settled secondary reports whose observation span `(reported_on - delivery_date).days < window_days` are marked `status = "partial_window"` with `meets_limit = None` so incomplete windows are never treated as confirmed compliant.
   - Missing reports, zero denominators, zero outcomes under `cost_per_outcome`, or `net_value` missing CSV `outcome_value_usd` retain `status = "unavailable"`.

---

## 3. Metric & Constraint Calculations

When an `(ad_id, scope_id)` pair spans multiple deliveries, `spend_usd`, qualifying `outcome_reports.count`, and `secondary_reports` `(numerator, denominator)` are pooled across those deliveries:

- **Primary Objectives (`metrics.py`):**
  - `cost_per_outcome`: `round(spend_usd / qualifying_outcomes, 2)` when outcomes are `confirmed` and `qualifying_outcomes > 0`; `status = "unavailable"` if `0` outcomes; `status = "pending"` if any delivery outcome is pending.
  - `max_confirmed_outcomes`: `qualifying_outcomes` (`unit = "count"`) when `confirmed`.
  - `net_value`: `round(qualifying_outcomes * (outcome_value_usd - incentive_cost_usd) - spend_usd, 2)` when `outcome_value_usd` is provided in the request CSV (`incentive_cost_usd` defaults to `0.0` if blank). When `outcome_value_usd` is blank in the CSV (as in 16 scored cases where signed per-ad terms or projections live in `question`), the engine refuses to invent values (`value = None`, `status = "unavailable"`, `note = "missing_outcome_value_usd_preserve_question_terms"`) and preserves `request.question` for Phase 2 interpretation.
- **Secondary Guardrails (`metrics.py`):**
  - Rate = `(sum(numerator) / sum(denominator)) * 100`, rounded to 2 decimal places (`status = "unavailable"` if missing or `denominator == 0`).
  - Supports inclusive `<=` and `>=` comparisons (`meets_limit` is `True`, `False`, or `None` when not `confirmed`).
- **Eligibility, Spend Caps, `remaining_capacity` & Reconciliation (`budget.py`):**
  - Marks `(ad_id, scope_id)` non-fundable if `scope.eligible != 1`, `scope.case_id != request.case_id`, `ad.ad_source == "peer"`, `scope.max_spend_usd <= 0`, `ad_limit.max_spend_usd <= 0`, or `ad_limit.remaining_capacity <= 0`.
  - Computes `effective_max_spend_usd = min(budget_usd, scope.max_spend_usd, ad_limit.max_spend_usd)` strictly from USD caps.
  - **Operational capacity (`remaining_capacity`):** Preserved separately as `int | None` with `has_operational_capacity_cap = (remaining_capacity is not None)` so positive operational capacity is never treated as unlimited or confused with USD. When `remaining_capacity > 0` AND confirmed historical `cost_per_outcome > 0` (`outcomes_status == "confirmed"`, `qualifying_outcomes > 0`, `spend_usd > 0`), `implied_capacity_spend_cap_usd = round(remaining_capacity * (spend_usd / qualifying_outcomes), 2)` and `implied_capacity_spend_cap_assumption = "advisory_estimate_assuming_constant_historical_cost_per_outcome"` are exposed to the Phase 2 optimizer strictly as an **advisory estimate** (not an automatically binding hard cap).
  - `reconcile_allocations(...)` aggregates proposed spend by `(scope_id, ad_id)` (rejecting duplicate entries and enforcing hard `ad_limit.max_spend_usd` and `remaining_capacity <= 0`) and independently by `scope_id` (enforcing `scope.max_spend_usd`). It does **not** reject an allocation solely for exceeding the advisory `implied_capacity_spend_cap_usd`; a capacity-derived monetary limit is enforced only when the caller passes an explicit projected CPO (`explicit_capacity_cpo_by_key`) supported by request or campaign documentation. It also rejects peer ads, ineligible/foreign scopes, `pending`/`unavailable`/`partial_window` evidence, zero-outcome `cost_per_outcome`, non-positive `net_value`, and budgets exceeding `budget_usd`, while keeping `spend_usd` (historical) separate from `allocation_usd` (proposed) and computing `unallocated_budget_usd = round(budget_usd - total_allocated_usd, 2)`.
- **Evidence Lineage:** Every `AdScopeEvaluation`, `ABTestComparison`, and `CaseEvidenceBundle` retains exact `source_ids` (`case_id`, `scope_id`, `ad_id`, `delivery_id`, `outcome-report_*`, `secondary-report_*`, `ad-limit_*`, `ab-test_*`, `video-segment_*`).

---

## 4. Running the Data Engine & Tests

From the `code/` directory:

```bash
# Install test dependency (if not already installed)
pip install -r requirements.txt

# Run the full pytest suite
python -m pytest
```

On Windows with Anaconda Python:

```powershell
Set-Location .\code
C:\Users\Sneha\anaconda3\python.exe -m pytest
```
