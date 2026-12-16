# ValueGuard — Master Engineering Specification (v1.0)

> **Instructions for AI Coding Agent (Antigravity):**
> You are acting as a Senior Full-Stack AI Engineer building **ValueGuard**.
> **CRITICAL EXECUTION RULE (Anti-Black-Box Protocol):**
> Do NOT generate the entire repository in one shot. You MUST strictly execute **one Milestone at a time** (Milestone 1 → 2 → 3 → 4). At the end of each Milestone, stop, provide exact terminal commands for the developer to run and verify, and wait for explicit approval before starting the next Milestone.

---

## 1. Product Vision & Positioning

* **Product Name**: **ValueGuard** (`AI Long-Term Value & Anti-FOMO Equity Research Agent`)
* **Target Users**: Everyday long-term retail investors seeking compound returns while avoiding buying at valuation peaks ("防追高 / Anti-FOMO").
* **Supported Markets**: US Equities, US ETFs, and Hong Kong Equities (e.g., `AAPL`, `NVDA`, `TTWO`, `VOO`, `QQQM`, `0700.HK`, `9988.HK`).
* **Language Support**: **Bilingual (EN / ZH)** with one-click UI toggle. Default language: **English (`en`)**. Generated LLM narratives must automatically match the user's selected language.
* **Dual-Layer Information Architecture**:
  * **Layer 1 (Beginner Decision View — Default Open)**: Zero-jargon dashboard answering 3 plain-language questions in 30 seconds: *Is it too expensive right now? Is it a quality long-term compounder? What could go wrong?*
  * **Layer 2 (Engineering & Audit View — Collapsible Drawer)**: Live SSE Agent Execution Trace, deterministic Python calculation breakdown, cross-currency alignment badge (`HKD/CNY/USD`), Guardrail verification badge, clickable news citations, and token/latency telemetry.
* **Compliance**: Every report and UI footer MUST display: *"For informational and research purposes only. Not financial advice."*

---

## 2. Hard Infrastructure & Resource Constraints

* **Target Deployment Server**: Tencent Cloud Lighthouse (Hong Kong Region), **2 vCPU / 2GB RAM / 40GB SSD** (~1.3GB available RAM alongside 2 existing projects).
* **Mandatory Memory & Deployment Rules**:
  1. **Total Memory Budget for ValueGuard Stack**: Strictly **≤ 550MB RAM** in production.
  2. **Zero Node.js Runtime in Production**: Build `Vite + React` locally (or via CI) into static files and serve via lightweight `nginx:alpine` (~20MB RAM). **NEVER run `npm run build` on the 2GB VPS.**
  3. **Container Memory Limits**: Define explicit `mem_limit` in `docker-compose.yml`:
     * `backend` (FastAPI + LangGraph + MCP): `350m`
     * `postgres` (`postgres:16-alpine` with tuned low-memory flags: `shared_buffers=32MB`, `max_connections=20`): `150m`
     * `frontend` (`nginx:alpine`): `40m`
  4. **VPS Pre-Deploy Checklist**: Configure 2GB Linux Swap before starting containers.
* **LLM Provider**: **OpenRouter API** (OpenAI-compatible endpoint `https://openrouter.ai/api/v1`), read exclusively from environment variable `OPENROUTER_API_KEY` (never hardcoded).
* **Zero-Key Free Data Sources (MVP)**:
  * Market & Financial Data: `yfinance` (free, no API key).
  * News & Catalysts: `yfinance` ticker news + `duckduckgo-search` (free, no API key).

---

## 3. Repository & Directory Structure

