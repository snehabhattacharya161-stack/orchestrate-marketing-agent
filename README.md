# Orchestrate Marketing Intelligence Agent

**An AI-assisted marketing budget allocation and campaign intelligence system.**

\<p align="center">   \<img src="[https://img.shields.io/badge/ORCHESTRATE-Marketing_Intelligence_Agent-E63946?style=for-the-badge](https://img.shields.io/badge/ORCHESTRATE-Marketing_Intelligence_Agent-E63946?style=for-the-badge)" alt="Orchestrate Marketing Intelligence Agent" /> \</p>

\<p align="center">   \<img src="[https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white](https://img.shields.io/badge/Python-3776AB?style=for-the-badge\&logo=python\&logoColor=white)" alt="Python" />   \<img src="[https://img.shields.io/badge/Gemini_API-8E75B2?style=for-the-badge&logo=googlegemini&logoColor=white](https://img.shields.io/badge/Gemini_API-8E75B2?style=for-the-badge\&logo=googlegemini\&logoColor=white)" alt="Gemini API" />   \<img src="[https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge\&logo=fastapi\&logoColor=white)" alt="FastAPI" />   \<img src="[https://img.shields.io/badge/Pydantic-E92063?style=for-the-badge&logo=pydantic&logoColor=white](https://img.shields.io/badge/Pydantic-E92063?style=for-the-badge\&logo=pydantic\&logoColor=white)" alt="Pydantic" />   \<img src="[https://img.shields.io/badge/React-20232A?style=for-the-badge&logo=react&logoColor=61DAFB](https://img.shields.io/badge/React-20232A?style=for-the-badge\&logo=react\&logoColor=61DAFB)" alt="React" />   \<img src="[https://img.shields.io/badge/TypeScript-3178C6?style=for-the-badge&logo=typescript&logoColor=white](https://img.shields.io/badge/TypeScript-3178C6?style=for-the-badge\&logo=typescript\&logoColor=white)" alt="TypeScript" />   \<img src="[https://img.shields.io/badge/Vite-646CFF?style=for-the-badge&logo=vite&logoColor=white](https://img.shields.io/badge/Vite-646CFF?style=for-the-badge\&logo=vite\&logoColor=white)" alt="Vite" />   \<img src="[https://img.shields.io/badge/Tailwind_CSS-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white](https://img.shields.io/badge/Tailwind_CSS-06B6D4?style=for-the-badge\&logo=tailwindcss\&logoColor=white)" alt="Tailwind CSS" />   \<img src="[https://img.shields.io/badge/Pandas-150458?style=for-the-badge&logo=pandas&logoColor=white](https://img.shields.io/badge/Pandas-150458?style=for-the-badge\&logo=pandas\&logoColor=white)" alt="Pandas" />   \<img src="[https://img.shields.io/badge/SQLite-003B57?style=for-the-badge&logo=sqlite&logoColor=white](https://img.shields.io/badge/SQLite-003B57?style=for-the-badge\&logo=sqlite\&logoColor=white)" alt="SQLite" />   \<img src="[https://img.shields.io/badge/Recharts-22B5BF?style=for-the-badge](https://img.shields.io/badge/Recharts-22B5BF?style=for-the-badge)" alt="Recharts" /> \</p>

\<p align="center">   \<b>HackerRank Orchestrate · December 2026\</b>\<br/>   \<i>Challenge: Are the Campaigns Working?\</i> \</p>

---

## Overview

Marketing agencies often need to decide how to distribute a client's remaining campaign budget across competing advertisements, placements, and audiences. These decisions must account for campaign objectives, performance evidence, spending limits, deadlines, and creative restrictions.

This project implements an agent-driven campaign intelligence system that evaluates available evidence and produces budget allocation recommendations.

It combines a Python decision pipeline, multimodal creative analysis, a FastAPI backend, and a React dashboard.

The system is designed to distinguish between **confirmed performance evidence and projected outcomes**, enforce deterministic financial constraints, and provide traceable explanations for its recommendations.

## Key Features

