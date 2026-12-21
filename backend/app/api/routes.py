from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, AsyncIterator, Literal

import httpx
import io
import yfinance as yf
from pathlib import Path
from fastapi import APIRouter, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agents.graph import resume_analysis_session, run_analysis, start_analysis_session
from app.agents.nodes import GraphNodes, get_strategy_by_id, load_strategy_presets
from app.auth import (
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    create_session_token,
    get_authenticated_user,
    is_superuser_request,
    verify_credentials,
)
from app.config import get_settings
from app.db.database import (
    check_and_increment_rate_limit,
    check_db_health,
    get_cached_payload,
    get_preset_reports,
    get_report_by_id,
    save_report,
    set_cached_payload,
)
from app.llm.router import get_llm_router
from app.monitor import scan_portfolio_tickers, send_alert_notification
from app.rag import (
    delete_research_document,
    format_rag_context,
    hybrid_search,
    ingest_research_document,
    list_research_documents,
)
from app.schemas.market import (
    AssetProfile,
    EquityFundamentals,
    EtfFundamentals,
    NewsItem,
    PricePoint,
)
from app.schemas.report import AnalysisReport
from app.schemas.strategy import StrategyPlaybook
from mcp_servers.market_data_mcp.server import (
    fetch_asset_profile,
    fetch_equity_fundamentals,
    fetch_etf_fundamentals,
    fetch_price_history,
)
from mcp_servers.news_intel_mcp.server import fetch_recent_news_items

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["investgenius"])

PRIVATE_PORTFOLIO_PATH = Path(__file__).resolve().parents[2] / "data" / "private_portfolio.json"

MARKET_CACHE_TTL_SECONDS = 6 * 3600  # 6 hours
NEWS_CACHE_TTL_SECONDS = 2 * 3600  # 2 hours


class AnalyzeStreamRequest(BaseModel):
    ticker: str = Field(..., min_length=1, max_length=24)
    strategy: StrategyPlaybook | None = None
    strategy_id: str = "steady_compounder"
    custom_focus: str = ""
    language: Literal["en", "zh"] = "en"
    interactive_mode: bool = False
    bypass_passcode: str | None = None


class AnalyzeResumeRequest(BaseModel):
    thread_id: str = Field(..., min_length=1, max_length=128)
    focus_key: str = ""
    custom_note: str = ""


def _extract_client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _build_cached_nodes() -> GraphNodes:
    """Create GraphNodes with PostgreSQL market_cache wrapper (6h market / 2h news TTL)."""
    loop = asyncio.get_running_loop()

    def _run_coro_sync(coro: Any) -> Any:
        try:
            fut = asyncio.run_coroutine_threadsafe(coro, loop)
            return fut.result(timeout=5.0)
        except Exception:
            return None

    def cached_profile(ticker: str) -> AssetProfile:
        key = f"profile:{ticker.strip().upper()}"
        cached = _run_coro_sync(get_cached_payload(key))
        if cached:
            return AssetProfile.model_validate(cached)
        res = fetch_asset_profile(ticker)
        _run_coro_sync(set_cached_payload(key, res.model_dump(mode="json"), MARKET_CACHE_TTL_SECONDS))
        return res

    def cached_equity(ticker: str, max_fair_pe: float = 28.0) -> EquityFundamentals:
        key = f"equity_v2:{ticker.strip().upper()}:{max_fair_pe:.1f}"
        cached = _run_coro_sync(get_cached_payload(key))
        if cached:
            return EquityFundamentals.model_validate(cached)
        res = fetch_equity_fundamentals(ticker, max_fair_pe=max_fair_pe)
        # If key financials are missing (e.g. temporary Yahoo 429 fallback), cache only 5m instead of 6h
        ttl = 300 if res.valuation_thermometer.data_completeness_pct <= 50 else MARKET_CACHE_TTL_SECONDS
        _run_coro_sync(set_cached_payload(key, res.model_dump(mode="json"), ttl))
        return res

    def cached_etf(ticker: str) -> EtfFundamentals:
        key = f"etf_v2:{ticker.strip().upper()}"
        cached = _run_coro_sync(get_cached_payload(key))
        if cached:
            return EtfFundamentals.model_validate(cached)
        res = fetch_etf_fundamentals(ticker)
        _run_coro_sync(set_cached_payload(key, res.model_dump(mode="json"), MARKET_CACHE_TTL_SECONDS))
        return res

    def cached_history(ticker: str, period: str = "3y") -> list[PricePoint]:
        key = f"history:{ticker.strip().upper()}:{period}"
        cached = _run_coro_sync(get_cached_payload(key))
        if cached and isinstance(cached.get("points"), list):
            return [PricePoint.model_validate(p) for p in cached["points"]]
        res = fetch_price_history(ticker, period=period)
        _run_coro_sync(
            set_cached_payload(
                key,
                {"points": [p.model_dump(mode="json") for p in res]},
                MARKET_CACHE_TTL_SECONDS,
            )
        )
        return res

    def cached_news(ticker: str, queries: list[str] | None = None, days: int = 90) -> list[NewsItem]:
        q_sig = "|".join(sorted((q.strip().lower() for q in (queries or []) if q.strip())))[:120]
        key = f"news:{ticker.strip().upper()}:{days}:{hash(q_sig)}"
        cached = _run_coro_sync(get_cached_payload(key))
        if cached and isinstance(cached.get("items"), list):
            return [NewsItem.model_validate(i) for i in cached["items"]]
        res = fetch_recent_news_items(ticker, queries=queries, days=days)
        _run_coro_sync(
            set_cached_payload(
                key,
                {"items": [i.model_dump(mode="json") for i in res]},
                NEWS_CACHE_TTL_SECONDS,
            )
        )
        return res

    return GraphNodes(
        router=get_llm_router(),
        profile_fn=cached_profile,
        equity_fn=cached_equity,
        etf_fn=cached_etf,
        history_fn=cached_history,
        news_fn=cached_news,
    )


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=128)
    password: str = Field(..., min_length=1, max_length=256)


class PrivatePortfolioPayload(BaseModel):
    cash_hkd: float = 0.0
    positions: list[dict[str, Any]] = Field(default_factory=list)
    watchlist: list[dict[str, Any]] = Field(default_factory=list)


@router.get("/auth/status")
async def auth_status(request: Request) -> dict[str, Any]:
    settings = get_settings()
    if not settings.auth_enabled:
        return {"auth_required": False, "authenticated": True, "username": None, "role": "local"}
    user = get_authenticated_user(request, settings)
    return {
        "auth_required": True,
        "authenticated": user is not None,
        "username": user,
        "role": "superuser" if user else None,
    }


