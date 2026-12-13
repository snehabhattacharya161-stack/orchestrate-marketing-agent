# Agent Foundation Architecture (`code/agent`)

Phase 2A establishes the modular LLM integration, structured Pydantic schemas, read-only tool registry, and bounded orchestration loop on top of the Phase 1 deterministic `code/data_engine/`. No allocation optimizer, multimodal media analyzer, frontend, or `output.csv` generator is implemented in this milestone.

---

## 1. Module Structure

```text
code/
├── requirements.txt             # pytest, pydantic, httpx, python-dotenv
├── AGENT_ARCHITECTURE.md        # Phase 2A architecture & setup guide
├── agent/
│   ├── __init__.py              # Public exports
│   ├── exceptions.py            # Configuration, auth, quota, rate-limit, timeout, schema, tool, loop errors
│   ├── schemas.py               # Pydantic v2 request, response, tool, token, and economic-term models
│   ├── llm_client.py            # BaseLLMClient interface + GeminiClient (REST via httpx)
│   ├── tool_registry.py         # Controlled read-only registry wrapping MarketingDataEngine
│   ├── request_context.py       # RequestContextBuilder converting MarketingRequest + Brief -> AgentRequestContext
│   ├── prompts.py               # System & user prompts including question-prose economic extraction rules
│   ├── orchestrator.py          # Bounded multi-turn AgentOrchestrator loop
│   ├── interpretation_schemas.py # Phase 2B structured interpretation, provenance, conflict, & formula schemas
│   ├── economic_parser.py       # Deterministic economic prose/ad_limit parser & safe formula evaluator (no eval)
│   └── request_interpreter.py   # Phase 2B RequestInterpreter with CSV/brief/Phase 1 cross-validation
- `requirements.txt`             # pytest, pydantic, httpx, python-dotenv, Pillow
- `AGENT_ARCHITECTURE.md`        # Phase 2A/2B/2C architecture & setup guide
- `multimodal/`                  # Phase 2C creative inventory, cache, image/carousel & video analyzers
  - `__init__.py`                # Public multimodal exports
  - `schemas.py`                 # MediaAsset, ImageAnalysis, CarouselAnalysis, VideoAnalysis, VideoSegmentObservation, CreativeEvidence, MediaAnalysisError, MediaAnalysisCacheEntry
  - `inventory.py`               # Deterministic 88-asset inventory, SHA-256 checksums, PIL & pure-Python MP4 box inspection
  - `cache.py`                   # Persistent JSON cache keyed by checksum, provider, model, version, prompt, and settings
  - `provider.py`                # BaseMultimodalProvider & GeminiMultimodalProvider reusing GeminiClient retries/auth/tokens
  - `image_analyzer.py`          # ImageAnalyzer & ordered CarouselAnalysis with repeat detection
  - `video_analyzer.py`          # VideoAnalyzer with millisecond duration bounds & audio unavailability guards
  - `service.py`                 # CreativeEvidenceService & 1-image/1-video controlled smoke-test helper
- `tests/`
  - `test_data_engine.py`        # Phase 1 deterministic data engine & calibration tests (15 tests)
  - `test_agent_foundation.py`   # Phase 2A mocked LLM, tool, error, token, and safety tests (9 tests)
  - `test_request_interpreter.py` # Phase 2B / 2B.1 request interpretation & economic formula tests (10 tests)
  - `test_multimodal.py`         # Phase 2C mocked multimodal inventory, cache, OCR/timestamp, & tool tests (7 tests)
```

---

## 2. Selected LLM Provider & Model

- **Provider:** Google Gemini (`https://generativelanguage.googleapis.com/v1beta`)
- **Default Model:** `gemini-2.5-flash` (configurable via `GEMINI_MODEL`)
- **Why this choice:**
  1. **Native multimodal support (ready for Phase 2B):** `dataset/media/` contains both `.jpg` stills/carousels and `.mp4` videos with audio; Gemini natively processes images, video frames, and audio timestamps alongside tool calling.
  2. **Clean dependency footprint:** Implemented via `httpx` REST calls using the `x-goog-api-key` header (never passed in URL query strings, never logged or included in `repr(LLMConfig)`).
  3. **Token & cost efficiency:** Extracts `usageMetadata` (`promptTokenCount`, `candidatesTokenCount`, `totalTokenCount`) on every turn and accumulates across turns for `evaluation/usage_report.md`.
  4. **Provider isolation:** `AgentOrchestrator` depends only on `BaseLLMClient`, keeping provider HTTP details confined to `GeminiClient`.

---

## 3. Configuration & Credentials

Copy `.env.example` at the repository root to `.env` locally (never commit `.env` or include it in `code.zip`):

```dotenv
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-2.5-flash
GEMINI_BASE_URL=https://generativelanguage.googleapis.com/v1beta
LLM_TIMEOUT_SECONDS=60
LLM_MAX_RETRIES=3
```