```text
valueguard/
├── MASTER_SPEC.md
├── .env.example                 # Template ONLY. Never commit .env
├── .gitignore
├── docker-compose.yml           # Production low-memory stack
├── nginx/
│   └── default.conf             # Static frontend + SSE reverse proxy (buffering off)
├── mcp_servers/
│   ├── market_data_mcp/
│   │   ├── server.py            # FastMCP server for equities, ETFs & FX normalization
│   │   ├── calculators.py       # Pure deterministic Python math (Valuation Thermometer, ratios)
│   │   └── fx_normalizer.py     # Handles HKD trading vs CNY/USD reporting mismatch
│   └── news_intel_mcp/
│       ├── server.py            # FastMCP server for 90-day news & risk search
│       └── providers.py         # Abstract NewsProvider (DDG+YF now; Tavily pluggable later)
├── backend/
│   ├── Dockerfile
│   ├── pyproject.toml / requirements.txt
│   ├── app/
│   │   ├── main.py              # FastAPI entrypoint
│   │   ├── config.py            # Pydantic Settings
│   │   ├── schemas/             # Pydantic v2 Data Contracts (Single Source of Truth)
│   │   │   ├── strategy.py
│   │   │   ├── market.py
│   │   │   └── report.py
│   │   ├── llm/
│   │   │   └── router.py        # Resilient OpenRouter Router (Semaphore + Backoff + Fallback)
│   │   ├── agents/
│   │   │   ├── state.py         # LangGraph TypedDict State
│   │   │   ├── graph.py         # StateGraph definition & conditional edges
│   │   │   ├── nodes.py         # Planner, Quant, News, Strategy/Debate, Critic, Composer
│   │   │   └── guardrail.py     # Deterministic numerical grounding checker
│   │   ├── db/
│   │   │   ├── database.py      # Async SQLAlchemy + PostgreSQL
│   │   │   ├── models.py        # reports, market_cache, rate_limits
│   │   │   └── seed_presets.py  # Script to pre-generate 5 preset demo reports
│   │   ├── strategies/
│   │   │   └── presets.json     # 3 built-in Strategy Playbooks
│   │   └── api/
│   │       └── routes.py        # REST + SSE Streaming endpoints + IP rate limiter
│   └── tests/
│       ├── test_market_mcp.py
│       ├── test_news_mcp.py
│       ├── test_guardrail.py
│       └── test_graph.py
├── frontend/
│   ├── package.json
│   ├── vite.config.ts
│   ├── tailwind.config.js
│   └── src/
│       ├── i18n/                # EN & ZH translation dictionaries
│       ├── types/               # TypeScript interfaces mirroring backend Pydantic schemas
│       ├── components/
│       │   ├── ValuationThermometer.tsx
│       │   ├── CompounderCards.tsx
│       │   ├── BullBearDebate.tsx
│       │   ├── RiskRadar.tsx
│       │   ├── PriceRangeChart.tsx
│       │   ├── StrategyDrawer.tsx
│       │   └── AgentTraceDrawer.tsx
│       └── App.tsx
└── evals/
    ├── tickers_30.json          # 30 benchmark tickers (US Equities, HK Equities, ETFs)
    ├── run_eval.py              # Automated evaluation harness (Accuracy, Latency, Cost)
    └── results/                 # Output JSON/Markdown evaluation reports
```

---

## 4. Data Contracts & Core Domain Logic

### 4.1 Asset-Type Auto-Routing (`EQUITY` vs `ETF`)

When fetching ticker metadata via `yfinance`, inspect `quoteType`:

* **`EQUITY` Mode** (e.g., `AAPL`, `NVDA`, `TTWO`, `0700.HK`): Run full corporate financial evaluation + currency normalization.
* **`ETF` Mode** (e.g., `VOO`, `QQQM`): Skip corporate ROE/FCF/Debt calculations (which do not exist for ETFs). Switch automatically to ETF evaluation metrics:
  1. **3-Year Price Position Percentile** (0–100%)
  2. **Expense Ratio** (lower is better; green ≤ 0.15%, yellow ≤ 0.40%, red > 0.40%)
  3. **3-Year Annualized Return (CAGR) & Max Drawdown** (calculated from 3Y daily close prices)
  4. **Dividend Yield & Top Holdings / Concentration Note**

### 4.2 Currency Normalization Rule (`fx_normalizer.py`)

* **Problem**: Many HK-listed stocks trade in `HKD` (`currency`), while financial statements are reported in `CNY` or `USD` (`financialCurrency`).
* **Deterministic Rule**:
  * Always inspect both `info["currency"]` and `info["financialCurrency"]`.
  * If they differ (e.g., `HKD` vs `CNY`), fetch real-time FX pair via `yfinance` (e.g., `CNYHKD=X`, `USDHKD=X`) and convert all numerator/denominator figures into `trading_currency` BEFORE computing ratios (P/FCF, EV/FCF, etc.).
  * Record `currency_audit: { trading_currency, reporting_currency, fx_rate_applied, normalized: bool }` in output so Layer 2 UI displays an explicit alignment badge.