@router.post("/auth/login")
async def auth_login(payload: LoginRequest, response: Response) -> dict[str, Any]:
    settings = get_settings()
    if not settings.auth_enabled:
        return {"authenticated": True, "username": "local", "role": "local"}
    if not verify_credentials(payload.username, payload.password, settings):
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    token = create_session_token(payload.username, settings)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=settings.auth_cookie_secure,
        path="/",
    )
    return {"authenticated": True, "username": settings.auth_username.strip(), "role": "superuser"}


@router.post("/auth/logout")
async def auth_logout(response: Response) -> dict[str, Any]:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"authenticated": False}


@router.get("/portfolio/private")
async def get_private_portfolio() -> dict[str, Any]:
    """Return owner's gitignored private portfolio if present on disk (protected by auth gate when enabled)."""
    if not PRIVATE_PORTFOLIO_PATH.is_file():
        return {"enabled": False}
    try:
        data = json.loads(PRIVATE_PORTFOLIO_PATH.read_text(encoding="utf-8"))
        return {
            "enabled": True,
            "cash_hkd": float(data.get("cash_hkd", 0.0)),
            "positions": data.get("positions", []),
            "watchlist": data.get("watchlist", []),
        }
    except Exception as exc:
        logger.warning("Failed to read private portfolio file: %s", exc)
        return {"enabled": False}


