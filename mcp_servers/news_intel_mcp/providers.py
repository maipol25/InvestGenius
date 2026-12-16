from __future__ import annotations

import logging
import re
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse, urlunparse

import httpx
import yfinance as yf
from dateutil import parser as date_parser

from app.schemas.market import NewsItem
from mcp_servers.news_intel_mcp.sec_edgar import SecEdgarProvider

logger = logging.getLogger(__name__)


def _normalize_url(url: str) -> str:
    if not url:
        return ""
    parsed = urlparse(url.strip())
    # Drop query tracking parameters and fragments for deduplication
    return urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip("/"), "", "", ""))


def _title_tokens(title: str) -> set[str]:
    return set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", title.lower()))


def _is_similar_title(title_a: str, title_b: str, threshold: float = 0.72) -> bool:
    a = _title_tokens(title_a)
    b = _title_tokens(title_b)
    if not a or not b:
        return False
    intersection = len(a & b)
    union = len(a | b)
    return (intersection / union) >= threshold


def _parse_datetime(raw: object) -> datetime | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        try:
            return datetime.fromtimestamp(float(raw), tz=timezone.utc)
        except (OSError, ValueError):
            return None
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        try:
            dt = date_parser.parse(text)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            return None
    return None


def deduplicate_and_filter_news(
    items: list[NewsItem],
    days: int = 90,
    max_items: int = 12,
) -> list[NewsItem]:
    """Filter items to the last `days` days, deduplicate by URL & title similarity, sort newest first."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    dated_items: list[tuple[datetime, NewsItem]] = []

    for item in items:
        if not item.title or not item.url:
            continue
        dt = _parse_datetime(item.published_at)
        if dt is None:
            # Keep items with unparseable dates only as low-priority fallback at cutoff
            dt = cutoff
        elif dt < cutoff:
            continue
        dated_items.append((dt, item))

    # Sort newest first
    dated_items.sort(key=lambda pair: pair[0], reverse=True)

    seen_urls: set[str] = set()
    kept_titles: list[str] = []
    result: list[NewsItem] = []

    for dt, item in dated_items:
        norm_url = _normalize_url(item.url)
        if norm_url in seen_urls:
            continue
        if any(_is_similar_title(item.title, existing) for existing in kept_titles):
            continue

        seen_urls.add(norm_url)
        kept_titles.append(item.title)
        result.append(
            item.model_copy(update={"published_at": dt.strftime("%Y-%m-%dT%H:%M:%SZ")})
        )
        if len(result) >= max_items:
            break

    return result


class NewsProvider(ABC):
    """Abstract provider interface so Tavily or other paid news APIs can be dropped in via .env."""

    @abstractmethod
    def fetch(self, ticker: str, queries: list[str], days: int = 90) -> list[NewsItem]:
        raise NotImplementedError


class YFinanceNewsProvider(NewsProvider):
    def fetch(self, ticker: str, queries: list[str], days: int = 90) -> list[NewsItem]:
        items: list[NewsItem] = []
        try:
            raw_news = yf.Ticker(ticker).news or []
        except Exception as exc:  # pragma: no cover - network defensive
            logger.warning("yfinance news lookup failed for %s: %s", ticker, exc)
            return items

        for entry in raw_news:
            if not isinstance(entry, dict):
                continue
            # Support both newer yfinance nested `content` schema and legacy flat schema
            content = entry.get("content") if isinstance(entry.get("content"), dict) else entry
            title = str(content.get("title") or "").strip()
            summary = str(content.get("summary") or content.get("description") or "").strip()

            url = ""
            canonical = content.get("canonicalUrl")
            click_through = content.get("clickThroughUrl")
            if isinstance(canonical, dict) and canonical.get("url"):
                url = str(canonical["url"])
            elif isinstance(click_through, dict) and click_through.get("url"):
                url = str(click_through["url"])
            elif content.get("link"):
                url = str(content["link"])

            provider_obj = content.get("provider")
            if isinstance(provider_obj, dict):
                source = str(provider_obj.get("displayName") or "Yahoo Finance")
            else:
                source = str(content.get("publisher") or "Yahoo Finance")

            pub_raw = content.get("pubDate") or content.get("providerPublishTime") or ""
            dt = _parse_datetime(pub_raw)
            pub_str = dt.strftime("%Y-%m-%dT%H:%M:%SZ") if dt else str(pub_raw)

            if title and url:
                items.append(
                    NewsItem(
                        title=title,
                        source=source,
                        published_at=pub_str,
                        url=url,
                        snippet=summary[:400],
                        provider="yfinance",
                    )
                )
        return items


class DuckDuckGoNewsProvider(NewsProvider):
    def fetch(self, ticker: str, queries: list[str], days: int = 90) -> list[NewsItem]:
        try:
            from ddgs import DDGS
        except ImportError:  # pragma: no cover - fallback for older package name
            from duckduckgo_search import DDGS  # type: ignore[no-redef]

        items: list[NewsItem] = []
        timelimit = "m" if days <= 31 else "y"
        search_queries = queries or [f"{ticker} stock news earnings risks"]

        for q in search_queries[:4]:
            try:
                with DDGS() as ddgs:
                    results = list(ddgs.news(q, timelimit=timelimit, max_results=6))
                for r in results:
                    title = str(r.get("title") or "").strip()
                    url = str(r.get("url") or r.get("link") or "").strip()
                    source = str(r.get("source") or "Web News").strip()
                    date_str = str(r.get("date") or "").strip()
                    snippet = str(r.get("body") or r.get("excerpt") or "").strip()
                    if title and url:
                        items.append(
                            NewsItem(
                                title=title,
                                source=source,
                                published_at=date_str,
                                url=url,
                                snippet=snippet[:400],
                                provider="duckduckgo",
                            )
                        )
            except Exception as exc:  # pragma: no cover - network defensive
                logger.warning("DuckDuckGo news query failed (%s): %s", q, exc)
        return items


class CompositeFreeNewsProvider(NewsProvider):
    """Default zero-key provider combining official SEC EDGAR filings + yfinance news + DuckDuckGo."""

    def __init__(self) -> None:
        self.sec_provider = SecEdgarProvider()
        self.yf_provider = YFinanceNewsProvider()
        self.ddg_provider = DuckDuckGoNewsProvider()

    def fetch(self, ticker: str, queries: list[str], days: int = 90) -> list[NewsItem]:
        combined: list[NewsItem] = []
        combined.extend(self.sec_provider.fetch(ticker, days=days, max_items=5))
        combined.extend(self.yf_provider.fetch(ticker, queries, days=days))
        combined.extend(self.ddg_provider.fetch(ticker, queries, days=days))
        return deduplicate_and_filter_news(combined, days=days, max_items=15)


TAVILY_SEARCH_URL = "https://api.tavily.com/search"
TAVILY_AUTHORITATIVE_DOMAINS = [
    "reuters.com",
    "bloomberg.com",
    "wsj.com",
    "ft.com",
    "cnbc.com",
    "sec.gov",
    "hkexnews.hk",
    "barrons.com",
    "seekingalpha.com",
    "finance.yahoo.com",
]


class TavilyNewsProvider(NewsProvider):
    """Authoritative financial news & intelligence via Tavily API + SEC EDGAR official filings."""

    def __init__(self, api_key: str, timeout: float = 12.0) -> None:
        self.api_key = (api_key or "").strip()
        self.timeout = timeout
        self.sec_provider = SecEdgarProvider()
        self.yf_provider = YFinanceNewsProvider()

    def _query_tavily(self, client: httpx.Client, query: str, days: int) -> list[NewsItem]:
        payload = {
            "api_key": self.api_key,
            "query": query,
            "topic": "news",
            "search_depth": "basic",
            "days": max(1, min(days, 365)),
            "max_results": 5,
            "include_domains": TAVILY_AUTHORITATIVE_DOMAINS,
        }
        resp = client.post(TAVILY_SEARCH_URL, json=payload)
        resp.raise_for_status()
        data = resp.json()

        results: list[NewsItem] = []
        for entry in data.get("results") or []:
            if not isinstance(entry, dict):
                continue
            title = str(entry.get("title") or "").strip()
            url = str(entry.get("url") or "").strip()
            snippet = str(entry.get("content") or "").strip()
            pub_raw = entry.get("published_date") or ""
            dt = _parse_datetime(pub_raw)
            pub_str = dt.strftime("%Y-%m-%dT%H:%M:%SZ") if dt else str(pub_raw)
            netloc = urlparse(url).netloc.replace("www.", "") if url else "Tavily"
            if title and url:
                results.append(
                    NewsItem(
                        title=title,
                        source=f"{netloc} (Tavily)",
                        published_at=pub_str,
                        url=url,
                        snippet=snippet[:400],
                        provider="tavily",
                    )
                )
        return results

    def fetch(self, ticker: str, queries: list[str], days: int = 90) -> list[NewsItem]:
        if not self.api_key:
            logger.warning("TAVILY_API_KEY is empty; falling back to CompositeFreeNewsProvider.")
            return CompositeFreeNewsProvider().fetch(ticker, queries, days=days)

        combined: list[NewsItem] = []
        combined.extend(self.sec_provider.fetch(ticker, days=days, max_items=5))
        combined.extend(self.yf_provider.fetch(ticker, queries, days=days))

        search_queries = queries or [f"{ticker} stock earnings guidance risks"]
        tavily_hits = 0
        try:
            with httpx.Client(timeout=self.timeout) as client:
                for q in search_queries[:3]:
                    try:
                        items = self._query_tavily(client, q, days=days)
                        combined.extend(items)
                        tavily_hits += len(items)
                    except Exception as exc:  # pragma: no cover - network defensive
                        logger.warning("Tavily query failed (%s): %s", q, exc)
        except Exception as exc:  # pragma: no cover - network defensive
            logger.warning("Tavily client error for %s: %s", ticker, exc)

        if tavily_hits == 0:
            # Graceful fallback to DuckDuckGo if Tavily returned nothing / errored
            combined.extend(DuckDuckGoNewsProvider().fetch(ticker, queries, days=days))

        return deduplicate_and_filter_news(combined, days=days, max_items=15)


def get_news_provider(provider_name: str = "ddg_yf", tavily_api_key: str = "") -> NewsProvider:
    name = (provider_name or "ddg_yf").strip().lower()
    if name == "tavily":
        return TavilyNewsProvider(api_key=tavily_api_key)
    return CompositeFreeNewsProvider()
