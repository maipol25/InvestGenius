"""Milestone 2 CLI Runner: End-to-end LangGraph execution on a ticker.

Usage:
    python -m app.agents.cli_run NVDA
    python -m app.agents.cli_run 0700.HK --lang zh
    python -m app.agents.cli_run VOO --json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

# Ensure repo root & backend/ are on sys.path when invoked from anywhere
_REPO_ROOT = Path(__file__).resolve().parents[3]
_BACKEND_DIR = _REPO_ROOT / "backend"
for p in (str(_REPO_ROOT), str(_BACKEND_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.agents.graph import run_analysis
from app.schemas.report import AnalysisReport


def _print_event(event: str, payload: dict[str, Any]) -> None:
    if event == "node_start":
        print(f"  [{payload.get('node')}] {payload.get('message')}", file=sys.stderr)
    elif event == "tool_result":
        print(
            f"    -> {payload.get('mcp_server')}: {payload.get('summary')} ({payload.get('latency_ms')}ms)",
            file=sys.stderr,
        )
    elif event == "guardrail_check":
        status = "PASS" if payload.get("passed") else "FAIL"
        print(
            f"    -> Guardrail {status}: {payload.get('matched_numbers')}/{payload.get('checked_numbers')} numbers matched, "
            f"{len(payload.get('invalid_urls') or [])} invalid URLs (retry={payload.get('retry_count')})",
            file=sys.stderr,
        )


def _print_summary(report: AnalysisReport) -> None:
    th = report.valuation_thermometer
    print("=" * 72)
    print(f"ValueGuard Report | {report.ticker} ({report.name}) [{report.asset_type}] | Lang: {report.language}")
    print(f"Price: {report.current_price} {report.currency} | Thermometer: {th.score}/100 ({th.zone})")
    if report.currency_audit and report.currency_audit.normalized:
        ca = report.currency_audit
        print(f"FX Audit: Trading {ca.trading_currency} vs Reporting {ca.reporting_currency} (FX={ca.fx_rate_applied})")
    print("-" * 72)
    print(f"Verdict: {report.verdict_summary}")
    print("-" * 72)
    print("Compounder Cards:")
    for c in report.compounder_cards:
        print(f"  [{c.status:6}] {c.title}: {c.value_display} — {c.analogy}")
    print("-" * 72)
    print("Bull Case:")
    for b in report.bull_case:
        print(f"  + {b.title}: {b.detail}")
    print("Bear Case:")
    for b in report.bear_case:
        print(f"  - {b.title}: {b.detail}")
    if report.cross_verification_notes:
        print("-" * 72)
        print("Cross-Verification:")
        for note in report.cross_verification_notes:
            print(f"  * {note}")
    print("-" * 72)
    print(f"Risk Radar ({len(report.risk_radar)} events):")
    for r in report.risk_radar:
        print(f"  [{r.severity:6}] [{r.category}] {r.headline} ({r.source})")
        print(f"           URL: {r.url}")
    print("-" * 72)
    g = report.guardrail
    print(
        f"Guardrail: passed={g.passed} | matched={g.matched_numbers_count}/{g.checked_numbers_count} "
        f"| retries={g.retry_count} | invalid_urls={len(g.invalid_urls)}"
    )
    if g.warning:
        print(f"  WARNING: {g.warning}")
    total_prompt = sum(t.prompt_tokens for t in report.trace)
    total_comp = sum(t.completion_tokens for t in report.trace)
    total_ms = sum(t.latency_ms for t in report.trace)
    models = sorted({t.model_used for t in report.trace if t.model_used})
    print(f"Telemetry: models={models} | tokens={total_prompt}+{total_comp} | sum_node_ms={total_ms}ms")
    print(f"Disclaimer: {report.disclaimer}")
    print("=" * 72)


async def _main_async() -> None:
    parser = argparse.ArgumentParser(description="Run ValueGuard LangGraph analysis on a ticker.")
    parser.add_argument("ticker", help="Ticker symbol (e.g. AAPL, NVDA, VOO, 0700.HK)")
    parser.add_argument("--lang", choices=["en", "zh"], default="en", help="Output language")
    parser.add_argument("--strategy", default="steady_compounder", help="Strategy preset ID")
    parser.add_argument("--focus", default="", help="Optional custom focus string")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print full JSON report")
    args = parser.parse_args()

    print(f"Running ValueGuard pipeline for {args.ticker} (lang={args.lang}, strategy={args.strategy})...", file=sys.stderr)
    report = await run_analysis(
        args.ticker,
        language=args.lang,
        strategy_id=args.strategy,
        custom_focus=args.focus,
        event_callback=_print_event,
    )
    if args.as_json:
        print(json.dumps(report.model_dump(), indent=2, ensure_ascii=False))
    else:
        _print_summary(report)


def main() -> None:
    asyncio.run(_main_async())


if __name__ == "__main__":
    main()
