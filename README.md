# Autonomous Research Analyst

A production-oriented, multi-agent **Autonomous Research Analyst** platform built with **FastAPI**, **LangGraph**, **Groq API**, **Tavily Search**, **SQLAlchemy** (PostgreSQL with automatic SQLite local fallback), and a **React + TypeScript + Tailwind CSS + Framer Motion + Recharts** editorial research workspace.

Unlike a simple chatbot, the system plans investigations, runs iterative web searches, fetches and summarizes documents under strict context-window budgets, cross-verifies claims against collected sources, generates reports **section by section**, and exports downloadable **PDF** and **Markdown** dossiers with clickable citations.

---

## Architecture

### Multi-Agent LangGraph Workflow

```text
User Query
   │
   ▼
Research Planner Agent ──► Structured ResearchPlan (Pydantic validated)
   │
   ▼
Research Supervisor (Init) ──► Selects priority questions within depth limits
   │
   ▼
Researcher Agent ──► Tavily Search → URL Deduplication → Safe Fetch → Map-Reduce Summarization
   │
   ▼
Information Verification Agent ──► Authority check, claim typing, contradiction & date audit
   │
   ▼
Research Supervisor (Evaluate)
   ├── More Research Needed (within hard caps) ──► Researcher Agent
   └── Sufficient Evidence / Limit Reached ──────► Report Writer Agent
                                                       │
                                                       ▼
                                          Section-by-Section Synthesis
                                          (Markdown + ReportLab PDF + Citations)
```

### Critical Context-Window Guardrails

Built specifically to run reliably on Groq free-tier models with constrained context windows and rate limits:

- **Token Budget Manager** (`backend/app/services/token_manager.py`): Estimates tokens conservatively (optional `tiktoken` with +10% safety buffer, or structural word/digit/JSON fallback), reserves output tokens + safety margin, and blocks or trims oversized payloads before every LLM call.
- **Token-Aware Chunking**: Overlapping paragraph/sentence-preserving chunks with `MAX_CHUNKS_PER_DOCUMENT` caps and preserved source IDs.
- **Hierarchical Map-Reduce Summarization** (`summarization.py`): Summarizes chunks independently, recursively reduces summary groups when combined summaries exceed budget, and caches document summaries by URL hash in the database.
- **Progressive Structured Memory**: Persists findings, verified claims, contradictions, and source records in PostgreSQL/SQLite rather than re-sending raw conversation history.
- **Deterministic Relevance Retrieval** (`retrieval.py`): BM25-inspired ranking and deduplication selecting only the highest-value evidence that fits inside each section's token budget (no mandatory vector DB).
- **Resilient Groq Client** (`llm_service.py`): Concurrency semaphore, `Retry-After` rate-limit handling with exponential backoff + jitter, immediate payload compaction on context-length errors (never blindly retrying oversized requests), and single-pass JSON schema repair.

---

## Project Structure

```text
autonomous-research-analyst/
├── backend/
│   ├── alembic/                  # Database migration configuration
│   ├── alembic.ini
│   ├── Dockerfile
│   ├── pytest.ini
│   ├── requirements.txt
│   └── app/
│       ├── main.py               # FastAPI app, CORS, /health, SPA static serving
│       ├── config.py             # Environment-driven settings & depth profiles
│       ├── api/
│       │   └── routes.py         # REST API + SSE /stream + PDF/MD downloads
│       ├── agents/
│       │   ├── planner.py        # Agent 1: Research Planner
│       │   ├── researcher.py     # Agent 2: Researcher
│       │   ├── verifier.py       # Agent 3: Information Verification
│       │   ├── supervisor.py     # Agent 4: Research Supervisor
│       │   └── report_writer.py  # Agent 5: Report Writer (section-by-section)
│       ├── graph/
│       │   ├── state.py          # Explicit ResearchGraphState TypedDict
│       │   └── workflow.py       # LangGraph StateGraph with hard-capped routing
│       ├── services/
│       │   ├── token_manager.py  # Token Budget Manager & token-aware chunker
│       │   ├── llm_service.py    # Groq API client (no hardcoded models)
│       │   ├── search_service.py # Provider-abstracted search (Tavily impl)
│       │   ├── document_service.py # SSRF-safe page fetcher & HTML extractor
│       │   ├── summarization.py  # Hierarchical map-reduce summarizer
│       │   ├── retrieval.py      # Token-budgeted relevance ranker
│       │   ├── report_service.py # Markdown assembler & ReportLab PDF generator
│       │   └── runner.py         # Async execution runner, DB checkpointing, SSE broker
│       ├── database/
│       │   ├── base.py
│       │   ├── models.py         # Sessions, Sources, Iterations, Events, Reports, Cache
│       │   └── session.py        # Async SQLAlchemy engine (Postgres + SQLite fallback)
│       ├── schemas/
│       │   ├── research.py       # Agent Pydantic models
│       │   └── api.py            # API request/response schemas
│       ├── utils/
│       │   ├── exceptions.py
│       │   ├── logging.py
│       │   └── url_utils.py      # Normalization, domain tiering, SSRF protection
│       └── tests/                # Comprehensive pytest unit & integration suite
├── frontend/
│   ├── src/
│   │   ├── components/           # AgentPipeline, ReportViewer, SourceExplorer, Composer, Charts
│   │   ├── pages/                # DashboardPage, WorkspacePage
│   │   ├── hooks/                # useTheme (dark/light persistence)
│   │   ├── services/api.ts       # Typed REST + SSE client
│   │   ├── types/research.ts     # Shared TypeScript interfaces
│   │   └── styles/index.css      # Editorial dark/light Tailwind design system
│   ├── package.json
│   └── vite.config.ts
├── Dockerfile                    # Multi-stage single-service production image
├── render.yaml                   # Render blueprint (Web Service + Free Postgres)
├── .env.example
└── PROJECT_STATUS.md
```

