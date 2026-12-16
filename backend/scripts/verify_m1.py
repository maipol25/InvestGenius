"""Milestone 1 CLI Verification Script.

Runs deterministic MCP tools on the 4 required acceptance tickers:
- NVDA    (US growth equity)
- 0700.HK (HK equity with HKD/CNY currency normalization)
- VOO     (US ETF branch)
- TTWO    (Negative/distorted trailing PE safeguard)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
for p in (str(_REPO_ROOT), str(_BACKEND_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from mcp_servers.market_data_mcp.server import (
    fetch_asset_profile,
    fetch_equity_fundamentals,
    fetch_etf_fundamentals,
    fetch_price_history,
)
from mcp_servers.news_intel_mcp.server import fetch_recent_news_items

DEFAULT_TICKERS = ["NVDA", "0700.HK", "VOO", "TTWO"]


def inspect_ticker(ticker: str) -> dict:
    profile = fetch_asset_profile(ticker)
    if profile.asset_type == "ETF":
        fundamentals = fetch_etf_fundamentals(profile.normalized_ticker).model_dump()
    else:
        fundamentals = fetch_equity_fundamentals(profile.normalized_ticker).model_dump()

    history = fetch_price_history(profile.normalized_ticker, period="3y")
    news = fetch_recent_news_items(
        profile.normalized_ticker,
        queries=[f"{profile.normalized_ticker} earnings guidance risks"],
        days=90,
    )

    return {
        "profile": profile.model_dump(),
        "fundamentals": fundamentals,
        "price_history_points": len(history),
        "news_count": len(news),
        "sample_news": [n.model_dump() for n in news[:2]],
    }


def main() -> None:
    tickers = sys.argv[1:] if len(sys.argv) > 1 else DEFAULT_TICKERS
    results = {}
    for t in tickers:
        print(f"Fetching {t}...", file=sys.stderr)
        results[t] = inspect_ticker(t)

    print(json.dumps(results, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