`GeminiClient` raises `ConfigurationError` immediately if `GEMINI_API_KEY` is unset or still matches a placeholder. It handles:
- `401` / `403` -> `AuthenticationError` (no retry)
- `429` with quota/billing exhaustion signals -> `QuotaExhaustedError` (no retry)
- `429` transient rate limits & `5xx` / timeouts -> bounded exponential-backoff retries, then `RateLimitError`, `LLMTimeoutError`, or `LLMTransportError`
- Non-JSON / missing candidates / schema failures -> `MalformedResponseError`

---

## 4. Controlled Tool Registry (`tool_registry.py`)

All tools are strictly read-only, validated with Pydantic `ConfigDict(extra="forbid")`, and delegate directly to `MarketingDataEngine`:

| Tool Name | Purpose |
| --- | --- |
| `get_campaign_brief` | Brief metadata, qualifying outcome definition, and budget text |
| `get_case_evidence_bundle` | Summary of scopes, evaluated ads, peer ads, A/B tests, and `source_id`s |
| `get_eligible_scopes` | Market, audience, placement, `eligible` flag, and `max_spend_usd` |
| `get_ads_and_deliveries` | Campaign & peer creatives (with split carousel `media_files`) and filtered deliveries |
| `get_outcome_and_secondary_metrics` | Primary & secondary metrics, statuses, `settles_on`, `settles_after_deadline`, `meets_limit` |
| `get_ab_test_comparisons` | Completed A/B test arms, varied/fixed attributes, and pooled arm metrics |
| `get_video_segment_metrics` | Video playback drop-off and CTA clicks by millisecond timestamp range |
| `get_capacity_and_spend_constraints` | Eligibility flags, hard USD caps, and separate operational `remaining_capacity` metadata |

Unregistered tool calls (such as raw SQL attempts) raise `UnknownToolError`; invalid/extra arguments raise `ToolValidationError`.

---

## 5. Orchestration Loop & Economic Prose Schema

`AgentOrchestrator.run_case(...)` executes up to `max_iterations` turns:
1. Builds `AgentRequestContext` from `MarketingRequest` + `CampaignBrief`.
2. Sends `SYSTEM_PROMPT`, `build_user_prompt(context)`, and tool declarations to `BaseLLMClient.generate(...)`.
3. Validates and executes any requested `ToolCall`s, blocking repeated identical `(name, arguments)` calls to prevent infinite loops, and appends `ToolResult` messages.
4. Once the model returns text with no tool calls, validates JSON against `AgentAnalysisResponse` (which captures `interpreted_objective`, `economic_assumptions` including `per_ad_terms`, `projection_formula`, `rounding_rule`, and `attribution_requirements` for the 16 prose-based `net_value` requests, `unresolved_questions`, `reasoning_summary`, and `evidence_source_ids`). Free-form text cannot emit `allocations_json`.
5. Accumulates `TokenUsage` across all turns or raises `MaxIterationsExceededError` / `MalformedResponseError` cleanly.

---

## 6. Installation & Running Tests

From the `code/` directory:

```bash
pip install -r requirements.txt
python -m pytest
```

On Windows with Anaconda Python:

```powershell
Set-Location .\code
C:\Users\Sneha\anaconda3\python.exe -m pytest
```

Example programmatic usage (requires a real `GEMINI_API_KEY` in environment or `.env`):

```python
from agent import AgentOrchestrator, GeminiClient, LLMConfig, RequestContextBuilder, ToolRegistry
from data_engine import MarketingDataEngine

engine = MarketingDataEngine.from_repo_root()
client = GeminiClient(LLMConfig.from_env("../.env"))
orchestrator = AgentOrchestrator(client, ToolRegistry(engine), RequestContextBuilder(engine))
result = orchestrator.run_case("case_01", include_sample=True)
print(result.response.model_dump_json(indent=2))
print(result.usage)
```

---

## 7. Phase 2B / 2B.1 — Request Interpretation & Economic Formula Parsing

Phase 2B/2B.1 adds structured request interpretation (`code/agent/request_interpreter.py`), non-executable `Decimal` economic formula parsing & evaluation (`code/agent/economic_parser.py`), and provenance/conflict/constraint schemas (`code/agent/interpretation_schemas.py`):