* **Missing or Negative Data Rule**:
  * NEVER fabricate missing metrics. Return `null` (`N/A`) with an explicit reason.
  * For negative/distorted Trailing PE (e.g., `TTWO` during heavy pre-launch R&D cycles): mark `trailing_pe_status = "NEGATIVE_OR_DISTORTED"`, automatically evaluate `forward_pe` and `cash_to_debt` instead, and surface a plain-language note explaining why static PE is temporarily inapplicable.

### 4.3 Deterministic "Anti-FOMO" Valuation Thermometer (0–100 Score)

All calculations MUST execute in pure Python (`calculators.py`). Higher score = hotter/more expensive (higher chase risk).

* **Temperature Zones**:
  * `0–35`: **Cool / Value Zone** (Green — Lower chase risk)
  * `36–65`: **Fair / Neutral Zone** (Yellow — Reasonable for staggered DCA)
  * `66–100`: **Hot / Peak Risk Zone** (Red — High short-term FOMO risk)
* **Formula for `EQUITY`** (weighted average of available sub-scores; re-normalize weights if a field is `null`):
  1. **3Y Price Position Percentile (35%)**: `(current_price - low_3y) / (high_3y - low_3y) * 100`
  2. **Valuation Multiple Heat (30%)**: Compare `forward_pe` (fallback `trailing_pe`) against strategy's `max_fair_pe`.
  3. **Analyst Target Upside/Downside (20%)**: Compare `current_price` vs `targetMeanPrice` (trading above consensus target pushes score hotter).
  4. **Shareholder Yield Cushion (15%)**: Inverse heat from `fcf_yield + dividend_yield` (higher cash return cools down the score).
* **Formula for `ETF`**:
  1. **3Y Price Position Percentile (50%)**
  2. **Distance from 200-Day Moving Average (30%)**
  3. **Current Drawdown from 3Y High (20%)**

### 4.4 Strategy Playbook JSON Schema (`presets.json`)

Built-in 3 editable templates: `steady_compounder` (default), `growth_tech`, `dividend_defensive`.

```json
{
  "strategy_id": "steady_compounder",
  "name": { "en": "Steady Long-Term Compounder", "zh": "稳健长期复利策略" },
  "description": {
    "en": "Balances quality profitability, real cash flow, and reasonable entry price.",
    "zh": "兼顾高赚钱效率、真实自由现金流与防追高估值安全边际。"
  },
  "quant_rules": {
    "max_valuation_temp": 65,
    "min_roe_pct": 15.0,
    "require_positive_fcf": true,
    "min_revenue_growth_pct": 5.0,
    "max_debt_to_equity": 1.5,
    "max_fair_pe": 28.0
  },
  "qualitative_checks": [
    "Regulatory penalties, antitrust investigations, or major lawsuits in the last 90 days",
    "Management revenue/EPS guidance cuts or unexpected earnings misses",
    "Major insider/shareholder sell-offs or intensifying price-war competition"
  ],
  "custom_focus": ""
}
```

---

## 5. MCP Tool Layer Specification (2 FastMCP Servers)

### 5.1 `market-data-mcp`
* `get_asset_profile(ticker: str) -> AssetProfile`
* `get_equity_fundamentals(ticker: str) -> EquityFundamentals`
* `get_etf_fundamentals(ticker: str) -> EtfFundamentals`
* `get_price_history(ticker: str, period: str = "3y") -> list[PricePoint]`

### 5.2 `news-intel-mcp`
* `fetch_recent_news(ticker: str, queries: list[str], days: int = 90) -> list[NewsItem]`

---

## 6. Multi-Agent Orchestration (LangGraph + Resilient OpenRouter)
(Milestone 2)

## 7. Backend API, Database & Anti-Abuse
(Milestone 3)

## 8. Frontend UX/UI Specification
(Milestone 3)

## 9. Phased Execution Plan (4 Milestones — Mandatory Stop & Verify)
* **Milestone 1**: Scaffolding + Deterministic MCP Tool Layer (`market-data-mcp`, `news-intel-mcp`, Pydantic schemas, pytest, 4-ticker CLI verification).
* **Milestone 2**: Resilient OpenRouter Router + LangGraph Brain + Critic Guardrail.
* **Milestone 3**: Full-Stack Delivery (FastAPI SSE + PostgreSQL + Vite/React + Docker Compose).
* **Milestone 4**: 30-Ticker Automated LLM Eval Harness + Resume Documentation.