- **Campaign budget allocation:** Recommends eligible advertisements, placements, and spending amounts while respecting budget and campaign constraints.
- **Request interpretation:** Converts natural-language marketing requests into structured decision requirements.
- **Evidence retrieval:** Uses campaign briefs, delivery reports, outcome data, secondary metrics, and historical comparisons.
- **Creative intelligence:** Supports analysis of advertising copy, images, and video evidence when relevant to a decision.
- **A/B test analysis:** Evaluates completed experiments and identifies conditions that may invalidate causal comparisons.
- **Independent validation:** Checks proposed allocations against financial constraints, eligibility rules, and decision guardrails.
- **Decision explanations:** Produces supporting metrics, evidence references, creative recommendations, and rationales.
- **Interactive dashboard:** Provides campaign summaries, decision details, creative analysis, and reporting through a React interface.
- **API integration:** Exposes decision and portfolio information through FastAPI endpoints.

## System Architecture

The application is divided into four major layers.

```mermaid
flowchart TD
    A["Marketing Request"] --> B["Request Interpreter"]
    B --> C["Agent Orchestrator"]
    C --> D["Data & Evidence Engine"]
    C --> E["Creative Analysis"]
    D --> F["Decision Engine"]
    E --> F
    F --> G["Budget Optimizer"]
    G --> H["Independent Validator"]
    H --> I["Output Composer"]
    I --> J["Validated Campaign Decisions"]
    J --> K["FastAPI Backend"]
    K --> L["React Dashboard"]
```

### 1. Agent Layer

Located in `code/agent/`.

Responsible for:
- Interpreting natural-language requests.
- Extracting budget, objective, metric, and constraint information.
- Coordinating the decision workflow.
- Managing structured agent outputs and model interactions.

### 2. Data and Evidence Engine

Located in `code/data_engine/`.

Responsible for:
- Loading campaign and advertisement information.
- Retrieving delivery and performance evidence.
- Calculating relevant metrics.
- Applying reporting-date and evidence-availability constraints.
- Managing campaign scopes, spending limits, and temporal information.

### 3. Decision and Validation Engine

Located in `code/decision_engine/`.

Responsible for:
- Evaluating campaign opportunities.
- Optimizing budget allocations.
- Analyzing completed A/B comparisons.
- Planning future experiments where evidence is insufficient.
- Validating financial and campaign constraints independently.
- Composing structured decision outputs.

### 4. Application Layer

- `backend/`: FastAPI services, API routes, configuration, and backend tests.
- `frontend/`: React, TypeScript, Vite, and dashboard components.

The backend reuses the Python decision pipeline rather than maintaining a separate implementation of the allocation logic.

## Technology Stack

| Layer | Technologies |
|---|---|
| Programming | Python, TypeScript, JavaScript |
| Agent and interpretation | Python, Gemini API |
| Data processing | Pandas, SQLite |
| Optimization | Deterministic optimization, Decimal arithmetic |
| Backend | FastAPI, Pydantic, Uvicorn |
| Frontend | React, Vite, Tailwind CSS |
| Visualization | Recharts |
| Testing | Pytest, Vitest |
| Version control | Git, GitHub |

## Project Structure

```text
orchestrate-marketing-agent/
│
├── backend/
│   └── app/
│       ├── api/
│       ├── core/
│       │   ├── schemas/
│       │   └── services/
│       └── tests/
│
├── code/
│   ├── agent/
│   ├── data_engine/
│   ├── decision_engine/
│   ├── evaluation/
│   ├── multimodal/
│   ├── tests/
│   └── main.py
│
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── api/
│   │   └── types/
│   ├── package.json
│   └── vite.config.ts
│
├── .env.example
├── .gitignore
├── DEPLOYMENT.md
├── PROJECT_RESEARCH.md
├── README.md
└── SECURITY.md
```

## Getting Started

### Prerequisites

- Python 3.11 or later
- Node.js and npm
- Git
- A Gemini API key for live model-dependent functionality

**Important:** The original HackerRank challenge dataset is not included in this portfolio repository. Obtain the authorized challenge dataset separately and place its files in the expected project locations before running dataset-dependent workflows.

### 1. Clone the repository

