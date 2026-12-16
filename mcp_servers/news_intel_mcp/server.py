from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

# Ensure backend/ is importable when running this MCP server standalone
_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

try:
    from mcp.server.mcpserver import MCPServer as FastMCP
except ImportError:  # pragma: no cover - fallback for mcp v1.x
    from mcp.server.fastmcp import FastMCP  # type: ignore[no-redef]

from app.config import get_settings
from app.schemas.market import NewsItem
from mcp_servers.market_data_mcp.calculators import normalize_ticker
from mcp_servers.news_intel_mcp.providers import get_news_provider
from mcp_servers.news_intel_mcp.sec_edgar import SecEdgarProvider

mcp = FastMCP("news-intel-mcp")


def fetch_recent_news_items(
    ticker: str,
    queries: list[str] | None = None,
    days: int = 90,
) -> list[NewsItem]:
    norm = normalize_ticker(ticker)
    try:
        settings = get_settings()
        provider_name = settings.news_provider or os.getenv("NEWS_PROVIDER", "ddg_yf")
        tavily_key = settings.tavily_api_key or os.getenv("TAVILY_API_KEY", "")
    except Exception:
        provider_name = os.getenv("NEWS_PROVIDER", "ddg_yf")
        tavily_key = os.getenv("TAVILY_API_KEY", "")
    provider = get_news_provider(provider_name=provider_name, tavily_api_key=tavily_key)
    effective_queries = queries if queries else [f"{norm} stock earnings guidance risks"]
    return provider.fetch(ticker=norm, queries=effective_queries, days=days)


@mcp.tool()
def fetch_recent_news(
    ticker: str,
    queries: list[str] | None = None,
    days: int = 90,
) -> list[dict[str, Any]]:
    """Fetch up to 15 deduplicated 90-day news items + official SEC EDGAR filings (10-K/10-Q/8-K/Form 4)."""
    return [item.model_dump() for item in fetch_recent_news_items(ticker, queries=queries, days=days)]


@mcp.tool()
def fetch_sec_filings(
    ticker: str,
    days: int = 90,
) -> list[dict[str, Any]]:
    """Fetch official SEC EDGAR filings (10-K, 10-Q, 8-K, SC 13D/G) and Form 4 insider trading summaries for US equities."""
    norm = normalize_ticker(ticker)
    return [item.model_dump() for item in SecEdgarProvider().fetch(norm, days=days)]


if __name__ == "__main__":
    mcp.run()