@router.put("/portfolio/private")
async def save_private_portfolio(payload: PrivatePortfolioPayload) -> dict[str, Any]:
    """Persist edits back to the gitignored private portfolio file when present."""
    if not PRIVATE_PORTFOLIO_PATH.is_file():
        return {"saved": False, "reason": "Private portfolio storage is not enabled on this instance."}
    try:
        PRIVATE_PORTFOLIO_PATH.write_text(
            json.dumps(payload.model_dump(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return {"saved": True}
    except Exception as exc:
        logger.warning("Failed to save private portfolio file: %s", exc)
        raise HTTPException(status_code=500, detail="Failed to save private portfolio.") from exc


@router.get("/health")
async def health_check() -> dict[str, Any]:
    settings = get_settings()
    db_ok, db_detail = await check_db_health()
    return {
        "status": "ok" if db_ok else "degraded",
        "database": {"connected": db_ok, "detail": db_detail},
        "openrouter": {
            "configured": bool(settings.openrouter_api_key),
            "primary_model": settings.llm_primary_model,
        },
        "daily_rate_limit_per_ip": settings.daily_rate_limit_per_ip,
    }


@router.get("/strategies", response_model=list[StrategyPlaybook])
async def list_strategies() -> list[StrategyPlaybook]:
    return load_strategy_presets()


@router.get("/presets", response_model=list[AnalysisReport])
async def list_presets(lang: Literal["en", "zh"] = Query(default="en")) -> list[AnalysisReport]:
    reports = await get_preset_reports(language=lang)
    if not reports and lang == "zh":
        # Fallback to English presets if ZH presets haven't been seeded yet
        reports = await get_preset_reports(language="en")
    return reports


@router.get("/reports/{report_id}", response_model=AnalysisReport)
async def fetch_report(report_id: str) -> AnalysisReport:
    report = await get_report_by_id(report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found.")
    return report


@router.post("/analyze/stream")
async def analyze_stream(payload: AnalyzeStreamRequest, request: Request) -> StreamingResponse:
    settings = get_settings()
    client_ip = _extract_client_ip(request)
    is_super = is_superuser_request(request, settings)
    effective_bypass = (
        settings.admin_passcode if (is_super and settings.admin_passcode) else payload.bypass_passcode
    )
    if is_super:
        allowed, used, remaining = True, 0, 9999
    else:
        allowed, used, remaining = await check_and_increment_rate_limit(
            client_ip,
            daily_limit=settings.daily_rate_limit_per_ip,
            bypass_passcode=effective_bypass,
            admin_passcode=settings.admin_passcode,
        )

    if not allowed:
        async def _rate_limited() -> AsyncIterator[str]:
            yield _format_sse(
                "error",
                {
                    "code": "RATE_LIMIT_EXCEEDED",
                    "message": (
                        f"Daily live analysis limit reached ({used}/{settings.daily_rate_limit_per_ip} runs/day). "
                        "Explore the 5 instant preset reports or provide an admin passcode."
                    ),
                },
            )

        return StreamingResponse(
            _rate_limited(),
            status_code=429,
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    strategy = payload.strategy or get_strategy_by_id(payload.strategy_id)
    if payload.custom_focus.strip():
        strategy = strategy.model_copy(update={"custom_focus": payload.custom_focus.strip()})

    queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()

    async def on_event(event_name: str, data: dict[str, Any]) -> None:
        await queue.put((event_name, data))

    async def _run_pipeline() -> None:
        try:
            nodes = _build_cached_nodes()
            if payload.interactive_mode:
                outcome = await start_analysis_session(
                    payload.ticker.strip(),
                    language=payload.language,
                    strategy=strategy,
                    interactive_mode=True,
                    nodes=nodes,
                    event_callback=on_event,
                )
                if outcome["status"] == "interrupted":
                    await queue.put(
                        (
                            "hitl_interrupt",
                            {
                                "thread_id": outcome["thread_id"],
                                "review": outcome["interrupt_payload"],
                            },
                        )
                    )
                    return
                report = outcome["report"]
                thread_id = outcome["thread_id"]
            else:
                report = await run_analysis(
                    payload.ticker.strip(),
                    language=payload.language,
                    strategy=strategy,
                    nodes=nodes,
                    event_callback=on_event,
                )
                thread_id = None

            saved = await save_report(report, is_preset=False)
            await queue.put(
                (
                    "report_ready",
                    {
                        "report_id": saved.report_id,
                        "thread_id": thread_id,
                        "remaining_runs_today": remaining,
                        "report": saved.model_dump(mode="json"),
                    },
                )
            )
        except Exception as exc:
            logger.exception("Live analysis failed for %s", payload.ticker)
            await queue.put(
                (
                    "error",
                    {
                        "code": "ANALYSIS_FAILED",
                        "message": str(exc),
                    },
                )
            )
        finally:
            await queue.put(None)

    async def _event_generator() -> AsyncIterator[str]:
        task = asyncio.create_task(_run_pipeline())
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                event_name, data = item
                yield _format_sse(event_name, data)
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/analyze/resume")
async def analyze_resume(payload: AnalyzeResumeRequest) -> StreamingResponse:
    """Resume a paused LangGraph HITL thread from its saved checkpoint without re-running quant/news."""
    queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()

    async def on_event(event_name: str, data: dict[str, Any]) -> None:
        await queue.put((event_name, data))

    async def _resume_pipeline() -> None:
        try:
            nodes = _build_cached_nodes()
            report = await resume_analysis_session(
                payload.thread_id.strip(),
                {
                    "focus_key": payload.focus_key.strip(),
                    "custom_note": payload.custom_note.strip(),
                },
                nodes=nodes,
                event_callback=on_event,
            )
            saved = await save_report(report, is_preset=False)
            await queue.put(
                (
                    "report_ready",
                    {
                        "report_id": saved.report_id,
                        "thread_id": payload.thread_id.strip(),
                        "report": saved.model_dump(mode="json"),
                    },
                )
            )
        except Exception as exc:
            logger.exception("HITL resume failed for thread %s", payload.thread_id)
            await queue.put(
                (
                    "error",
                    {
                        "code": "RESUME_FAILED",
                        "message": str(exc),
                    },
                )
            )
        finally:
            await queue.put(None)

    async def _event_generator() -> AsyncIterator[str]:
        task = asyncio.create_task(_resume_pipeline())
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                event_name, data = item
                yield _format_sse(event_name, data)
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ==============================================================================
# v1.5 Endpoints: Ticker/Name Search, Live Batch Quotes, Context-Aware AI Chat
# ==============================================================================

_QUOTE_MEM_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_QUOTE_CACHE_TTL_SEC = 120.0
_USD_HKD_CACHE: tuple[float, float] | None = None
_USD_HKD_TTL_SEC = 3600.0


def _fetch_usd_hkd_sync() -> float:
    global _USD_HKD_CACHE
    now = time.time()
    if _USD_HKD_CACHE and (now - _USD_HKD_CACHE[0]) < _USD_HKD_TTL_SEC:
        return _USD_HKD_CACHE[1]
    rate = 7.78
    # Primary: Tencent Finance FX endpoint (fast, zero-key, no cloud IP rate-limit)
    try:
        resp = httpx.get("https://qt.gtimg.cn/q=whUSDHKD", timeout=4.0)
        if resp.status_code == 200 and "~" in resp.text:
            parts = resp.text.split("~")
            if len(parts) > 3 and parts[3]:
                val = float(parts[3])
                if 7.0 < val < 8.5:
                    rate = round(val, 4)
                    _USD_HKD_CACHE = (now, rate)
                    return rate
    except Exception as exc:
        logger.debug("Tencent USD/HKD FX lookup failed: %s", exc)
    # Fallback: yfinance
    try:
        t = yf.Ticker("USDHKD=X")
        fi = t.fast_info
        raw = (getattr(fi, "last_price", None) or fi.get("lastPrice")) if fi is not None else None
        if raw is not None and 7.0 < float(raw) < 8.5:
            rate = round(float(raw), 4)
    except Exception as exc:
        logger.debug("USD/HKD FX lookup failed, using fallback 7.78: %s", exc)
    _USD_HKD_CACHE = (now, rate)
    return rate


@router.get("/fx/usd-hkd")
async def get_usd_hkd_rate() -> dict[str, Any]:
    """Return live USD/HKD exchange rate for Hong Kong investor portfolio conversion."""
    rate = await asyncio.to_thread(_fetch_usd_hkd_sync)
    return {"pair": "USD/HKD", "rate": rate}


@router.get("/history/{ticker}")
async def get_filtered_history(
    ticker: str,
    range: Literal["1m", "6m", "1y", "3y", "5y", "10y", "max"] = Query(default="3y"),
    granularity: Literal["day", "week", "month", "year"] = Query(default="week"),
) -> dict[str, Any]:
    """Return split-adjusted historical price series since IPO (max), resampled by day/week/month/year."""
    from mcp_servers.market_data_mcp.server import fetch_price_history_filtered

    return await asyncio.to_thread(
        fetch_price_history_filtered,
        ticker,
        range_key=range,
        granularity=granularity,
    )


@router.get("/snapshot/{ticker}", response_model=AnalysisReport)
async def get_ticker_snapshot(
    ticker: str,
    lang: Literal["en", "zh"] = Query(default="en"),
    strategy_id: str = Query(default="steady_compounder"),
) -> AnalysisReport:
    """Instant deterministic market & fundamentals snapshot (0 LLM calls, Futu-style preview).
    Users inspect live price, fundamentals, 3Y chart, and recent news before deciding to run AI analysis.
    """
    from datetime import datetime, timezone
    from app.agents.nodes import evaluate_strategy_cards
    from app.schemas.report import GuardrailResult

    nodes = _build_cached_nodes()
    strategy = get_strategy_by_id(strategy_id)
    try:
        profile = await asyncio.to_thread(nodes.profile_fn, ticker)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        msg = str(exc)
        if "429" in msg or "too many requests" in msg.lower() or "rate limit" in msg.lower():
            raise HTTPException(
                status_code=503,
                detail="Yahoo Finance 临时限流（请等待 5-10 秒后重试，或点击上方 5 个秒开演示标的）。",
            ) from exc
        raise HTTPException(status_code=502, detail=f"Failed to fetch profile for '{ticker}': {msg}") from exc

    norm = profile.normalized_ticker
    if profile.asset_type == "ETF":
        fund_task = asyncio.to_thread(nodes.etf_fn, norm)
    else:
        fund_task = asyncio.to_thread(nodes.equity_fn, norm, strategy.quant_rules.max_fair_pe)

    hist_task = asyncio.to_thread(nodes.history_fn, norm, "3y")
    news_task = asyncio.to_thread(nodes.news_fn, norm, [f"{norm} {profile.name} stock news"], 90)
    try:
        fundamentals, price_history, news_items = await asyncio.gather(fund_task, hist_task, news_task)
    except Exception as exc:
        msg = str(exc)
        if "429" in msg or "too many requests" in msg.lower() or "rate limit" in msg.lower():
            raise HTTPException(
                status_code=503,
                detail="Yahoo Finance 临时限流（请等待 5-10 秒后重试）。",
            ) from exc
        raise HTTPException(status_code=502, detail=f"Failed to load snapshot for '{norm}': {msg}") from exc

    if fundamentals.current_price is None and not price_history:
        raise HTTPException(
            status_code=404,
            detail=f"Ticker '{norm}' not found or has no market data. Try searching by name or verify the code.",
        )

    cards = evaluate_strategy_cards(fundamentals, strategy, language=lang)
    currency_audit = (
        fundamentals.currency_audit if isinstance(fundamentals, EquityFundamentals) else None
    )

    return AnalysisReport(
        report_id=None,
        ticker=norm,
        name=profile.name,
        asset_type=profile.asset_type,
        language=lang,
        strategy_id=strategy.strategy_id,
        generated_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        current_price=fundamentals.current_price,
        currency=fundamentals.currency,
        valuation_thermometer=fundamentals.valuation_thermometer,
        verdict_summary="",
        compounder_cards=cards,
        price_history=price_history,
        bull_case=[],
        bear_case=[],
        cross_verification_notes=[],
        risk_radar=[],
        currency_audit=currency_audit,
        fundamentals=fundamentals,
        news_items=news_items,
        guardrail=GuardrailResult(passed=True, checked_numbers_count=0, matched_numbers_count=0),
        trace=[],
        disclaimer="For informational and research purposes only. Not financial advice.",
    )


class SearchResultItem(BaseModel):
    symbol: str
    name: str
    exchange: str = ""
    asset_type: Literal["EQUITY", "ETF"] = "EQUITY"


class QuotesRequest(BaseModel):
    tickers: list[str] = Field(..., max_length=30)
    force: bool = False


class QuoteItem(BaseModel):
    ticker: str
    name: str
    price: float | None = None
    prev_close: float | None = None
    change: float | None = None
    change_pct: float | None = None
    currency: str = "USD"


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=4000)


class ChatFileContext(BaseModel):
    filename: str = Field(..., max_length=200)
    text: str = Field(..., max_length=16000)


class ChatRequest(BaseModel):
    message: str = Field(default="", max_length=4000)
    history: list[ChatMessage] = Field(default_factory=list, max_length=16)
    language: Literal["en", "zh"] = "en"
    active_report: dict[str, Any] | None = None
    portfolio_summary: dict[str, Any] | None = None
    images: list[str] = Field(default_factory=list, max_length=4)
    file_contexts: list[ChatFileContext] = Field(default_factory=list, max_length=4)
    bypass_passcode: str | None = None


class ChatResponse(BaseModel):
    reply: str
    model_used: str
    latency_ms: int
    rag_citations: list[dict[str, Any]] = Field(default_factory=list)


class RagSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=600)
    ticker: str | None = None
    top_k: int = Field(default=5, ge=1, le=12)


class NewsPointSummary(BaseModel):
    headline: str
    impact: Literal["POSITIVE", "NEUTRAL", "NEGATIVE"] = "NEUTRAL"
    analysis: str


class NewsSummaryPayload(BaseModel):
    overall_sentiment: Literal["POSITIVE", "NEUTRAL", "NEGATIVE", "MIXED"] = "NEUTRAL"
    sentiment_label: str
    summary: str
    key_points: list[NewsPointSummary] = Field(default_factory=list)
    investment_advice: str


class NewsSummarizeRequest(BaseModel):
    ticker: str = Field(..., min_length=1, max_length=24)
    name: str = ""
    language: Literal["en", "zh"] = "zh"
    news_items: list[dict[str, Any]] = Field(default_factory=list, max_length=12)
    bypass_passcode: str | None = None


class NewsSummarizeResponse(NewsSummaryPayload):
    model_used: str
    latency_ms: int


def _search_tickers_sync(query: str) -> list[SearchResultItem]:
    q = query.strip()
    if not q:
        return []
    results: list[SearchResultItem] = []
    seen: set[str] = set()
    try:
        search = yf.Search(q, max_results=10)
        quotes = getattr(search, "quotes", None) or []
        for item in quotes:
            sym = str(item.get("symbol") or "").strip().upper()
            qtype = str(item.get("quoteType") or "").upper()
            if not sym or sym in seen or qtype not in {"EQUITY", "ETF", "MUTUALFUND"}:
                continue
            seen.add(sym)
            name = str(item.get("shortname") or item.get("longname") or sym).strip()
            exch = str(item.get("exchDisp") or item.get("exchange") or "").strip()
            asset_type: Literal["EQUITY", "ETF"] = "ETF" if qtype in {"ETF", "MUTUALFUND"} else "EQUITY"
            results.append(
                SearchResultItem(symbol=sym, name=name, exchange=exch, asset_type=asset_type)
            )
            if len(results) >= 8:
                break
    except Exception as exc:
        logger.debug("yfinance Search failed for %s: %s", q, exc)
    return results


def _to_tencent_quote_code(norm_ticker: str) -> str | None:
    if norm_ticker.endswith(".HK"):
        digits = norm_ticker[:-3]
        if digits.isdigit():
            return f"hk{digits.zfill(5)}"
        return None
    if "." not in norm_ticker and norm_ticker.replace("-", "").isalnum():
        return f"us{norm_ticker}"
    return None


def _fetch_tencent_batch_quotes_sync(norm_tickers: list[str]) -> dict[str, QuoteItem]:
    """Fetch US & HK quotes in a single fast HTTP request via Tencent Finance (avoids Yahoo 429 on VPS)."""
    from mcp_servers.market_data_mcp.calculators import safe_round

    code_to_ticker: dict[str, str] = {}
    for tk in norm_tickers:
        code = _to_tencent_quote_code(tk)
        if code:
            code_to_ticker[code] = tk

    if not code_to_ticker:
        return {}

    now = time.time()
    results: dict[str, QuoteItem] = {}
    try:
        query = ",".join(code_to_ticker.keys())
        resp = httpx.get(f"https://qt.gtimg.cn/q={query}", timeout=5.0)
        if resp.status_code != 200:
            return {}
        for line in resp.text.splitlines():
            line = line.strip()
            if not line.startswith("v_") or '="' not in line:
                continue
            lhs, rhs = line.split('="', 1)
            code = lhs[2:]
            norm = code_to_ticker.get(code)
            if not norm:
                continue
            body = rhs.rstrip('";')
            parts = body.split("~")
            if len(parts) < 33:
                continue
            try:
                price_val = float(parts[3]) if parts[3] else None
                prev_val = float(parts[4]) if parts[4] else None
                if price_val is None or price_val <= 0:
                    continue
                price = safe_round(price_val, 3)
                prev_close = safe_round(prev_val, 3) if (prev_val and prev_val > 0) else None
                change = round(float(parts[31]), 2) if parts[31] else None
                change_pct = round(float(parts[32]), 2) if parts[32] else None
                if change is None and price is not None and prev_close:
                    change = round(price - prev_close, 2)
                if change_pct is None and change is not None and prev_close:
                    change_pct = round((change / prev_close) * 100.0, 2)
                currency = "HKD" if norm.endswith(".HK") else "USD"
                item = QuoteItem(
                    ticker=norm,
                    name=parts[1].strip() or norm,
                    price=price,
                    prev_close=prev_close,
                    change=change,
                    change_pct=change_pct,
                    currency=currency,
                )
                _QUOTE_MEM_CACHE[norm] = (now, item.model_dump())
                results[norm] = item
            except (ValueError, IndexError):
                continue
    except Exception as exc:
        logger.debug("Tencent batch quote fetch failed: %s", exc)
    return results


def _fetch_single_quote_sync(raw_ticker: str, force: bool = False) -> QuoteItem:
    from mcp_servers.market_data_mcp.calculators import normalize_ticker, safe_round

    norm = normalize_ticker(raw_ticker)
    now = time.time()
    cached = _QUOTE_MEM_CACHE.get(norm)
    if not force and cached and (now - cached[0]) < _QUOTE_CACHE_TTL_SEC:
        return QuoteItem.model_validate(cached[1])

    price: float | None = None
    prev_close: float | None = None
    currency = "HKD" if norm.endswith(".HK") else "USD"
    name = norm
    try:
        t = yf.Ticker(norm)
        fi = t.fast_info
        if fi is not None:
            raw_p = getattr(fi, "last_price", None) or fi.get("lastPrice")
            raw_prev = getattr(fi, "previous_close", None) or fi.get("previousClose")
            raw_ccy = getattr(fi, "currency", None) or fi.get("currency")
            if raw_p is not None:
                price = safe_round(float(raw_p), 3)
            if raw_prev is not None:
                prev_close = safe_round(float(raw_prev), 3)
            if raw_ccy:
                currency = str(raw_ccy).upper()

        if price is None:
            hist = t.history(period="5d", interval="1d")
            if hist is not None and not hist.empty and "Close" in hist.columns:
                closes = hist["Close"].dropna().tolist()
                if closes:
                    price = safe_round(float(closes[-1]), 3)
                if len(closes) >= 2:
                    prev_close = safe_round(float(closes[-2]), 3)
    except Exception as exc:
        logger.debug("Fast quote failed for %s: %s", norm, exc)

    change: float | None = None
    change_pct: float | None = None
    if price is not None and prev_close is not None and prev_close > 0:
        change = round(price - prev_close, 2)
        change_pct = round((change / prev_close) * 100.0, 2)

    item = QuoteItem(
        ticker=norm,
        name=name,
        price=price,
        prev_close=prev_close,
        change=change,
        change_pct=change_pct,
        currency=currency,
    )
    if price is not None:
        _QUOTE_MEM_CACHE[norm] = (now, item.model_dump())
    return item


@router.get("/search", response_model=list[SearchResultItem])
async def search_tickers(q: str = Query(..., min_length=1, max_length=64)) -> list[SearchResultItem]:
    """Search equities & ETFs by ticker symbol or company name."""
    return await asyncio.to_thread(_search_tickers_sync, q)


@router.post("/quotes", response_model=dict[str, QuoteItem])
async def batch_quotes(payload: QuotesRequest) -> dict[str, QuoteItem]:
    """Fetch live prices & daily % changes using single-request Tencent batch quotes (Yahoo fallback)."""
    from mcp_servers.market_data_mcp.calculators import normalize_ticker

    unique_tickers = list(dict.fromkeys([normalize_ticker(t) for t in payload.tickers if t.strip()]))[:30]
    if not unique_tickers:
        return {}

    now = time.time()
    result: dict[str, QuoteItem] = {}
    missing: list[str] = []

    for norm in unique_tickers:
        cached = _QUOTE_MEM_CACHE.get(norm)
        if not payload.force and cached and (now - cached[0]) < _QUOTE_CACHE_TTL_SEC:
            result[norm] = QuoteItem.model_validate(cached[1])
        else:
            missing.append(norm)

    if missing:
        tx_items = await asyncio.to_thread(_fetch_tencent_batch_quotes_sync, missing)
        result.update(tx_items)
        still_missing = [tk for tk in missing if tk not in result]
        # Fallback sequentially to yfinance only for tickers unsupported by Tencent Finance
        for tk in still_missing:
            item = await asyncio.to_thread(_fetch_single_quote_sync, tk, payload.force)
            result[item.ticker] = item

    return result


class RuntimeSettingsPayload(BaseModel):
    llm_primary_model: str | None = None
    llm_fallback_models: str | None = None
    llm_timeout_seconds: int | None = Field(default=None, ge=10, le=180)
    daily_rate_limit_per_ip: int | None = Field(default=None, ge=1, le=500)
    news_provider: Literal["ddg_yf", "tavily"] | None = None
    tavily_api_key: str | None = None
    admin_passcode: str | None = None


@router.get("/settings")
async def get_runtime_settings() -> dict[str, Any]:
    """Return safe runtime platform settings (never exposes API keys)."""
    settings = get_settings()
    db_ok, db_detail = await check_db_health()
    return {
        "brand_en": "InvestGenius",
        "brand_zh": "投资天才",
        "openrouter_configured": bool(settings.openrouter_api_key),
        "llm_primary_model": settings.llm_primary_model,
        "llm_fallback_models": settings.llm_fallback_models,
        "llm_timeout_seconds": settings.llm_timeout_seconds,
        "llm_max_concurrency": settings.llm_max_concurrency,
        "news_provider": settings.news_provider,
        "tavily_configured": bool(settings.tavily_api_key),
        "sec_edgar_enabled": True,
        "daily_rate_limit_per_ip": settings.daily_rate_limit_per_ip,
        "database_connected": db_ok,
        "database_detail": db_detail,
    }


@router.post("/settings")
async def update_runtime_settings(payload: RuntimeSettingsPayload) -> dict[str, Any]:
    """Update runtime LLM/platform settings in-memory (requires ADMIN_PASSCODE if configured)."""
    settings = get_settings()
    if settings.admin_passcode:
        if not payload.admin_passcode or payload.admin_passcode != settings.admin_passcode:
            raise HTTPException(
                status_code=403,
                detail="Invalid or missing admin passcode. Enter ADMIN_PASSCODE to modify backend settings.",
            )
    if payload.llm_primary_model is not None and payload.llm_primary_model.strip():
        settings.llm_primary_model = payload.llm_primary_model.strip()
    if payload.llm_fallback_models is not None:
        settings.llm_fallback_models = payload.llm_fallback_models.strip()
    if payload.llm_timeout_seconds is not None:
        settings.llm_timeout_seconds = payload.llm_timeout_seconds
    if payload.daily_rate_limit_per_ip is not None:
        settings.daily_rate_limit_per_ip = payload.daily_rate_limit_per_ip
    if payload.news_provider is not None:
        settings.news_provider = payload.news_provider
    if payload.tavily_api_key is not None and payload.tavily_api_key.strip():
        settings.tavily_api_key = payload.tavily_api_key.strip()
    return await get_runtime_settings()


@router.post("/chat", response_model=ChatResponse)
async def research_chat(payload: ChatRequest, request: Request) -> ChatResponse:
    """Context-aware AI Research Assistant grounded in the active report, user portfolio, and InvestGenius architecture."""
    settings = get_settings()
    client_ip = _extract_client_ip(request)
    chat_daily_limit = max(settings.daily_rate_limit_per_ip * 5, 20)
    if is_superuser_request(request, settings):
        allowed, used = True, 0
    else:
        allowed, used, _remaining = await check_and_increment_rate_limit(
            f"chat:{client_ip}",
            daily_limit=chat_daily_limit,
            bypass_passcode=payload.bypass_passcode,
            admin_passcode=settings.admin_passcode,
        )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=(
                f"Daily AI Copilot limit reached ({used}/{chat_daily_limit} messages/day). "
                "Provide an admin passcode in Settings for unlimited access."
            ),
        )

    lang_note = (
        "Respond in clear, well-formatted Simplified Chinese (简体中文) using clean Markdown: "
        "short ### section headings, concise bullet points, **bold** key numbers/conclusions, "
        "and compact Markdown tables when comparing multiple metrics."
        if payload.language == "zh"
        else "Respond in clear, well-formatted English using clean Markdown: "
        "short ### section headings, concise bullet points, **bold** key numbers/conclusions, "
        "and compact Markdown tables when comparing multiple metrics."
    )

    context_blocks: list[str] = [
        (
            "ABOUT INVESTGENIUS ARCHITECTURE:\n"
            "- InvestGenius (投资天才) is an AI Long-Term Value & Anti-FOMO Equity/ETF Research Terminal built with FastAPI, LangGraph (parallel quant + news fan-out), "
            "2 FastMCP servers (market-data-mcp & news-intel-mcp), SQLite/PostgreSQL cache, and a pure-Python Critic Guardrail.\n"
            "- Investment Score (投资评分, 0-100, HIGHER = MORE ATTRACTIVE / BETTER ENTRY): computed deterministically as `100 - raw_valuation_heat`:\n"
            "  * 65-100: 值得买入 / 安全边际充足 (Value Zone, lower chase risk)\n"
            "  * 35-64: 中性观望 / 合理区间 (Fair Zone, suitable for staggered DCA)\n"
            "  * 0-34: 偏贵谨慎 / 追高风险高 (Hot Zone, high short-term FOMO risk)\n"
            "- IMPORTANT: The UI displays `investment_score` (higher = better entry). Always refer to `investment_score` (投资评分) in your reply and NEVER confuse the user by quoting the inverted internal heat score.\n"
            "- Note on falling stocks with a high Investment Score: the score reflects valuation & 3Y price position safety margin (buying low vs 3Y range & multiples). When a stock keeps falling, a high score means it is statistically cheap/near 3Y lows, NOT a guarantee that fundamentals are strong — always remind the user to weigh value-trap (价值陷阱) risks from fundamentals & news.\n"
            "- Equity Score weights: 3Y Price Position (35%), Valuation Multiple (30%), Analyst Target Consensus (20%), Shareholder Yield Cushion (15%).\n"
            "- ETF Score weights: 3Y Price Position (50%), Distance from 200D MA (30%), Drawdown from 3Y High (20%).\n"
            "- Cross-currency HK stocks (e.g., HKD trading vs CNY reporting) are automatically FX-normalized before computing ratios.\n"
            "- Negative/distorted Trailing PE stocks (e.g., TTWO) automatically fall back to Forward PE, P/S, and Cash-to-Debt."
        )
    ]

    if payload.active_report:
        rep = payload.active_report
        raw_th = rep.get("valuation_thermometer") or {}
        raw_heat = raw_th.get("score")
        safety_score = raw_th.get("valuation_safety_score")
        if safety_score is None and isinstance(raw_heat, (int, float)):
            safety_score = round(max(0.0, min(100.0, 100.0 - float(raw_heat))), 1)
        inv_score = raw_th.get("composite_score") if raw_th.get("composite_score") is not None else safety_score
        compact_report = {
            "ticker": rep.get("ticker"),
            "name": rep.get("name"),
            "asset_type": rep.get("asset_type"),
            "current_price": rep.get("current_price"),
            "currency": rep.get("currency"),
            "investment_score": inv_score,
            "quality_score": raw_th.get("quality_score"),
            "valuation_safety_score": safety_score,
            "data_completeness_pct": raw_th.get("data_completeness_pct", 100),
            "value_trap_warning": raw_th.get("value_trap_warning"),
            "investment_score_zone": raw_th.get("zone"),
            "valuation_thermometer": raw_th,
            "verdict_summary": rep.get("verdict_summary"),
            "compounder_cards": rep.get("compounder_cards"),
            "bull_case": rep.get("bull_case"),
            "bear_case": rep.get("bear_case"),
            "cross_verification_notes": rep.get("cross_verification_notes"),
            "fundamentals": rep.get("fundamentals"),
            "risk_radar": (rep.get("risk_radar") or [])[:5],
        }
        context_blocks.append(
            "ACTIVE ASSET REPORT CONTEXT:\n" + json.dumps(compact_report, ensure_ascii=False)[:6500]
        )

    if payload.portfolio_summary:
        context_blocks.append(
            "USER PAPER PORTFOLIO & WATCHLIST CONTEXT:\n"
            + json.dumps(payload.portfolio_summary, ensure_ascii=False)[:2500]
        )

    rag_citations: list[dict[str, Any]] = []
    if payload.message.strip():
        active_ticker = (
            str(payload.active_report.get("ticker") or "").strip().upper()
            if payload.active_report
            else None
        ) or None
        try:
            rag_hits = await hybrid_search(
                query=payload.message.strip(),
                ticker=active_ticker,
                top_k=4,
            )
            if not rag_hits and active_ticker:
                # Fallback to cross-ticker knowledge base if current ticker has no uploaded filings
                rag_hits = await hybrid_search(query=payload.message.strip(), ticker=None, top_k=3)
            if rag_hits:
                rag_text = format_rag_context(rag_hits, max_chars=4500)
                context_blocks.append(
                    "UPLOADED FILING / RESEARCH REPORT EXCERPTS (HYBRID RAG — cite as [Filename p.X] when used):\n"
                    + rag_text
                )
                rag_citations = [
                    {
                        "citation": h.citation_label,
                        "filename": h.filename,
                        "ticker": h.ticker,
                        "page_start": h.page_start,
                        "page_end": h.page_end,
                        "snippet": h.content[:220],
                        "rrf_score": round(h.rrf_score, 5),
                    }
                    for h in rag_hits
                ]
        except Exception as exc:
            logger.debug("Hybrid RAG lookup skipped in /api/chat: %s", exc)

    system_prompt = (
        "You are InvestGenius Copilot (投资天才 AI 助手), a decisive, candid senior buy-side portfolio manager & equity research partner embedded in the user's private terminal.\n"
        f"{lang_note}\n"
        "RULES:\n"
        "1. BE DIRECT AND DECISIVE: When the user asks whether to buy, sell, add, trim, or hold, ALWAYS give a clear, unambiguous recommendation in the VERY FIRST LINE (e.g., **结论：建议分批小仓位买入 / 建议先观望等待回踩 / 建议逢高减仓 / 建议继续持有**), along with concrete price zones, position-sizing % suggestions, and 2-3 core data-backed reasons.\n"
        "2. STRICTLY FORBIDDEN: NEVER dodge the question with phrases like '我不能替你做决定', '我没有资格告诉你买不买', '作为AI研究助手无法提供买卖建议', or lecture the user with disclaimers at the top! The user wants a clear analytical stance, not wishy-washy hedging. Put at most a single brief italic line at the very bottom (*注：以上为基于量化数据的研究观点，不构成持牌投顾建议。*).\n"
        "3. Base all numerical answers strictly on ACTIVE ASSET REPORT CONTEXT, USER PAPER PORTFOLIO CONTEXT, and any uploaded images/documents. Never invent prices or ratios.\n"
        "4. When the user asks about their holdings, reference their actual cost basis, unrealized P&L, and position weight to offer concrete action plans.\n"
        "5. If screenshots or uploaded files (PDF, Excel, CSV, TXT) are provided, analyze their contents directly and integrate them into your verdict.\n\n"
        + "\n\n".join(context_blocks)
    )

    chat_messages: list[dict[str, Any]] = [
        {"role": m.role, "content": m.content} for m in payload.history[-10:]
    ]

    user_text_parts: list[str] = []
    if payload.file_contexts:
        for fc in payload.file_contexts[:4]:
            user_text_parts.append(
                f"[Uploaded File: {fc.filename}]\n{fc.text[:8000]}"
            )
    if payload.message.strip():
        user_text_parts.append(payload.message.strip())
    elif payload.images:
        user_text_parts.append(
            "请结合这张截图和当前标的/持仓信息，直接给我清晰的分析与操作结论。"
            if payload.language == "zh"
            else "Analyze this screenshot in the context of the active stock/portfolio and give me a direct verdict."
        )

    combined_text = "\n\n".join(user_text_parts).strip() or "Analyze this."
    valid_images = [
        img for img in payload.images[:4] if isinstance(img, str) and img.startswith("data:image/")
    ]
    if valid_images:
        content_blocks: list[dict[str, Any]] = [{"type": "text", "text": combined_text}]
        for img_url in valid_images:
            content_blocks.append({"type": "image_url", "image_url": {"url": img_url}})
        chat_messages.append({"role": "user", "content": content_blocks})
    else:
        chat_messages.append({"role": "user", "content": combined_text})

    try:
        router = get_llm_router()
        reply, usage = await router.generate_chat(
            system_prompt=system_prompt,
            messages=chat_messages,
            temperature=0.35,
        )
        return ChatResponse(
            reply=reply,
            model_used=usage.model_used,
            latency_ms=usage.latency_ms,
            rag_citations=rag_citations,
        )
    except Exception as exc:
        logger.exception("Chat endpoint failed")
        raise HTTPException(status_code=502, detail=f"AI Copilot temporarily unavailable: {exc}") from exc


@router.post("/news/summarize", response_model=NewsSummarizeResponse)
async def summarize_news(payload: NewsSummarizeRequest, request: Request) -> NewsSummarizeResponse:
    """Summarize recent news items, evaluate positive/negative impact, and provide disciplined investment perspective."""
    settings = get_settings()
    client_ip = _extract_client_ip(request)
    if not is_superuser_request(request, settings):
        limit = max(settings.daily_rate_limit_per_ip * 5, 15)
        allowed, used, _ = await check_and_increment_rate_limit(
            f"news_sum:{client_ip}",
            daily_limit=limit,
            bypass_passcode=payload.bypass_passcode,
            admin_passcode=settings.admin_passcode,
        )
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail=f"Daily news summary limit reached ({used}/{limit}).",
            )

    if not payload.news_items:
        raise HTTPException(status_code=400, detail="No news items provided to summarize.")

    compact_news = [
        {
            "title": str(item.get("title") or "")[:180],
            "source": str(item.get("source") or "")[:40],
            "published_at": str(item.get("published_at") or "")[:10],
            "snippet": str(item.get("snippet") or "")[:260],
        }
        for item in payload.news_items[:10]
    ]

    lang_instruction = (
        "Respond strictly in concise Simplified Chinese (简体中文). "
        "For sentiment_label use one of: '整体偏正面', '整体偏负面', '多空交织', '中性观望'."
        if payload.language == "zh"
        else "Respond strictly in concise English. "
        "For sentiment_label use one of: 'Bullish / Positive', 'Bearish / Negative', 'Mixed Signals', 'Neutral'."
    )

    system_prompt = (
        "You are an objective institutional equity research analyst for InvestGenius.\n"
        f"{lang_instruction}\n"
        "Analyze ONLY the provided recent news items for the stock/ETF.\n"
        "Return a valid JSON object matching the schema:\n"
        "- overall_sentiment: POSITIVE | NEUTRAL | NEGATIVE | MIXED\n"
        "- sentiment_label: short label\n"
        "- summary: 2-3 crisp sentences summarizing the overall recent news narrative\n"
        "- key_points: 3 to 5 most impactful news takeaways, each with headline, impact (POSITIVE/NEUTRAL/NEGATIVE), and 1-sentence analysis\n"
        "- investment_advice: 2-3 practical, disciplined sentences explaining what these news developments mean for a long-term investor (entry timing, key things to watch, risk control). End with a brief reminder that this is for research only, not financial advice."
    )
    user_prompt = (
        f"Asset: {payload.ticker.upper()} ({payload.name or payload.ticker.upper()})\n"
        f"Recent News Items:\n{json.dumps(compact_news, ensure_ascii=False)}"
    )

    try:
        llm = get_llm_router()
        res = await llm.generate_structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_model=NewsSummaryPayload,
            temperature=0.25,
        )
        return NewsSummarizeResponse(
            **res.data.model_dump(),
            model_used=res.usage.model_used,
            latency_ms=res.usage.latency_ms,
        )
    except Exception as exc:
        logger.exception("News summarize endpoint failed")
        raise HTTPException(status_code=502, detail=f"AI 资讯总结暂时不可用: {exc}") from exc


