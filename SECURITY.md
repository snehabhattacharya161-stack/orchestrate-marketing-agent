# Security Review & Hardening Report

This document summarizes the practical security posture, implemented controls, dependency audit checks, and known residual risks for **Campaign Intelligence** (`code/`, `backend/`, `frontend/`). This audit reflects verified source inspection and automated checks; no software system should be assumed completely invulnerable.

---

## 1. Secrets & Configuration Hygiene

- **No hardcoded credentials:** Static searches across `code/**/*.py`, `backend/**/*.py`, and `frontend/src/**/*.ts*` confirmed zero hardcoded Gemini/API keys (`AIza...`, `sk-...`) or machine-specific absolute user paths.
- **Environment-only secrets:** `GEMINI_API_KEY` is read strictly from `.env` or process environment variables via `code/agent/llm_client.py`. Backend API logs and exception handlers never log environment variables or API keys.
- **Frontend isolation:** `frontend/` contains only `VITE_API_BASE_URL` (public API origin) with zero API keys, database paths, or provider credentials.
- **Git & submission exclusions:** `.gitignore` excludes `.env`, `.env.*` (except `.env.example`), `.venv/`, `__pycache__/`, `.pytest_cache/`, `frontend/node_modules/`, and `frontend/dist/`. Submission staging explicitly omits `.env`, caches/virtualenvs, and `node_modules/`.

---

## 2. Database, Filesystem & Code-Execution Safety

- **Read-only SQLite access:** `code/data_engine/db.py` (`open_readonly_sqlite`) opens every dataset SQLite file using URI `?mode=ro` (`sqlite3.connect(uri, uri=True)`). All queries use parameterized `?` bindings (`build_in_placeholders`), eliminating SQL injection vectors from user input.
- **Zero dynamic execution:** Neither `code/` nor `backend/` uses `eval()` or `exec()` on LLM output or user input. Economic formulas (`code/agent/economic_parser.py`) use typed Pydantic schemas and `Decimal` arithmetic only.
- **Strict export & path boundaries:**
  - `GET /api/export/csv` and `GET /api/export/json` take zero path or filename parameters from clients and read strictly from `BackendSettings.output_csv_path`, which validates `.is_relative_to(repo_root)`.
  - `GET /api/decisions/{case_id}` enforces `^[A-Za-z0-9_-]+$` (`max_length=64`), rejecting path traversal payloads cleanly (`404`/`422`).
- **Original data protection:** `dataset/`, SQLite databases, and `output.csv` are never mutated by API requests (`POST /api/decisions` runs entirely in memory for both `existing_case` and `custom_question` modes).

---

## 3. API Input Validation, Error Disclosure & HTTP Hardening

- **Strict Pydantic validation:** `DecisionSubmitRequest` uses `ConfigDict(extra="forbid")`, regex pattern validation on IDs, ISO date validation (`YYYY-MM-DD`), decimal bounds (`budget_usd > 0`, `secondary_limit_pct` in `[0, 100]`), and refuses incomplete custom requests with HTTP `422` rather than fabricating answers.
- **Request-size & media-type enforcement:** `backend/app/main.py` enforces `max_request_bytes` (`65,536` bytes default, configurable `1024..1048576` via `BACKEND_MAX_REQUEST_BYTES`) returning `413 Payload Too Large`, and rejects non-JSON bodies on mutating requests with `415 Unsupported Media Type`.
- **Sanitized error handling:** `BackendDomainError`, `RequestValidationError`, and unhandled `Exception` handlers return structured `ErrorResponse` JSON without tracebacks, internal filesystem paths, or secret values.
- **CORS & HTTP security headers:**
  - Production guard: `BackendSettings` raises `ValueError` if wildcard `*` CORS is configured when `BACKEND_ENV=production`.
  - Security headers applied on responses: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`.
- **Bounded memory cache:** `_detail_cache` uses an `OrderedDict` capped at `550` entries (`max_detail_cache_entries`) to prevent unbounded memory growth under repeated `custom_question` calls.

---

## 4. Dependency Audit & Known Limitations

- **Frontend production dependencies (`npm audit --omit=dev`):**
  - After upgrading `react-router-dom` to `^7.18.7`, `npm audit --omit=dev` reported **0 vulnerabilities**.
  - Dev-only build/test tooling (`npm audit` including `devDependencies`) still reports moderate/high/critical advisories in transitive dev packages (`vite`/`vitest`/`esbuild` dev toolchain) that do not ship inside `frontend/dist/` production bundles.
- **Operational limitations:**
  - No authentication/rate-limiting layer is included because the backend targets single-tenant local or behind-proxy evaluation; if exposed on a public network, deploy behind a TLS-terminating reverse proxy with authentication and rate limiting.
  - Python dependency vulnerability scanning (`pip-audit`) was not available offline in this environment.
