# Deployment & Operations Guide

This guide covers local development, production builds, deploying the **FastAPI Backend (`backend/`) on Render**, and deploying the **React + Vite Frontend (`frontend/`) on Vercel** from GitHub.

---

## 1. Prerequisites

- Python `3.11+` (tested on Python `3.13.9`)
- Node.js `20+` and npm `10+` (tested on Node `22.23.1`, npm `10.9.8`)
- Existing `dataset/`, `code/`, `backend/`, `frontend/`, `code/.cache/creative_cache.json`, and validated `output.csv` at repository root

---

## 2. Environment Variables

Copy templates before running locally (never commit `.env` files):

```bash
cp .env.example .env
cp frontend/.env.example frontend/.env
```

### Root `.env` (Backend & Pipeline)

| Variable | Default | Description |
| --- | --- | --- |
| `BACKEND_ENV` | `development` | Set to `production` in deployed environments (enforces non-wildcard CORS). |
| `BACKEND_HOST` | `127.0.0.1` | Bind host for Uvicorn (`0.0.0.0` behind container/reverse proxy). |
| `BACKEND_PORT` | `8000` | Bind port for FastAPI server (`PORT` is also honored when set). |
| `BACKEND_LOG_LEVEL` | `INFO` | Uvicorn/application log level. |
| `BACKEND_CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173` | Comma-separated explicit origin allowlist for browser clients (for example, your deployed Vercel URL). |
| `BACKEND_MAX_REQUEST_BYTES` | `65536` | Request body size limit in bytes (`1024..1048576`). |
| `BACKEND_DISABLE_DOCS` | `false` | Set `true` in locked-down production to disable `/docs`, `/redoc`, and `/openapi.json`. |
| `ORCHESTRATE_OUTPUT_CSV` | `output.csv` | Path inside repository root to the validated 500-row CSV. |
| `GEMINI_API_KEY` | *(blank)* | Required only when refreshing multimodal cache or running live LLM commands (not needed for backend startup/API serving). |

### Frontend (`frontend/.env` and Vercel Environment Variables)

| Variable | Default | Description |
| --- | --- | --- |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000` | Public HTTPS URL of the deployed FastAPI backend reachable by users' browsers. Keep secrets and API keys out of `VITE_*` variables. |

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

## 4. Deploy Frontend to Vercel (from GitHub)

The React + TypeScript + Vite dashboard lives inside `frontend/`, with SPA routing configured in [frontend/vercel.json](frontend/vercel.json).

### Step 1: Import the GitHub Repository into Vercel
1. Push your repository to GitHub (confirm `.env`, `frontend/.env`, `log.txt`, and `*.zip` are not tracked or staged).
2. Log in to **Vercel**, click **Add New... -> Project**, and import your GitHub repository.

### Step 2: Select `frontend` as the Root Directory
- In **Root Directory**, click **Edit** and select **`frontend`**.

### Step 3: Configure Vite as the Framework
- Confirm **Framework Preset** is set to **`Vite`**.

### Step 4: Configure Build and Output Settings
Verify the build and output settings (also declared in [frontend/vercel.json](frontend/vercel.json)):
- **Install Command:** `npm install`
- **Build Command:** `npm run build`
- **Output Directory:** `dist`

*(The rewrite rule `/(.*) -> /index.html` in [frontend/vercel.json](frontend/vercel.json) preserves SPA routing on direct page loads and browser refreshes.)*

- You may click **Deploy** right away even before the backend URL is configured: the frontend builds cleanly and displays `API Offline` gracefully until `VITE_API_BASE_URL` is added.

### Step 5: Add `VITE_API_BASE_URL` Using the Actual Render Backend URL
1. Once your Render backend is live (Section 5), open your Vercel project -> **Settings** -> **Environment Variables**.
2. Add `VITE_API_BASE_URL` with your actual Render backend HTTPS URL (no trailing slash), for example `https://your-render-backend-url.onrender.com`.
3. Select the target environments (**Production**, **Preview**, etc.) and click **Save**.

