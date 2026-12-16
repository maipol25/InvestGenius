from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.schemas.market import NewsItem
from mcp_servers.news_intel_mcp.providers import (
    CompositeFreeNewsProvider,
    TavilyNewsProvider,
    deduplicate_and_filter_news,
    get_news_provider,
)


def test_deduplicate_and_filter_news_90_days():
    now = datetime.now(timezone.utc)
    recent_1 = (now - timedelta(days=5)).isoformat()
    recent_2 = (now - timedelta(days=10)).isoformat()
    stale = (now - timedelta(days=120)).isoformat()

    items = [
        NewsItem(
            title="NVIDIA announces next-gen AI chip roadmap",
            source="Reuters",
            published_at=recent_1,
            url="https://example.com/nvda-chip?utm_source=rss",
            snippet="Details on Blackwell successor.",
            provider="yfinance",
        ),
        # Duplicate URL with different tracking query string
        NewsItem(
            title="NVIDIA announces next-gen AI chip roadmap",
            source="Reuters",
            published_at=recent_1,
            url="https://example.com/nvda-chip?ref=ddg",
            snippet="Duplicate via tracking param.",
            provider="duckduckgo",
        ),
        # Near-duplicate title from another outlet
        NewsItem(
            title="NVIDIA announces next-gen AI chip roadmap today",
            source="Bloomberg",
            published_at=recent_2,
            url="https://other.com/nvda-roadmap",
            snippet="Near duplicate title.",
            provider="duckduckgo",
        ),
        # Distinct recent item
        NewsItem(
            title="US export controls impact data center GPU shipments",
            source="WSJ",
            published_at=recent_2,
            url="https://wsj.com/export-controls",
            snippet="Regulatory headwind.",
            provider="duckduckgo",
        ),
        # Stale item (>90 days) should be dropped
        NewsItem(
            title="Old earnings report from 4 months ago",
            source="CNBC",
            published_at=stale,
            url="https://cnbc.com/old-news",
            snippet="Should be filtered out.",
            provider="yfinance",
        ),
    ]

    cleaned = deduplicate_and_filter_news(items, days=90, max_items=12)
    assert len(cleaned) == 2
    assert cleaned[0].url == "https://example.com/nvda-chip?utm_source=rss"
    assert cleaned[1].url == "https://wsj.com/export-controls"


def test_sec_edgar_submissions_parser_and_hk_skip():
    from mcp_servers.news_intel_mcp.sec_edgar import SecEdgarProvider, parse_sec_submissions

    now = datetime.now(timezone.utc)
    d1 = (now - timedelta(days=3)).strftime("%Y-%m-%d")
    d2 = (now - timedelta(days=7)).strftime("%Y-%m-%d")
    d3 = (now - timedelta(days=12)).strftime("%Y-%m-%d")
    old = (now - timedelta(days=150)).strftime("%Y-%m-%d")

    submissions = {
        "filings": {
            "recent": {
                "form": ["8-K", "4", "4", "10-Q", "10-K"],
                "filingDate": [d1, d2, d3, d3, old],
                "accessionNumber": [
                    "0000320193-26-000101",
                    "0000320193-26-000099",
                    "0000320193-26-000088",
                    "0000320193-26-000077",
                    "0000320193-25-000001",
                ],
                "primaryDocument": ["aapl-8k.htm", "xslF345X05/form4.xml", "form4b.xml", "aapl-10q.htm", "old-10k.htm"],
                "primaryDocDescription": ["8-K", "4", "4", "10-Q", "10-K"],
            }
        }
    }

    items = parse_sec_submissions("AAPL", "0000320193", "Apple Inc.", submissions, days=90, max_items=6)
    assert len(items) == 3  # 8-K, 10-Q, and aggregated Form 4 (old 10-K filtered out)
    assert items[0].provider == "sec_edgar"
    assert "[SEC 8-K]" in items[0].title
    assert items[0].url == "https://www.sec.gov/Archives/edgar/data/320193/000032019326000101/aapl-8k.htm"
    assert any("[SEC Form 4]" in i.title and "2 insider trading filing(s)" in i.title for i in items)

    # Non-US HK ticker should skip SEC EDGAR without making HTTP calls
    assert SecEdgarProvider().fetch("0700.HK", days=90) == []


def test_news_provider_factory_and_tavily_parsing(monkeypatch: pytest.MonkeyPatch):
    default_provider = get_news_provider("ddg_yf")
    assert isinstance(default_provider, CompositeFreeNewsProvider)

    tavily_provider = get_news_provider("tavily", tavily_api_key="tvly-test-key")
    assert isinstance(tavily_provider, TavilyNewsProvider)

    recent_iso = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    monkeypatch.setattr(tavily_provider.sec_provider, "fetch", lambda ticker, days=90, max_items=5: [])
    monkeypatch.setattr(tavily_provider.yf_provider, "fetch", lambda ticker, queries, days=90: [])
    monkeypatch.setattr(
        tavily_provider,
        "_query_tavily",
        lambda client, q, days: [
            NewsItem(
                title="Reuters: NVIDIA unveils next-gen inference platform",
                source="reuters.com (Tavily)",
                published_at=recent_iso,
                url="https://www.reuters.com/technology/nvda-platform",
                snippet="Authoritative coverage of data center roadmap.",
                provider="tavily",
            )
        ],
    )

    items = tavily_provider.fetch("NVDA", ["NVDA risks"], days=90)
    assert len(items) == 1
    assert items[0].provider == "tavily"
    assert "reuters.com" in items[0].source
