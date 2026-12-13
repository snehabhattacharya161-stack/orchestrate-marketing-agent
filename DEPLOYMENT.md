# Local Setup & GitHub Pages Deployment Guide

This guide explains how to clone, configure, run, and test **Campaign Intelligence** locally, and how the React + TypeScript + Vite frontend (`frontend/`) is deployed as a static site using **GitHub Pages**.

> **Important Limitation:** GitHub Pages hosts **only** the static frontend (`frontend/dist`). It does **not** run Python or the FastAPI backend (`backend/`). Features that query live data or submit decisions require a running FastAPI backend (locally during development, or hosted separately via `VITE_API_BASE_URL`). Without a reachable backend, the dashboard gracefully shows **`API Offline`**.

---

## 1. Prerequisites

- **Git**
- **Python `3.11+`** (tested on Python `3.13.9`)
- **Node.js `20+` and npm `10+`** (tested on Node `22.23.1`, npm `10.9.8`)
- Repository inputs (`dataset/`, `output.csv`, and `code/.cache/creative_cache.json` placed in their expected paths if excluded from a trimmed checkout)

---

## 2. Clone & Install

### Step 1: Clone the Repository

```bash
git clone https://github.com/snehabhattacharya161-stack/orchestrate-marketing-agent.git
cd orchestrate-marketing-agent
```

### Step 2: Install Backend & Decision Engine Dependencies

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
```

**Windows PowerShell:**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
```

### Step 3: Install Frontend Dependencies

```bash
cd frontend
npm install
cd ..
```

---

## 3. Environment Configuration

Copy the template files locally without committing `.env` files or API keys:

**macOS / Linux:**

```bash
cp .env.example .env
cp frontend/.env.example frontend/.env
```

**Windows PowerShell:**

```powershell
Copy-Item .env.example .env
Copy-Item frontend/.env.example frontend/.env
```

- Root `.env` configures the FastAPI backend (`BACKEND_HOST=127.0.0.1`, `BACKEND_PORT=8000`, `BACKEND_CORS_ORIGINS`, `ORCHESTRATE_OUTPUT_CSV=output.csv`, and optional `GEMINI_API_KEY`).
- `frontend/.env` sets `VITE_API_BASE_URL=http://127.0.0.1:8000` for local development.

---

## 4. Run the Complete Application Locally

### Terminal 1 — Start the FastAPI Backend

From the repository root:

```bash
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

Verify backend health:

```bash
curl -fsS http://127.0.0.1:8000/api/health
```

### Terminal 2 — Start the React Frontend

```bash
cd frontend
npm run dev
```

Because [frontend/vite.config.ts](frontend/vite.config.ts) sets `base: "/orchestrate-marketing-agent/"`, open:

`http://127.0.0.1:5173/orchestrate-marketing-agent/`

Keep the FastAPI backend running while using the local dashboard.

### Optional: Reproduce `output.csv` & Evaluation Reports Offline

From the repository root:

```bash
python code/main.py --no-live-media --calibrate
python code/evaluation/main.py
```

---

## 5. Deploy the Static Frontend to GitHub Pages

Automated deployment is configured in [.github/workflows/deploy.yml](.github/workflows/deploy.yml) using the official GitHub Pages Actions (`actions/configure-pages`, `actions/upload-pages-artifact`, and `actions/deploy-pages`).

### Step 1: Enable GitHub Pages via GitHub Actions
1. Open `https://github.com/snehabhattacharya161-stack/orchestrate-marketing-agent` on GitHub.
2. Go to **Settings** -> **Pages**.
3. Under **Build and deployment**, set **Source** to **GitHub Actions**.

### Step 2: Trigger Deployment
- Any push to the **`main`** branch automatically runs `.github/workflows/deploy.yml`, installing dependencies with `npm ci` inside `frontend/`, building `frontend/dist/`, and publishing to GitHub Pages.
- You can also trigger a build manually from the **Actions** tab -> **Deploy Frontend to GitHub Pages** -> **Run workflow**.

### Step 3: Expected Published URL
- `https://snehabhattacharya161-stack.github.io/orchestrate-marketing-agent/`

> **Backend Compatibility Note:** GitHub Pages serves static HTML/JS/CSS only. To connect the published GitHub Pages UI to live API data, host the FastAPI backend (`backend/`) separately, add `https://snehabhattacharya161-stack.github.io` to `BACKEND_CORS_ORIGINS` on that backend, and configure `VITE_API_BASE_URL` for the production build.

---

## 6. Run Tests & Local Production Build

### Backend Tests (from repository root)

```bash
pytest backend/app/tests -v
```

### Decision Engine & Agent Tests (from `code/`)

```bash
cd code
pytest -v
cd ..
```

### Frontend Typecheck, Tests & Production Build (from `frontend/`)

```bash
cd frontend
npm run typecheck
npm test
npm run build
```