### Step 6: Redeploy After Changing Environment Variables
Vite bakes `VITE_*` variables into the static bundle during `npm run build`, so saved variable changes require a new deployment:
1. Open **Deployments** in Vercel, click `...` on the latest deployment, and select **Redeploy**.
2. On Render, update `BACKEND_CORS_ORIGINS` to your deployed Vercel origin (`https://<your-vercel-app>.vercel.app`, no trailing slash) and let Render restart.

### Step 7: Verify Frontend-to-Backend Communication
1. Open your deployed Vercel URL (`https://<your-vercel-app>.vercel.app`).
2. Confirm the header status badge reads **`API Connected (500 cases)`**, portfolio KPIs and charts load from `/api/portfolio/summary`, and refreshing a nested route such as `/decisions/case_36` loads cleanly without a `404`.

---

## 5. Deploy Backend to Render (from GitHub)

The FastAPI backend (`backend.app.main:app`) is configured in the root-level Blueprint file [render.yaml](render.yaml). It uses `backend/requirements.txt` and opens `dataset/` (`8` SQLite databases via `?mode=ro`), `output.csv` (LF line endings), and `code/.cache/creative_cache.json` read-only from the repository root.

### Step 1: Verify Required Data & Push to GitHub
1. Confirm `dataset/`, `output.csv` (with LF line endings), `code/.cache/creative_cache.json`, and `render.yaml` are committed to your `main` branch on GitHub.
2. Confirm `.env`, `frontend/.env`, `log.txt`, and `*.zip` remain excluded via `.gitignore`.

### Step 2: Connect the GitHub Repository on Render
1. Log in to **Render** -> **New +** -> **Blueprint** (to read [render.yaml](render.yaml) automatically) or **Web Service**.
2. Select your GitHub repository and choose the **`main`** branch.

### Step 3: Verify Service Settings
Confirm these settings (pre-filled automatically if importing [render.yaml](render.yaml)):
- **Service Type:** `Web Service`
- **Runtime:** `Python`
- **Branch:** `main`
- **Build Command:** `pip install -r backend/requirements.txt`
- **Start Command:** `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`
- **Health Check Path:** `/api/health`

### Step 4: Configure Environment Variables
Confirm these environment variables in Render -> **Environment**:
- `PYTHON_VERSION=3.13.9`
- `BACKEND_ENV=production`
- `BACKEND_LOG_LEVEL=INFO`
- `BACKEND_DISABLE_DOCS=true`
- `BACKEND_MAX_REQUEST_BYTES=65536`
- `ORCHESTRATE_OUTPUT_CSV=output.csv`
- `BACKEND_CORS_ORIGINS=https://example.com` *(temporary safe placeholder until you deploy Vercel; never use `*` in production)*

### Step 5: Deploy & Find Your Render Service URL
1. Click **Deploy** / **Apply** in Render and wait for the build and `/api/health` check to succeed.
2. Copy your public Render service URL from the top of the Render service dashboard (for example `https://orchestrate-marketing-api.onrender.com`).

### Step 6: Test `/api/health`
Run a health request against your Render URL:

```bash
curl -fsS https://<your-render-service>.onrender.com/api/health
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

### Step 7: Link Render CORS After Deploying Vercel
1. Set `VITE_API_BASE_URL=https://<your-render-service>.onrender.com` in Vercel (Section 4, Step 4) and redeploy Vercel.
2. Copy your live Vercel URL (`https://<your-vercel-app>.vercel.app`, no trailing slash).
3. In Render -> **Environment**, replace `BACKEND_CORS_ORIGINS=https://example.com` with `BACKEND_CORS_ORIGINS=https://<your-vercel-app>.vercel.app`, save changes, and let Render redeploy/restart.

---

## 6. Local Health Check Verification

Once your local FastAPI backend is running, verify readiness:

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
