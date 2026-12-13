# Deployment & Operations Guide

This guide documents environment configuration, local development startup, production builds, health checks, and reverse-proxy deployment for **Campaign Intelligence** (FastAPI backend + React/Vite frontend + deterministic decision engine). No specific paid hosting vendor is assumed.

---

## 1. Prerequisites

- Python `3.11+` (tested on Python `3.13.9`)
- Node.js `20+` and npm `10+` (tested on Node `22.23.1`, npm `10.9.8`)
- Existing `dataset/`, `code/`, `backend/`, `frontend/`, and validated `output.csv` at repository root

---

## 2. Environment Variables

Copy templates before running locally or in production (never commit `.env` files):

```bash
cp .env.example .env
cp frontend/.env.example frontend/.env
```

### Root `.env` (Backend & Pipeline)

| Variable | Default | Description |
| --- | --- | --- |
| `BACKEND_ENV` | `development` | Set to `production` in deployed environments (enforces non-wildcard CORS). |
| `BACKEND_HOST` | `127.0.0.1` | Bind host for Uvicorn (`0.0.0.0` behind container/reverse proxy). |
| `BACKEND_PORT` | `8000` | Bind port for FastAPI server. |
| `BACKEND_LOG_LEVEL` | `INFO` | Uvicorn/application log level. |
| `BACKEND_CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173` | Comma-separated explicit origin allowlist for browser clients. |
| `BACKEND_MAX_REQUEST_BYTES` | `65536` | Request body size limit in bytes (`1024..1048576`). |
| `BACKEND_DISABLE_DOCS` | `false` | Set `true` in locked-down production to disable `/docs`, `/redoc`, and `/openapi.json`. |
| `ORCHESTRATE_OUTPUT_CSV` | `output.csv` | Path inside repository root to the validated 500-row CSV. |
| `GEMINI_API_KEY` | *(blank)* | Required only when refreshing multimodal cache or running live LLM commands (not needed for backend startup/API serving). |

### Frontend `.env`

| Variable | Default | Description |
| --- | --- | --- |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000` | Public URL of the FastAPI backend reachable by users' browsers. |

---

## 3. Local Development

Install dependencies:

```bash
pip install -r backend/requirements.txt
cd frontend && npm install
```

Start backend (Terminal 1, from repository root):

```bash
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

Start frontend dev server (Terminal 2, from `frontend/`):

```bash
npm run dev
```

---

## 4. Production Build & Startup

### Step 1: Build Frontend Static Bundle

```bash
cd frontend
VITE_API_BASE_URL=https://api.example.com npm run build
```

Serve `frontend/dist/` behind any static web server or CDN (Nginx, Caddy, Apache, S3/CloudFront, etc.) with SPA fallback routing (`try_files $uri /index.html;`).

### Step 2: Run FastAPI Backend

```bash
export BACKEND_ENV=production
export BACKEND_CORS_ORIGINS=https://app.example.com
uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --workers 2
```

> **Note:** Each worker caches the 500-case CSV index, portfolio summary, pre-serialized JSON export, and up to 550 computed decision details in memory. Ordinary startup makes **zero** external Gemini API calls.

---

## 5. Render (Backend) + Vercel (Frontend) Cloud Deployment

### Storage & Dataset Safety Note

- `dataset/` (`131` files, `~25.07 MB`, max single file `3.78 MB`), `output.csv` (`~2.63 MB`), and `code/.cache/creative_cache.json` (`~245 KB`, `52` precomputed media analyses) are read-only application assets required by the backend (`open_readonly_sqlite` uses `?mode=ro`; `allow_live_media` defaults to `False`).
- Because the backend makes **zero** runtime SQLite, CSV, or cache writes to disk during HTTP serving, **Render's ephemeral filesystem works without a persistent disk**.
- Never commit `.env`, `frontend/.env`, `log.txt`, or competition submission archives (`*.zip`). Keep `code/.cache/creative_cache.json` tracked in GitHub (configured in `.gitignore`).

### Step 1: Deploy Backend on Render (from GitHub)

Use [render.yaml](render.yaml) or create a Web Service pointing to the repository root:

- **Runtime:** Python (`3.13.9`)
- **Build Command:** `pip install -r backend/requirements.txt`
- **Start Command:** `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`
- **Health Check Path:** `/api/health`
- **Environment Variables:**
  - `PYTHON_VERSION=3.13.9`
  - `BACKEND_ENV=production`
  - `BACKEND_LOG_LEVEL=INFO`
  - `BACKEND_DISABLE_DOCS=true`
  - `BACKEND_MAX_REQUEST_BYTES=65536`
  - `ORCHESTRATE_OUTPUT_CSV=output.csv`
  - `BACKEND_CORS_ORIGINS=https://<your-vercel-app>.vercel.app` (set/update after Step 2)

### Step 2: Deploy Frontend on Vercel (from GitHub)

Import the repository in Vercel with:

- **Root Directory:** `frontend`
- **Framework Preset:** `Vite`
- **Build Command:** `npm run build`
- **Output Directory:** `dist`
- **SPA Routing:** Configured in [frontend/vercel.json](frontend/vercel.json)
- **Environment Variables:**
  - `VITE_API_BASE_URL=https://<your-render-service>.onrender.com`

### Step 3: Link Render CORS to Vercel Domain

In the Render dashboard, set `BACKEND_CORS_ORIGINS=https://<your-vercel-app>.vercel.app` (comma-separated without trailing slashes if adding a custom domain) and trigger a manual redeploy/restart so Render applies the exact production origin allowlist.

---

## 6. Health Check Verification

Verify readiness after startup:

```bash
curl -fsS http://127.0.0.1:8000/api/health
```

Expected response (`HTTP 200`):

```json
{
  "status": "ok",
  "app_version": "1.0.0",
  "decision_engine_available": true,
  "dataset_available": true,
  "output_csv_available": true,
  "scored_case_count": 500,
  "creative_cache_entries": 52
}
```