```bash
git clone https://github.com/snehabhattacharya161-stack/orchestrate-marketing-agent.git
cd orchestrate-marketing-agent
```

### 2. Configure environment variables

Create a local environment file from the template:

**Windows PowerShell**
```powershell
Copy-Item .env.example .env
```

**macOS / Linux**
```bash
cp .env.example .env
```

Add your Gemini API key to `.env`:

```env
GEMINI_API_KEY=your_api_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
```

Never commit your real `.env` file or API credentials.

### 3. Install Python dependencies

For the agent:

```bash
pip install -r code/requirements.txt
```

For the backend:

```bash
pip install -r backend/requirements.txt
```

### 4. Run the Python pipeline

From the repository root:

```bash
python code/main.py
```

The pipeline expects the challenge data and configuration required by the implementation.

### 5. Start the FastAPI backend

From the repository root:

```bash
uvicorn backend.app.main:app --reload
```

The backend runs at:

`http://127.0.0.1:8000`

Interactive API documentation:

`http://127.0.0.1:8000/docs`

### 6. Start the React frontend

Open another terminal:

```bash
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

The frontend is available at:

`http://localhost:5173`

Keep the backend running while using the dashboard.

## API Overview

The FastAPI backend exposes endpoints for campaign decisions and portfolio information.

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | Backend and application health |
| `GET /api/decisions` | Retrieve and filter campaign decisions |
| `GET /api/decisions/{case_id}` | Retrieve an individual decision |
| `POST /api/decisions` | Evaluate a decision request |
| `GET /api/portfolio/summary` | Retrieve portfolio-level summaries |
| `GET /api/export/csv` | Export validated CSV results |
| `GET /api/export/json` | Export decision results as JSON |

See the interactive Swagger documentation at `/docs` for request and response schemas.

## Testing

### Backend tests

```bash
pytest backend/app/tests -v
```

### Agent and decision-engine tests

```bash
cd code
pytest tests -v
```

### Frontend checks

```bash
cd frontend
npm run typecheck
npm test
npm run build
```

## Evaluation and Results

The project includes an independent evaluation component under `code/evaluation/`.

The development evaluation reported:
- 500 scored requests processed.
- 37 reference cases used for calibration.
- 37 out of 37 calibration outputs matched.
- 500/500 internal evaluation checks passed in the reported run.

These are implementation-specific evaluation results, not proof of perfect real-world decision accuracy or independent external validation.

The evaluation process is intended to assess allocation validity, budget reconciliation, evidence usage, decision constraints, and output structure.

## Current Limitations and Future Improvements

The HackerRank AI interview highlighted several areas requiring further work:

1. **Semantic creative restriction detection:** Replace or supplement hand-written substring rules with more robust semantic analysis and paraphrase-based testing.
2. **Generalized economic parsing:** Improve interpretation of varied natural-language budget and spending expressions beyond narrowly matched patterns.
3. **Guardrail provenance:** Trace important decision thresholds, including the 6% fulfillment guardrail, to their original source and document their justification.
4. **Broader independent evaluation:** Expand the evaluator with more reference cases, adversarial inputs, and edge-case scenarios.

These are active improvement areas rather than capabilities claimed to be fully solved.

## Security

- API credentials are stored in local environment variables.
- `.env` files are excluded through `.gitignore`.
- Configuration templates contain placeholders rather than real credentials.

See [SECURITY.md](./SECURITY.md) for additional information.

## Challenge Context

Built for **HackerRank Orchestrate — December 2026**, under the challenge:

*Are the Campaigns Working?*

The original challenge focused on allocating remaining budgets across 30 client campaigns using campaign objectives, performance evidence, creative assets, and financial constraints.

This repository preserves the broader application implementation, including the Python agent, backend, and frontend. The original HackerRank submission package and this portfolio application are distinct deliverables.

## Author

**Sneha Bhattacharya**

B.Tech Information Technology | Government College of Engineering and Leather Technology

[GitHub](https://github.com/snehabhattacharya161-stack)

---

*Built as an exploration of agentic AI, deterministic decision systems, multimodal analysis, and full-stack application development.*
