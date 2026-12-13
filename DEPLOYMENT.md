# Local Setup & Operations Guide

This guide explains how to clone, configure, run, and test **Campaign Intelligence** (Python deterministic marketing decision engine + FastAPI backend + React/TypeScript/Vite frontend) locally from the GitHub repository.

> **Important:** GitHub hosts the source code repository only—it does not host a live FastAPI server or execute the backend. To use the interactive dashboard, run the FastAPI backend and React frontend locally (or on your own Python/static hosting environment).

---

## 1. Prerequisites

- **Git**
- **Python `3.11+`** (tested on Python `3.13.9`)
- **Node.js `20+` and npm `10+`** (tested on Node `22.23.1`, npm `10.9.8`)
- Repository inputs (`dataset/`, `output.csv`, and `code/.cache/creative_cache.json` placed in their expected paths if excluded from a trimmed copy of the repo)

---

## 2. Clone & Install

### Step 1: Clone the GitHub Repository

```bash
git clone https://github.com/snehabhattacharya161-stack/orchestrate-marketing-agent.git
cd orchestrate-marketing-agent
```

### Step 2: Create a Python Virtual Environment & Install Backend Dependencies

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

> `backend/requirements.txt` includes all dependencies needed by both `backend/` and `code/` (`fastapi`, `uvicorn`, `pydantic`, `httpx`, `python-dotenv`, `Pillow`, `pytest`). You can also install decision-engine-only dependencies via `pip install -r code/requirements.txt`.

### Step 3: Install Frontend Dependencies

```bash
cd frontend
npm install
cd ..
```

---

## 3. Environment Configuration

Copy the template environment files locally without committing real `.env` files or API keys:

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

### Root `.env` (Backend & Pipeline)

| Variable | Default | Description |
| --- | --- | --- |
| `BACKEND_ENV` | `development` | Environment mode (`development` or `production`). Wildcard `*` CORS is rejected when `production`. |
| `BACKEND_HOST` | `127.0.0.1` | Bind host for local Uvicorn serving. |
| `BACKEND_PORT` | `8000` | Port for local Uvicorn serving (`PORT` is also supported if set). |
| `BACKEND_LOG_LEVEL` | `INFO` | Application logging verbosity. |
| `BACKEND_CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173` | Allowed frontend browser origins. |
| `BACKEND_MAX_REQUEST_BYTES` | `65536` | Request body size limit in bytes (`1024..1048576`). |
| `BACKEND_DISABLE_DOCS` | `false` | Set `true` to disable `/docs`, `/redoc`, and `/openapi.json`. |
| `ORCHESTRATE_OUTPUT_CSV` | `output.csv` | Path inside the repository root to the validated 500-case output CSV. |
| `GEMINI_API_KEY` | *(blank)* | Optional Google Gemini API key, only needed when running live multimodal cache warming rather than offline cached runs. |

### Frontend (`frontend/.env`)

| Variable | Default | Description |
| --- | --- | --- |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000` | Base URL of the running FastAPI backend. Keep API keys and secrets out of `VITE_*` variables. |

---

## 4. Run the Application Locally

### Terminal 1 — Start the FastAPI Backend

From the repository root (with your Python environment active):

```bash
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

Verify backend health in a browser or terminal:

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

Interactive OpenAPI docs are available locally at `http://127.0.0.1:8000/docs`.

### Terminal 2 — Start the React Frontend

```bash
cd frontend
npm run dev
```

Open `http://127.0.0.1:5173` in your browser while the FastAPI backend is running.

### Optional: Reproduce `output.csv` & Evaluation Reports Offline

From the repository root:

```bash
python code/main.py --no-live-media --calibrate
python code/evaluation/main.py
```

---

## 5. Run Tests & Local Production Build

### Backend Tests (from repository root)

```bash
pytest backend/app/tests -v
```

### Decision Engine, Agent & Multimodal Tests (from `code/`)

```bash
cd code
pytest -v
cd ..
```

### Frontend Typecheck, Tests & Production Bundle (from `frontend/`)

```bash
cd frontend
npm run typecheck
npm test
npm run build
```

To preview the compiled `frontend/dist/` bundle locally against the running backend on `http://127.0.0.1:8000`:

```bash
npm run preview
```