@router.post("/chat/parse-file")
async def parse_chat_attachment(file: UploadFile = File(...)) -> dict[str, Any]:
    """Extract text/tables from uploaded PDF, Excel (.xlsx/.xls), CSV, TXT, MD, or JSON for AI Copilot."""
    filename = file.filename or "attachment"
    ext = Path(filename).suffix.lower()
    raw = await file.read()
    if len(raw) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File too large (max 10 MB).")

    text = ""
    try:
        if ext == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(raw))
            pages = [page.extract_text() or "" for page in reader.pages[:25]]
            text = "\n\n".join(p.strip() for p in pages if p.strip())
        elif ext in {".xlsx", ".xls"}:
            import pandas as pd

            sheets = pd.read_excel(io.BytesIO(raw), sheet_name=None)
            parts: list[str] = []
            for sname, df in list(sheets.items())[:5]:
                parts.append(f"### Sheet: {sname}\n{df.head(80).to_csv(index=False)}")
            text = "\n\n".join(parts)
        elif ext == ".csv":
            text = raw.decode("utf-8", errors="replace")
        elif ext in {".txt", ".md", ".json", ".log"}:
            text = raw.decode("utf-8", errors="replace")
        else:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported document format '{ext}'. Supported: PDF, XLSX, XLS, CSV, TXT, MD, JSON, or images.",
            )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse '{filename}': {exc}") from exc

    cleaned = text.strip()[:12000]
    if not cleaned:
        raise HTTPException(
            status_code=400,
            detail=f"No readable text extracted from '{filename}' (if it is a scanned PDF, paste a screenshot instead).",
        )
    return {"filename": filename, "text": cleaned, "char_count": len(cleaned)}


