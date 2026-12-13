# Model Usage & Token Report

## Multimodal Cache Population Run (Selective Asset Warming)

- **Provider:** `google-gemini`
- **Model:** `gemini-3.5-flash-lite`
- **Live API Model Calls:** 50
- **Cache Hits Reused:** 1 (`ad_221` from Phase 2C.1)
- **Input Tokens:** 161,177
- **Output Tokens:** 64,749
- **Total Tokens:** 225,926
- **Errors After Single Retry (`ad_220`):** 0

## Deterministic 500-Case Generation & Evaluation Run

- **Command:** `python code/main.py --no-live-media --calibrate`
- **Live LLM / Gemini Calls During 500-Case Run:** `0` (all required creative observations loaded from `code/.cache/creative_cache.json`)
- **Cost Note:** Monetary API billing rates for `gemini-3.5-flash-lite` are not hardcoded in repository source; token totals above reflect exact provider-reported usage from `warming_usage.json`.
