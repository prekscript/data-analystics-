# Hybrid Data Analyst Agent

A security-first **Hybrid Data Analyst Agent** combining structured analytics (DuckDB + Pandas + SciPy/scikit-learn), unstructured RAG (ChromaDB + RAGAS-style evaluation), bounded LangGraph orchestration, a 5-layer guardrails layer, FastAPI SSE streaming, and a React + Tailwind + Recharts workbench.

## Architecture

- **Backend (`/backend`)**
  - `guardrails.py`: 5-layer safety layer
    1. Input & prompt-injection filter + upload validation (`.csv`, `.parquet`, `.pdf`, `.txt`, `.md`, 25 MB max, SQL identifier sanitization)
    2. `sqlglot` AST + regex read-only SQL validator (`SELECT` / `WITH` only, auto `LIMIT 10000`, read-only DuckDB connection)
    3. Python `ast` import/builtin/dunder whitelist + isolated subprocess runner (`10s` hard timeout)
    4. Bounded retry caps (`sql_retries < 2`, `rag_retries < 2`, `critic_retries < 1`, threshold `0.75`)
    5. Output PII redaction filter (emails, SSNs, phone numbers, API keys, Bearer tokens) + automated Data Confidence Badge
  - `state.py`: `AnalystState` TypedDict tracking retry counters, guardrail events, outputs, and traces
  - `nodes.py`: Structured `ROLE / RULES / INPUT / OUTPUT` prompt templates for all LLM nodes + LangGraph node implementations
  - `graph.py`: Compiled LangGraph `StateGraph` with bounded conditional edges
  - `storage.py`: DuckDB (structured) and ChromaDB (unstructured) manager with offline deterministic embeddings
  - `llm.py`: Dual-mode LLM adapter (supports OpenAI / Gemini / Anthropic when env keys are set; falls back transparently to a deterministic local engine)
  - `main.py`: FastAPI server (`/health`, `/datasets`, `/seed`, `/upload-structured`, `/upload-unstructured`, `/analyze-stream` SSE)
  - `sample_data/`: Auto-seeded `sales_data.csv` and `executive_notes.txt`
- **Frontend (`/frontend`)**
  - React (Vite) + TypeScript + Tailwind CSS v4 + Recharts + `react-markdown`
  - Upload sidebar with live DuckDB schema viewer and ChromaDB document/chunk inspector
  - Live SSE pipeline tracker with retry counters and Guardrail Status Badges
  - Dynamic Recharts panel, Markdown Executive Report canvas, and collapsible Audit & Guardrails Drawer

## Running Locally

### Backend (`:8000`)
```powershell
cd backend
uv venv .venv
uv pip install --system-certs --python .venv\Scripts\python.exe -r requirements.txt
.venv\Scripts\python.exe -m pytest -v tests/test_guardrails.py
.venv\Scripts\python.exe main.py
```

### Frontend (`:5173`)
```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

Open `http://127.0.0.1:5173` in your browser.