# ==============================================================================
# Hybrid RAG Knowledge Base (Financial Filings / Annual Reports / Research PDFs)
# ==============================================================================


@router.get("/rag/documents")
async def get_rag_documents(ticker: str | None = Query(default=None)) -> dict[str, Any]:
    """List indexed research documents (optionally filtered by ticker)."""
    docs = await list_research_documents(ticker=ticker)
    return {"documents": docs, "total": len(docs)}


@router.post("/rag/documents")
async def upload_rag_document(
    file: UploadFile = File(...),
    ticker: str = Form(...),
    doc_type: str = Form("annual_report"),
) -> dict[str, Any]:
    """Upload and index a financial filing / research PDF/MD/TXT into Hybrid RAG."""
    filename = file.filename or "filing.pdf"
    ext = Path(filename).suffix.lower()
    if ext not in {".pdf", ".md", ".txt", ".csv"}:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format '{ext}'. Supported: .pdf, .md, .txt, .csv",
        )
    raw = await file.read()
    if len(raw) > 20 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File too large (max 20 MB).")

    try:
        doc = await ingest_research_document(
            ticker=ticker,
            filename=filename,
            raw_bytes=raw,
            doc_type=doc_type,
        )
        return {"ok": True, "document": doc}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Failed to index research document %s", filename)
        raise HTTPException(status_code=500, detail=f"Indexing failed: {exc}") from exc