---

## Environment Variables

Copy `.env.example` to `.env` and configure:

| Variable | Required | Description |
| --- | --- | --- |
| `GROQ_API_KEY` | Yes (live runs) | Your Groq API key |
| `GROQ_MODEL` | Yes (live runs) | Exact model name from your Groq console (never hardcoded) |
| `MAX_CONTEXT_TOKENS` | Recommended | Model's documented context window (default `8192`) |
| `MAX_OUTPUT_TOKENS` | Recommended | Max output tokens per LLM call (default `1536`) |
| `TOKEN_SAFETY_MARGIN` | Optional | Safety headroom reserved per request (default `512`) |
| `TAVILY_API_KEY` | Yes (live runs) | Your Tavily Search API key |
| `DATABASE_URL` | Production | PostgreSQL URL (`postgresql://` / `postgres://` auto-normalized to asyncpg). Leave empty locally to use SQLite fallback. |
| `MAX_RESEARCH_ITERATIONS` | Optional | Hard cap across all depth presets (default `5`) |
| `MAX_TOTAL_LLM_CALLS` | Optional | Hard LLM call cap per session (default `60`) |
| `MAX_TOTAL_SEARCH_REQUESTS` | Optional | Hard search request cap per session (default `30`) |
| `MAX_EXECUTION_TIME_SECONDS` | Optional | Wall-clock time cap per session (default `420`) |
| `CORS_ORIGINS` | Production | Comma-separated allowed origins |

> **Security Note:** Never commit `.env` or real API keys. Live research fails cleanly with HTTP `503` and explicit setup instructions if required keys are missing.

---

## Local Development Setup

### 1. Backend

```bash
cd backend
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

- Health check: `http://localhost:8000/health`
- Interactive OpenAPI docs: `http://localhost:8000/docs`

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` and `/health` automatically to `http://127.0.0.1:8000`.

### 3. Running Automated Tests

All tests mock external LLM and search APIs — **no paid API keys are required**:

```bash
cd backend
pytest -v
```

---

## API Endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/health` | Service & database health check |
| `GET` | `/api/stats` | Dashboard metrics & runtime config readiness |
| `GET` | `/api/research` | List/search persisted research sessions (`?q=`) |
| `POST` | `/api/research/start` | Launch a new multi-agent research session |
| `GET` | `/api/research/{id}` | Full session state, plan, findings, iterations |
| `GET` | `/api/research/{id}/status` | Lightweight status, progress, token counters |
| `GET` | `/api/research/{id}/progress` | Stored events & iteration history |
| `GET` | `/api/research/{id}/stream` | Real-time Server-Sent Events (SSE) progress stream |
| `GET` | `/api/research/{id}/sources` | Deduplicated sources with verification metadata |
| `GET` | `/api/research/{id}/report` | Final report sections, markdown, and references |
| `GET` | `/api/research/{id}/download/pdf` | Download styled ReportLab PDF with clickable links |
| `GET` | `/api/research/{id}/download/markdown` | Download full Markdown report |
| `POST` | `/api/research/{id}/cancel` | Cooperatively cancel an active session |
| `DELETE` | `/api/research/{id}` | Delete a research session |

---

## Deploying to Render

This repo includes a multi-stage `Dockerfile` and `render.yaml` Blueprint for a **single-service deployment** (FastAPI serves both `/api/*` and the built React SPA) connected to Render PostgreSQL.

1. Push the repository to GitHub/GitLab.
2. In Render, choose **New → Blueprint** and select this repository.
3. Render provisions the free PostgreSQL database (`research-analyst-db`) and web service (`autonomous-research-analyst`).
4. Set the secret environment variables in the Render dashboard:
   - `GROQ_API_KEY`
   - `GROQ_MODEL`
   - `TAVILY_API_KEY`
   - `CORS_ORIGINS` (your Render service URL, e.g. `https://autonomous-research-analyst.onrender.com`)
5. Deploy. Render validates readiness against `GET /health`.

### Free-Tier Notes & Production Upgrade Path

- **Free-tier execution**: Background research tasks run in-process via `asyncio.Task` with checkpoints persisted continuously to PostgreSQL (no local filesystem dependency).
- **Render free-tier spin-down**: Long deep-research runs could be interrupted if a free instance restarts or hits idle spin-down; use **Quick** or **Standard** depth on free hosting.
- **Production upgrade path**: Replace `ResearchRunner` with a dedicated worker queue (Redis + `arq` or Celery) and add `pgvector` embeddings inside `ContextRetriever` for large multi-session semantic recall.