- **Supported Formula Types (`EconomicFormulaSpec.formula_type`):**
  - `cost_per_outcome`: `spend_usd / qualifying_outcomes` (`outcome_quantity_kind="confirmed"`, requires `qualifying_outcomes > 0`).
  - `max_confirmed_outcomes`: `qualifying_outcomes` (`outcome_quantity_kind="confirmed"`).
  - `csv_unit_net_value`: `qualifying_outcomes * (outcome_value_usd - incentive_cost_usd) - spend_usd` (`outcome_quantity_kind="confirmed"`).
  - `per_ad_direct_contribution`: Extracts inline per-ad signed contributions from `question` prose (`effective_on <= as_of`, `outcome_quantity_kind="confirmed"`, never averaging across ads).
  - `projected_reservation_net_value`: Combines signed per-ad contribution and reservation price from active `ad_limits.reason` (`reported_on <= as_of`, `effective_on <= as_of`), `incentive_cost_usd`, and question projection/floor rules: `floor(reservation_price * (qualifying_outcomes / spend_usd)) * (contribution - incentive) - reservation_price` (`outcome_quantity_kind="projected"`).
  - `projected_fixed_block_outcomes`: Models the 10 indivisible fixed-block `max_confirmed_outcomes` cases (`FixedBlockProjectionSpec`, `FixedBlockOptionSpec`), computing `floor((quoted_block_usd / spend_usd) * qualifying_outcomes)` (`outcome_quantity_kind="projected"`, `at_most_one_block=True`, `allow_partial_blocks=False`).
  - `fixed_bundle_projected_outcomes`: Models the 2 inline 3-option fixed-bundle `max_confirmed_outcomes` cases (`FixedBundlePlanSpec`, `FixedBundleOptionSpec`, `FixedBundleLegSpec`), preserving per-option fixed prices, projected orders/installs/uninstalls, mutual exclusion, `non_proratable=True`, and account-wide vs. per-market secondary limits without picking an option.
  - `unresolved`: Returned whenever required economic terms, rounding rules, or incentives are missing, post-cutoff, incompatible (e.g., CSV `outcome_value_usd` coexisting with per-ad terms), or contradictory.
- **Minimum Confirmed-Outcome Constraints (`MinConfirmedOutcomesConstraint`):**
  - Extracts `"Require at least N confirmed outcomes before funding an unproven option."` across 40 scored cases (`applies_to="unproven_option"`, `requires_confirmed_only=True`). `check_min_confirmed_outcomes(...)` rejects `pending`, `projected`, `partial_window`, and `unavailable` outcomes.
- **Confirmed vs. Projected Semantics & Decimal Evaluation Rules:**
  - `outcome_quantity_kind` (`"confirmed"` vs. `"projected"`) explicitly prevents projected outcomes from ever masquerading as confirmed historical counts.
  - All monetary & ratio/floor calculations use Python `decimal.Decimal` (`ROUND_FLOOR` for whole-outcome floor operations, `ROUND_HALF_EVEN` for 2dp USD currency rounding) with zero `eval`/`exec` and zero epsilon hacks. Unsupported rounding rules or missing `incentive_cost_usd` are explicitly rejected rather than falling back to `round()` or `0.0`.
- **Completeness vs. Decision Readiness & Conflict Detection:**
  - `is_economic_formula_complete` requires `formula_type != "unresolved"`, zero `ambiguities`, zero `unknown_values` (including full `per_ad_terms` / `fixed_block_quote` coverage across every fundable `(ad_id, scope_id)` in `bundle.client_evaluations`), and zero `error`-severity conflicts.
  - `is_decision_ready` is tracked separately and is `True` only when `is_economic_formula_complete` is `True` AND at least one fundable option has confirmed outcomes passing the secondary guardrail (or a valid 3-option fixed-bundle plan). For example, `case_429` has `is_economic_formula_complete=True` while `is_decision_ready=False` because all fundable ads fail the secondary limit.
  - Authoritative CSV fields are never overridden by LLM claims; incompatible CSV vs. per-ad or LLM claims emit `ConflictFlag`.

---

## 8. Phase 2C — Multimodal Creative Evidence & Media Analysis (`code/multimodal`)

Phase 2C adds deterministic media asset mapping, persistent caching, and provider-independent multimodal analysis without altering Phase 1 or generating final decisions/allocations:

- **Deterministic Inventory (`inventory.py`):** Maps all `221` ads in `ads.sqlite` across `88` unique media files (`60` `.jpg` images, `28` `.mp4` videos), `6` multi-frame carousels (preserving exact `1..N` frame order), `8` text-only ads (`media_type="none"`), and `4` byte-identical file pairs (`SHA-256`). Validates JPEGs via Pillow and MP4 containers (`ftyp`/`moov`/`mvhd`/`hdlr` boxes) in pure Python to extract `duration_ms` and `has_audio_track`.
- **Persistent Checksum Cache (`cache.py`):** Keys entries by SHA-256 of `(checksum_sha256, media_type, provider, model, model_version, prompt_version, settings_hash)` (and order-sensitive combined frame checksums for carousels) so duplicate/shared assets hit cache and config changes automatically invalidate stale results.
- **Provenance & Guardrails (`schemas.py`, `image_analyzer.py`, `video_analyzer.py`, `provider.py`):**
  - Strictly separates direct visual observations (`visible_text_ocr`, `main_subjects`, `segments`) from `inferred_interpretations` and `unobservable_or_unknown`.
  - Enforces millisecond timestamp bounds `0 <= start_ms < end_ms <= duration_ms` against the container's deterministic `duration_ms`, and rejects fabricated audio transcripts when `audio_transcript_status != "available"`.
  - `GeminiMultimodalProvider` reuses `GeminiClient.generate_raw(...)` (inheriting `x-goog-api-key` header security, timeouts, retries, auth/quota/rate-limit errors, and `TokenUsage` tracking).
- **Read-Only Tool Registry Extensions (`agent/tool_registry.py`):** Exposes `get_creative_evidence`, `get_image_or_carousel_observations`, `get_video_observations`, and `get_media_asset_inventory`, each explicitly noting that creative observations never establish conversion or financial performance.
