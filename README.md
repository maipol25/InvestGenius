# InvestGenius (投资天才) — AI Long-Term Value & Anti-FOMO Equity Research Terminal

> **Disclaimer**: *For informational and research purposes only. Not financial advice.*

**InvestGenius** is a production-ready, bilingual (**EN / 中文**) multi-agent equity and ETF research console designed for long-term retail investors. It separates **deterministic Python financial math** from **LLM narrative synthesis**, enforcing an automated **Critic Guardrail** that audits every number and news citation before any report reaches the user.

---

## Quick Start (No Docker — 1 Command!)

InvestGenius defaults to zero-config **SQLite** locally, so you can clone and run it directly from a terminal without installing Docker or PostgreSQL.

### 1. Clone & Configure

```bash
git clone https://github.com/maipol25/InvestGenius.git
cd InvestGenius
cp .env.example .env
# Edit .env and set OPENROUTER_API_KEY (free key from https://openrouter.ai)
```

### 2. Launch with One Command

- **Windows**: Double-click `start.bat` or run in PowerShell/CMD:
  ```powershell
  .\start.bat
  ```
- **macOS / Linux**:
  ```bash
  ./start.sh
  ```

The launcher automatically creates `.venv`, installs backend dependencies on first run, starts FastAPI + the frontend, and opens the app in your browser. Five pre-seeded bilingual demo reports (`VOO`, `QQQM`, `AAPL`, `NVDA`, `TTWO`) load in **<500ms** with zero LLM calls.

> **Tip**: Already have a Python environment? Run `python run.py` directly (pass `--dev` to run the Vite hot-reload dev server).

---

## Key Engineering Highlights

- **Deterministic Math + Zero-Hallucination Critic Guardrail**: All valuation metrics (2D Quality × Valuation anti-value-trap scoring, 3Y price position, 200D MA, CAGR, max drawdown, ratios) are computed in pure Python via FastMCP tools. A deterministic Python `critic_guardrail_node` cross-checks every numeric claim (±1.5% tolerance) and every news URL against raw MCP outputs, automatically routing mismatches back for self-correction (up to 2 retries) — raising numerical grounding accuracy from **25.7% to 99.1%** over a Direct-LLM baseline.
- **Asset-Type Auto-Routing (`EQUITY` vs `ETF`) & Cross-Currency Normalization (`HKD / CNY / USD`)**: Automatically detects ETFs (`VOO`, `QQQM`) vs. equities, handles negative/distorted Trailing PE via Forward PE/P/S/Cash-to-Debt fallbacks, and detects trading vs. financial reporting currency mismatches on Hong Kong equities (`0700.HK`, `9988.HK`) with live FX normalization and an explicit Currency Audit badge.
- **Parallel LangGraph Orchestration + Checkpointer + Optional HITL**: Fans out `quant_agent` and `news_agent` in parallel, persists graph state via LangGraph **Checkpointer**, supports an optional **Human-in-the-Loop (`interrupt` / `/api/analyze/resume`)** custom-focus confirmation step that resumes without re-running quant/news fetches, and protects free-tier LLM calls with a semaphore, exponential backoff, automatic model fallback chain, and 1-shot Pydantic JSON repair.
- **Filings Hybrid RAG (`PostgreSQL pgvector` + `BM25` + `RRF`)**: Upload annual reports (10-K / HKEX PDFs / research notes) per ticker into a bilingual Hybrid Search knowledge base combining PostgreSQL native `pgvector` (HNSW cosine index) + `tsvector` (GIN full-text BM25) + Reciprocal Rank Fusion + financial-term reranking, delivering grounded answers with exact **page-level citations** in both AI Copilot and deep reports.
- **LLM Observability, Zero-Token Alerts & Enterprise CI/CD**: Instrumented with **Langfuse (OpenTelemetry)** for full trace/latency/token/guardrail visibility (with automatic `PYTEST_CURRENT_TEST` isolation), **Alembic** async schema migrations, a pure-Python **zero-token daily portfolio anomaly monitor** (Telegram/Webhook push), **32 automated pytest tests**, and a **GitHub Actions → GHCR multi-stage Docker CI/CD** pipeline verified at **277 MiB** combined RAM (`app 215 MiB` + `pgvector/postgres 62 MiB`).
- **Dual Experience Modes (`Lite` vs. `Pro` Terminal) + Multimodal AI Copilot**: Toggle between a beginner-friendly **Lite** view, a dark **Pro Terminal**, and a multi-currency **Portfolio Dashboard**, paired with a draggable/resizable **AI Copilot** supporting screenshot/PDF/Excel uploads and an optional HMAC-signed super-account Login Gate.

---

## System Architecture

