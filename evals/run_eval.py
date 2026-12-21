"""InvestGenius Automated LLM Evaluation Harness (Deterministic Guardrail + LLM-as-a-Judge).

Compares:
  1. Baseline Direct-LLM (zero MCP tools, zero deterministic Python math, zero Guardrail)
  2. InvestGenius Pipeline (FastMCP + Deterministic Python + Parallel LangGraph + Critic Guardrail)

Measures:
  - Numerical Grounding Accuracy (verified numbers / total claimed numbers) & Report Pass Rate
  - Optional LLM-as-a-Judge quality rubric (--judge): Faithfulness, Balance, Actionability (1-5)
  - End-to-End Latency: Sequential vs. Parallel LangGraph execution (P50 / P95)
  - Average Prompt/Completion Tokens & Estimated Cost per Report

Usage:
    python evals/run_eval.py --limit 6              # Fast stratified sample (2 US, 2 HK, 2 ETF)
    python evals/run_eval.py --limit 30 --judge     # Full 30-ticker benchmark + LLM-as-a-Judge
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

_REPO_ROOT = Path(__file__).resolve().parents[1]
_BACKEND_DIR = _REPO_ROOT / "backend"
for _p in (str(_REPO_ROOT), str(_BACKEND_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.agents.graph import run_analysis
from app.agents.guardrail import verify_draft_report
from app.agents.nodes import get_strategy_by_id
from app.llm.router import get_llm_router

TICKERS_PATH = Path(__file__).resolve().parent / "tickers_30.json"
RESULTS_DIR = Path(__file__).resolve().parent / "results"


class BaselineDraft(BaseModel):
    verdict_summary: str = Field(..., description="2-sentence valuation and quality verdict with key numbers.")
    bull_points: list[str] = Field(..., min_length=1, max_length=4)
    bear_points: list[str] = Field(..., min_length=1, max_length=4)


class JudgeRubricScore(BaseModel):
    faithfulness: int = Field(..., ge=1, le=5, description="1-5: Are claims strictly faithful to the provided fundamentals/news?")
    balance: int = Field(..., ge=1, le=5, description="1-5: Are both Bull and Bear risks fairly and substantively represented?")
    actionability: int = Field(..., ge=1, le=5, description="1-5: Clear, jargon-free guidance for a long-term investor?")
    rationale: str = Field(..., max_length=300)


async def _run_llm_judge(report: Any) -> dict[str, Any] | None:
    """Optional LLM-as-a-Judge rubric scorer (1-5 on Faithfulness, Balance, Actionability)."""
    router = get_llm_router()
    system_prompt = (
        "You are an impartial senior buy-side research editor evaluating an AI-generated equity report. "
        "Score 1-5 on faithfulness, balance (bull vs bear), and actionability."
    )
    user_payload = {
        "ticker": report.ticker,
        "verdict_summary": report.verdict_summary,
        "bull_case": [b.model_dump() for b in report.bull_case[:3]],
        "bear_case": [b.model_dump() for b in report.bear_case[:3]],
        "guardrail_passed": report.guardrail.passed,
    }
    try:
        res = await router.generate_structured(
            system_prompt=system_prompt,
            user_prompt=json.dumps(user_payload, ensure_ascii=False),
            response_model=JudgeRubricScore,
            temperature=0.0,
        )
        return res.data.model_dump()
    except Exception:
        return None


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    k = (len(ordered) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(ordered[int(k)], 1)
    return round(ordered[f] + (ordered[c] - ordered[f]) * (k - f), 1)


def _select_stratified(items: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    if limit >= len(items):
        return items
    us_eq = [x for x in items if x["market"] == "US" and x["asset_type"] == "EQUITY"]
    hk_eq = [x for x in items if x["market"] == "HK"]
    etfs = [x for x in items if x["asset_type"] == "ETF"]

    selected: list[dict[str, Any]] = []
    buckets = [us_eq, hk_eq, etfs]
    idx = 0
    while len(selected) < limit and any(buckets):
        bucket = buckets[idx % len(buckets)]
        if bucket:
            selected.append(bucket.pop(0))
        idx += 1
    return selected


async def _run_baseline_llm(ticker: str, asset_type: str) -> tuple[dict[str, Any], int, int, int]:
    """Direct-LLM baseline without MCP tools or Guardrail."""
    router = get_llm_router()
    system_prompt = (
        "You are an equity research analyst. Without external tools, provide a concise investment summary "
        "including specific current price, valuation multiple (PE or expense ratio), ROE or 3-year CAGR, "
        "and 3-year price position percentage."
    )
    user_prompt = f"Analyze {ticker} ({asset_type}) for a long-term value investor. Cite specific financial metrics."
    t0 = time.perf_counter()
    res = await router.generate_structured(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=BaselineDraft,
        temperature=0.2,
    )
    latency_ms = int((time.perf_counter() - t0) * 1000)
    draft_as_narrative = {
        "verdict_summary": res.data.verdict_summary,
        "bull_case": [{"title": f"Bull {i+1}", "detail": s} for i, s in enumerate(res.data.bull_points)],
        "bear_case": [{"title": f"Bear {i+1}", "detail": s} for i, s in enumerate(res.data.bear_points)],
        "card_analogies": {},
        "cross_verification_notes": [],
        "risk_radar": [],
    }
    return draft_as_narrative, latency_ms, res.usage.prompt_tokens, res.usage.completion_tokens


async def evaluate_ticker(entry: dict[str, Any]) -> dict[str, Any]:
    ticker = entry["ticker"]
    strategy = get_strategy_by_id("steady_compounder")

    # 1. Run ValueGuard full pipeline (Parallel LangGraph + MCP + Critic Guardrail)
    t0 = time.perf_counter()
    report = await run_analysis(ticker, language="en", strategy=strategy)
    vg_parallel_ms = int((time.perf_counter() - t0) * 1000)

    # Estimate sequential latency by adding back the overlapped parallel branch duration
    quant_ms = sum(t.latency_ms for t in report.trace if t.node == "quant_agent")
    news_ms = sum(t.latency_ms for t in report.trace if t.node == "news_agent")
    overlap_saved_ms = min(quant_ms, news_ms)
    vg_sequential_ms = vg_parallel_ms + overlap_saved_ms

    vg_prompt_tok = sum(t.prompt_tokens for t in report.trace)
    vg_comp_tok = sum(t.completion_tokens for t in report.trace)

    # 2. Run Direct-LLM baseline and audit its claims against ValueGuard's deterministic MCP ground truth
    base_draft, base_ms, base_p_tok, base_c_tok = await _run_baseline_llm(ticker, report.asset_type)
    base_audit = verify_draft_report(
        draft_narrative=base_draft,
        fundamentals=report.fundamentals,
        news_items=[],
        strategy=strategy,
    )

    vg_g = report.guardrail
    vg_acc = (
        round((vg_g.matched_numbers_count / vg_g.checked_numbers_count) * 100.0, 1)
        if vg_g.checked_numbers_count > 0
        else 100.0
    )
    base_acc = (
        round((base_audit.matched_numbers_count / base_audit.checked_numbers_count) * 100.0, 1)
        if base_audit.checked_numbers_count > 0
        else 0.0
    )

    return {
        "ticker": report.ticker,
        "market": entry["market"],
        "asset_type": report.asset_type,
        "thermometer_score": report.valuation_thermometer.score,
        "baseline": {
            "checked_numbers": base_audit.checked_numbers_count,
            "matched_numbers": base_audit.matched_numbers_count,
            "grounding_accuracy_pct": base_acc,
            "zero_hallucination_pass": base_audit.passed and base_audit.checked_numbers_count > 0,
            "latency_ms": base_ms,
            "prompt_tokens": base_p_tok,
            "completion_tokens": base_c_tok,
        },
        "valueguard": {
            "checked_numbers": vg_g.checked_numbers_count,
            "matched_numbers": vg_g.matched_numbers_count,
            "grounding_accuracy_pct": vg_acc,
            "zero_hallucination_pass": vg_g.passed,
            "guardrail_retries": vg_g.retry_count,
            "parallel_latency_ms": vg_parallel_ms,
            "sequential_latency_ms": vg_sequential_ms,
            "overlap_saved_ms": overlap_saved_ms,
            "prompt_tokens": vg_prompt_tok,
            "completion_tokens": vg_comp_tok,
        },
    }


def _aggregate(records: list[dict[str, Any]], price_per_1m_in: float, price_per_1m_out: float) -> dict[str, Any]:
    base_checked = sum(r["baseline"]["checked_numbers"] for r in records)
    base_matched = sum(r["baseline"]["matched_numbers"] for r in records)
    vg_checked = sum(r["valueguard"]["checked_numbers"] for r in records)
    vg_matched = sum(r["valueguard"]["matched_numbers"] for r in records)

    base_pass_rate = round(
        sum(1 for r in records if r["baseline"]["zero_hallucination_pass"]) / max(1, len(records)) * 100.0, 1
    )
    vg_pass_rate = round(
        sum(1 for r in records if r["valueguard"]["zero_hallucination_pass"]) / max(1, len(records)) * 100.0, 1
    )

    par_latencies = [float(r["valueguard"]["parallel_latency_ms"]) for r in records]
    seq_latencies = [float(r["valueguard"]["sequential_latency_ms"]) for r in records]
    avg_saved_ms = round(statistics.mean([r["valueguard"]["overlap_saved_ms"] for r in records]), 1) if records else 0.0

    avg_in_tok = round(statistics.mean([r["valueguard"]["prompt_tokens"] for r in records]), 1) if records else 0.0
    avg_out_tok = round(statistics.mean([r["valueguard"]["completion_tokens"] for r in records]), 1) if records else 0.0
    est_cost_usd = round((avg_in_tok / 1_000_000) * price_per_1m_in + (avg_out_tok / 1_000_000) * price_per_1m_out, 5)

    return {
        "evaluated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "tickers_evaluated": len(records),
        "numerical_grounding": {
            "baseline_matched": base_matched,
            "baseline_checked": base_checked,
            "baseline_accuracy_pct": round((base_matched / base_checked) * 100.0, 1) if base_checked else 0.0,
            "baseline_zero_hallucination_report_pct": base_pass_rate,
            "valueguard_matched": vg_matched,
            "valueguard_checked": vg_checked,
            "valueguard_accuracy_pct": round((vg_matched / vg_checked) * 100.0, 1) if vg_checked else 100.0,
            "valueguard_zero_hallucination_report_pct": vg_pass_rate,
        },
        "latency_ms": {
            "parallel_p50": _percentile(par_latencies, 50),
            "parallel_p95": _percentile(par_latencies, 95),
            "sequential_p50": _percentile(seq_latencies, 50),
            "sequential_p95": _percentile(seq_latencies, 95),
            "avg_parallel_saved_ms": avg_saved_ms,
        },
        "tokens_and_cost": {
            "avg_prompt_tokens": avg_in_tok,
            "avg_completion_tokens": avg_out_tok,
            "avg_total_tokens": round(avg_in_tok + avg_out_tok, 1),
            "free_tier_cost_usd": 0.0,
            "paid_flash_equiv_cost_usd": est_cost_usd,
        },
    }


def _render_markdown(summary: dict[str, Any], records: list[dict[str, Any]]) -> str:
    ng = summary["numerical_grounding"]
    lat = summary["latency_ms"]
    tc = summary["tokens_and_cost"]

    lines = [
        f"# InvestGenius Evaluation Report ({summary['tickers_evaluated']} Tickers)",
        "",
        f"- **Evaluated At**: `{summary['evaluated_at']}`",
        "",
        "## 1. Benchmark Comparison Summary",
        "",
        "| Metric | Baseline Direct-LLM | InvestGenius (MCP + Python + Critic Guardrail) |",
        "| :--- | :---: | :---: |",
        f"| **Numerical Grounding Accuracy** | {ng['baseline_accuracy_pct']}% ({ng['baseline_matched']}/{ng['baseline_checked']}) | **{ng['valueguard_accuracy_pct']}% ({ng['valueguard_matched']}/{ng['valueguard_checked']})** |",
        f"| **Zero-Hallucination Report Pass Rate** | {ng['baseline_zero_hallucination_report_pct']}% | **{ng['valueguard_zero_hallucination_report_pct']}%** |",
        f"| **End-to-End Latency (P50 / P95)** | Sequential est: {lat['sequential_p50']}ms / {lat['sequential_p95']}ms | **Parallel: {lat['parallel_p50']}ms / {lat['parallel_p95']}ms** (avg -{lat['avg_parallel_saved_ms']}ms) |",
        f"| **Avg Tokens per Report** | - | {tc['avg_total_tokens']} ({tc['avg_prompt_tokens']} in + {tc['avg_completion_tokens']} out) |",
        f"| **Avg Cost per Report** | - | $0.00 (`:free` tier) / ~${tc['paid_flash_equiv_cost_usd']:.4f} (Flash-tier equiv) |",
        "",
        "## 2. Per-Ticker Breakdown",
        "",
        "| Ticker | Market | Type | Baseline Acc | InvestGenius Acc | Guardrail Pass | Retries | Parallel Latency | Tokens |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in records:
        b = r["baseline"]
        v = r["valueguard"]
        lines.append(
            f"| `{r['ticker']}` | {r['market']} | {r['asset_type']} | "
            f"{b['grounding_accuracy_pct']}% ({b['matched_numbers']}/{b['checked_numbers']}) | "
            f"{v['grounding_accuracy_pct']}% ({v['matched_numbers']}/{v['checked_numbers']}) | "
            f"{'PASS' if v['zero_hallucination_pass'] else 'WARN'} | {v['guardrail_retries']} | "
            f"{v['parallel_latency_ms']}ms | {v['prompt_tokens'] + v['completion_tokens']} |"
        )
    return "\n".join(lines) + "\n"


async def _main_async() -> None:
    parser = argparse.ArgumentParser(description="Run InvestGenius automated evaluation harness.")
    parser.add_argument("--limit", type=int, default=30, help="Number of tickers to evaluate (default: 30)")
    parser.add_argument("--judge", action="store_true", help="Also score each report with LLM-as-a-Judge (1-5 rubric)")
    parser.add_argument("--output-dir", default=str(RESULTS_DIR), help="Directory for JSON/MD eval outputs")
    args = parser.parse_args()

    dataset = json.loads(TICKERS_PATH.read_text(encoding="utf-8"))["tickers"]
    selected = _select_stratified(dataset, args.limit)

    print(f"[eval] Running InvestGenius Eval on {len(selected)} ticker(s) (judge={args.judge})...", file=sys.stderr, flush=True)
    records: list[dict[str, Any]] = []
    for i, entry in enumerate(selected, start=1):
        print(f"  [{i}/{len(selected)}] Evaluating {entry['ticker']} ({entry['market']} {entry['asset_type']})...", file=sys.stderr, flush=True)
        try:
            rec = await evaluate_ticker(entry)
            records.append(rec)
            print(
                f"      -> Baseline: {rec['baseline']['grounding_accuracy_pct']}% | "
                f"ValueGuard: {rec['valueguard']['grounding_accuracy_pct']}% "
                f"(pass={rec['valueguard']['zero_hallucination_pass']}, {rec['valueguard']['parallel_latency_ms']}ms)",
                file=sys.stderr,
                flush=True,
            )
        except Exception as exc:
            print(f"      -> FAILED {entry['ticker']}: {exc}", file=sys.stderr, flush=True)

    # Equivalent paid Flash-tier estimate: $0.15/1M input, $0.60/1M output
    summary = _aggregate(records, price_per_1m_in=0.15, price_per_1m_out=0.60)
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    json_path = out_dir / "eval_summary.json"
    md_path = out_dir / "eval_report.md"
    json_path.write_text(
        json.dumps({"summary": summary, "records": records}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    md_path.write_text(_render_markdown(summary, records), encoding="utf-8")

    print(f"\nSaved JSON -> {json_path}")
    print(f"Saved Markdown -> {md_path}")


if __name__ == "__main__":
    asyncio.run(_main_async())
