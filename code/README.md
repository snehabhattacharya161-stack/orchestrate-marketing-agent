# HackerRank Orchestrate December 2026 — Solution Package

Deterministic marketing decision engine, request interpreter, multimodal creative evidence pipeline, and independent 500-case evaluator.

## Setup

```bash
pip install -r requirements.txt
```

Copy `.env.example` from the repository root to `.env` if running live Gemini creative inspection; deterministic reproduction and evaluation run offline using the persisted `code/.cache/creative_cache.json`.

## Reproduce `output.csv`

From the repository root (containing `dataset/` and `code/`):

```bash
python code/main.py --no-live-media --calibrate
```

## Run Evaluator & Traces

From the repository root:

```bash
python code/evaluation/main.py
```

Generates:
- `code/evaluation/evaluation.md` — Verdict, checks, and rationale for every scored request.
- `code/evaluation/usage_report.md` — Model calls and token usage telemetry.
- `code/evaluation/scored_agent_traces.jsonl` — Step-by-step execution traces for all 500 scored cases.

## Run Automated Tests

From `code/`:

```bash
pytest -v
```
