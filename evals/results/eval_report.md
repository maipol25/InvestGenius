# ValueGuard Evaluation Report (6 Tickers)

- **Evaluated At**: `2026-12-16T07:38:07.769070Z`

## 1. Benchmark Comparison Summary

| Metric | Baseline Direct-LLM | ValueGuard (MCP + Python + Critic Guardrail) |
| :--- | :---: | :---: |
| **Numerical Grounding Accuracy** | 25.7% (9/35) | **99.1% (112/113)** |
| **Zero-Hallucination Report Pass Rate** | 0.0% | **83.3%** |
| **End-to-End Latency (P50 / P95)** | Sequential est: 28716.5ms / 39622.0ms | **Parallel: 28496.0ms / 39325.2ms** (avg -260.5ms) |
| **Avg Tokens per Report** | - | 10850.0 (8541.2 in + 2308.8 out) |
| **Avg Cost per Report** | - | \$0.00 (`:free` tier) / ~\$0.0026 (Flash-tier equiv) |

## 2. Per-Ticker Breakdown

| Ticker | Market | Type | Baseline Acc | ValueGuard Acc | Guardrail Pass | Retries | Parallel Latency | Tokens |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `AAPL` | US | EQUITY | 14.3% (1/7) | 100.0% (16/16) | PASS | 0 | 15492ms | 5654 |
| `0700.HK` | HK | EQUITY | 25.0% (1/4) | 100.0% (14/14) | PASS | 0 | 28436ms | 12725 |
| `VOO` | US | ETF | 40.0% (2/5) | 95.5% (21/22) | WARN | 2 | 40063ms | 18000 |
| `MSFT` | US | EQUITY | 28.6% (2/7) | 100.0% (22/22) | PASS | 1 | 28556ms | 11608 |
| `9988.HK` | HK | EQUITY | 14.3% (1/7) | 100.0% (21/21) | PASS | 0 | 20595ms | 5959 |
| `QQQM` | US | ETF | 40.0% (2/5) | 100.0% (18/18) | PASS | 1 | 37112ms | 11154 |