@router.delete("/rag/documents/{doc_id}")
async def remove_rag_document(doc_id: str) -> dict[str, Any]:
    """Delete an indexed research document and all its chunks."""
    deleted = await delete_research_document(doc_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Document not found.")
    return {"ok": True, "deleted_id": doc_id}


@router.post("/rag/search")
async def search_rag_documents(payload: RagSearchRequest) -> dict[str, Any]:
    """Run Hybrid Search (BM25 + pgvector/cosine + RRF + Reranker) over uploaded filings."""
    hits = await hybrid_search(
        query=payload.query,
        ticker=payload.ticker,
        top_k=payload.top_k,
    )
    return {
        "query": payload.query,
        "ticker": payload.ticker.strip().upper() if payload.ticker else None,
        "hits": [h.to_dict() for h in hits],
    }


# ==============================================================================
# Zero-Token Portfolio Alert Monitor (On-Demand Scan & Notification Push)
# ==============================================================================


class AlertScanRequest(BaseModel):
    tickers: list[str] = Field(default_factory=list, max_length=20)
    notify: bool = False


@router.post("/alerts/scan")
async def run_portfolio_alert_scan(payload: AlertScanRequest) -> dict[str, Any]:
    """Run deterministic zero-token anomaly & valuation scan across given or private portfolio tickers."""
    tickers = [t.strip().upper() for t in payload.tickers if t.strip()]
    if not tickers and PRIVATE_PORTFOLIO_PATH.is_file():
        try:
            raw = json.loads(PRIVATE_PORTFOLIO_PATH.read_text(encoding="utf-8"))
            pos = [str(p.get("ticker", "")) for p in raw.get("positions", []) if isinstance(p, dict)]
            wl = [str(w.get("ticker", "")) for w in raw.get("watchlist", []) if isinstance(w, dict)]
            tickers = list(dict.fromkeys(t.strip().upper() for t in (*pos, *wl) if t.strip()))
        except Exception:
            tickers = []

    result = await scan_portfolio_tickers(tickers)
    if payload.notify and result["alert_count"] > 0:
        result["notification"] = await send_alert_notification(result["digest"])
    return result