```mermaid
flowchart TD
    UI["Vite + React + Tailwind + Recharts (EN/ZH)\nServed by FastAPI (local) or nginx:alpine (VPS)"]
    API["FastAPI REST & SSE Stream\nOptional Auth Gate + Rate Limiter + Cache"]
    DB[("SQLite (local default) or PostgreSQL 16 (VPS)\nreports | market_cache | rate_limits")]

    UI <-->|"REST + SSE (proxy_buffering off)"| API
    API <--> DB

    subgraph LG["LangGraph Multi-Agent State Machine"]
        P["1. planner_node\nTicker validation & 3 risk queries"]
        Q["2a. quant_agent_node\nDeterministic math & 3Y history"]
        N["2b. news_agent_node\n90-day catalysts & red flags"]
        S["3. strategy_and_debate_node\nPython Traffic Lights + LLM Bull/Bear"]
        G{"4. critic_guardrail_node\nPure Python number & URL audit"}
        C["5. composer_node\nFinal AnalysisReport"]

        P --> Q
        P --> N
        Q --> S
        N --> S
        S --> G
        G -->|"FAIL & retry < 2\n(Self-Correction)"| S
        G -->|"PASS (or retry >= 2)"| C
    end

    MCP1["FastMCP: market-data-mcp\nyfinance + fx_normalizer + calculators"]
    MCP2["FastMCP: news-intel-mcp\nyfinance news + DuckDuckGo + SEC EDGAR"]
    LLM["Resilient OpenRouter Router\nSemaphore + Backoff + Fallback + JSON Repair"]

    API --> P
    P -.-> MCP1
    Q -.-> MCP1
    N -.-> MCP2
    P -.-> LLM
    S -.-> LLM
    C --> API
```

---

## Evaluation Benchmark (`evals/run_eval.py`)

Evaluated across a stratified live sample from `evals/tickers_30.json` (US Equities: `AAPL`, `MSFT`; HK Equities with FX normalization: `0700.HK`, `9988.HK`; US ETFs: `VOO`, `QQQM`) comparing a **Baseline Direct-LLM** against **InvestGenius (MCP + Deterministic Python + Critic Guardrail)**:

| Metric | Baseline Direct-LLM | InvestGenius (MCP + Python + Critic Guardrail) |
| :--- | :---: | :---: |
| **Numerical Grounding Accuracy** | 25.7% (9 / 35) | **99.1% (112 / 113)** |
| **Zero-Hallucination Report Pass Rate** | 0.0% | **83.3%** *(with auto self-correction)* |
| **End-to-End Latency (P50 / P95)** | Sequential est: 28.7s / 39.6s | **Parallel: 28.5s / 39.3s** |
| **Avg Tokens per Report** | — | ~10,850 tokens (8,541 in + 2,309 out) |
| **Avg Cost per Report** | — | **$0.00** (`:free` tier) / **~$0.0026** (Flash-tier equiv) |

Run the full 30-ticker benchmark yourself:

```bash
python evals/run_eval.py --limit 30
```

Full JSON & Markdown reports are written to `evals/results/`.

---

## Testing & CLI Runner

```bash
# Run all automated tests (MCP tools, FX normalizer, Guardrail, API, Auth Gate)
pytest backend/tests/

# Run the CLI end-to-end on any ticker
python backend/app/agents/cli_run.py NVDA
python backend/app/agents/cli_run.py 0700.HK --lang zh
```

---

## Production Deployment (Multi-Stage Docker + GHCR CI/CD — Verified 277 MiB RAM)

> **Rule**: Never run `npm run build` or `docker build` on a 2GB RAM VPS. GitHub Actions automatically runs all **32 pytest tests**, Alembic migration round-trips, and TypeScript builds, then pushes an immutable multi-stage image to **GHCR** (`ghcr.io/maipol25/investgenius:latest` & `:<git-sha>`).

```bash
# On VPS (2C2G Linux): pull pre-built immutable image + pgvector/postgres16
docker compose -f docker-compose.prod.yml pull
docker compose -f docker-compose.prod.yml up -d
docker stats --no-stream
# Verified production footprint: investgenius-app (~215 MiB) + investgenius-postgres (~62 MiB) = ~277 MiB
```

### Private Portfolio Persistence (Gitignored)

To keep your personal holdings strictly on your local machine and private VPS (never in Git), place a JSON file at `backend/data/private_portfolio.json` (gitignored). When present, InvestGenius automatically loads and persists your portfolio edits there (protected behind the Login Gate when `AUTH_USERNAME` / `AUTH_PASSWORD` are configured).

---

## Project Structure

```text
InvestGenius/
├── run.py                       # Zero-Docker cross-platform launcher (SQLite)
├── start.bat / start.sh         # One-click local startup scripts
├── docker-compose.yml           # Optional low-memory VPS stack (<= 540MB total)
├── nginx/default.conf           # Static SPA + SSE reverse proxy (proxy_buffering off)
├── mcp_servers/
│   ├── market_data_mcp/         # FastMCP: EQUITY/ETF routing, FX normalizer, Thermometer math
│   └── news_intel_mcp/          # FastMCP: 90-day yfinance + DuckDuckGo + SEC EDGAR
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI entrypoint, auth middleware & static SPA serving
│   │   ├── auth.py              # Stateless HMAC-SHA256 super-account cookie auth
│   │   ├── llm/router.py        # Resilient OpenRouter Router (Semaphore + Backoff + Fallback)
│   │   ├── agents/              # LangGraph StateGraph, nodes, deterministic guardrail, CLI runner
│   │   ├── db/                  # Async SQLAlchemy (SQLite / PostgreSQL), cache, rate limiter
│   │   ├── strategies/          # 3 editable Strategy Playbooks (EN/ZH)
│   │   └── api/routes.py        # REST + SSE Streaming + Auth + Private Portfolio endpoints
│   └── tests/                   # Automated pytest suite
├── frontend/                    # Vite + React + TypeScript + Tailwind + Recharts (EN/ZH)
└── evals/                       # 30-ticker benchmark dataset & automated eval harness
```

---

## License

Released under the [MIT License](LICENSE).
