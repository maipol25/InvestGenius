from __future__ import annotations

import logging
import sys
import threading
import time
from pathlib import Path
from typing import Any

# Ensure backend/ is importable when running this MCP server standalone
_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

import httpx
import pandas as pd
import yfinance as yf

try:
    from mcp.server.mcpserver import MCPServer as FastMCP
except ImportError:  # pragma: no cover - fallback for mcp v1.x
    from mcp.server.fastmcp import FastMCP  # type: ignore[no-redef]

from app.schemas.market import (
    AssetProfile,
    AssetType,
    EquityFundamentals,
    EtfFundamentals,
    PricePoint,
    TopHolding,
)
from mcp_servers.market_data_mcp.calculators import (
    classify_trailing_pe,
    compute_cagr_and_max_drawdown,
    compute_equity_thermometer,
    compute_etf_thermometer,
    enrich_equity_2d_score,
    enrich_etf_2d_score,
    normalize_ticker,
    safe_round,
)
from mcp_servers.market_data_mcp.fx_normalizer import (
    build_currency_audit,
    canonical_currency,
    convert_to_trading_currency,
)

logger = logging.getLogger(__name__)
mcp = FastMCP("market-data-mcp")


def _to_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
        if pd.isna(f):
            return None
        return f
    except (TypeError, ValueError):
        return None


def _detect_asset_type(info: dict[str, Any]) -> AssetType:
    quote_type = str(info.get("quoteType") or "").upper()
    if quote_type in {"ETF", "MUTUALFUND", "INDEX"}:
        return "ETF"
    return "EQUITY"


def _extract_dividend_yield_pct(info: dict[str, Any], current_price: float | None) -> float | None:
    div_rate = _to_float(info.get("dividendRate"))
    if div_rate is not None and div_rate >= 0 and current_price is not None and current_price > 0:
        return safe_round((div_rate / current_price) * 100.0, 2)

    trailing_yield = _to_float(info.get("trailingAnnualDividendYield"))
    if trailing_yield is not None and trailing_yield >= 0:
        # trailingAnnualDividendYield is always a decimal ratio in yfinance (e.g. 0.0125 -> 1.25%)
        return safe_round(trailing_yield * 100.0, 2)

    raw_yield = _to_float(info.get("dividendYield"))
    if raw_yield is not None and raw_yield >= 0:
        # yfinance >=0.2.50 often returns dividendYield already as a percentage (e.g., 1.25)
        pct = raw_yield if raw_yield > 0.25 else raw_yield * 100.0
        return safe_round(pct, 2)

    # ETF fallback field
    etf_yield = _to_float(info.get("yield"))
    if etf_yield is not None and etf_yield >= 0:
        pct = etf_yield * 100.0 if etf_yield <= 0.25 else etf_yield
        return safe_round(pct, 2)

    return None


def _extract_expense_ratio_pct(info: dict[str, Any]) -> float | None:
    net_er = _to_float(info.get("netExpenseRatio"))
    if net_er is not None and net_er >= 0:
        # yfinance netExpenseRatio is already in percent (e.g. 0.03 for VOO = 0.03%)
        return safe_round(net_er, 3)

    for key in ("annualReportExpenseRatio", "expenseRatio"):
        val = _to_float(info.get(key))
        if val is not None and val >= 0:
            # Usually decimal (0.0003 -> 0.03%)
            pct = val * 100.0 if val < 0.05 else val
            return safe_round(pct, 3)

    return None


def _extract_price_stats(hist: pd.DataFrame) -> dict[str, float | None]:
    if hist is None or hist.empty or "Close" not in hist.columns:
        return {
            "last_close": None,
            "high_3y": None,
            "low_3y": None,
            "ma_200d": None,
            "years_span": None,
        }

    closes = hist["Close"].dropna()
    if closes.empty:
        return {
            "last_close": None,
            "high_3y": None,
            "low_3y": None,
            "ma_200d": None,
            "years_span": None,
        }

    last_close = float(closes.iloc[-1])
    high_3y = float(closes.max())
    low_3y = float(closes.min())
    ma_200d = float(closes.tail(200).mean()) if len(closes) >= 20 else None

    days_span = (closes.index[-1] - closes.index[0]).days
    years_span = max(days_span / 365.25, 0.1) if days_span > 0 else None

    return {
        "last_close": last_close,
        "high_3y": high_3y,
        "low_3y": low_3y,
        "ma_200d": ma_200d,
        "years_span": years_span,
    }


def _extract_fcf_fallback(ticker_obj: yf.Ticker, info: dict[str, Any]) -> float | None:
    fcf = _to_float(info.get("freeCashflow"))
    if fcf is not None:
        return fcf

    try:
        cf = ticker_obj.cashflow
        if cf is not None and not cf.empty:
            for label in ("Free Cash Flow", "FreeCashFlow"):
                if label in cf.index:
                    series = cf.loc[label].dropna()
                    if not series.empty:
                        return _to_float(series.iloc[0])
    except Exception as exc:  # pragma: no cover - defensive
        logger.debug("Cashflow statement fallback failed: %s", exc)
    return None


_YF_CACHE_TTL_SEC = 900.0  # 15 minutes in-process deduplication cache
_YF_INFO_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_YF_HIST_CACHE: dict[tuple[str, str], tuple[float, pd.DataFrame]] = {}
_YF_COOLDOWN_UNTIL: float = 0.0  # Circuit breaker when Yahoo 429s cloud VPS IP
_YF_LOCKS_GUARD = threading.Lock()
_YF_TICKER_LOCKS: dict[str, threading.Lock] = {}


def _get_ticker_lock(norm: str) -> threading.Lock:
    with _YF_LOCKS_GUARD:
        lock = _YF_TICKER_LOCKS.get(norm)
        if lock is None:
            lock = threading.Lock()
            _YF_TICKER_LOCKS[norm] = lock
        return lock


def _is_rate_limit_exc(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "429" in msg or "too many requests" in msg or "rate limit" in msg


def _to_tencent_base_code(norm: str) -> str | None:
    if norm.endswith(".HK"):
        digits = norm[:-3]
        return f"hk{digits.zfill(5)}" if digits.isdigit() else None
    if "." not in norm and norm.replace("-", "").isalnum():
        return f"us{norm}"
    return None


def _fetch_tencent_info_fallback(norm: str) -> dict[str, Any]:
    """Build a yfinance-compatible info dict from Tencent Finance when Yahoo rate-limits a cloud IP."""
    code = _to_tencent_base_code(norm)
    if not code:
        return {}
    try:
        resp = httpx.get(f"https://qt.gtimg.cn/q={code}", timeout=5.0)
        if resp.status_code != 200 or '="' not in resp.text:
            return {}
        body = resp.text.split('="', 1)[1].split('";', 1)[0]
        parts = body.split("~")
        if len(parts) < 40:
            return {}
        price = _to_float(parts[3])
        if price is None or price <= 0:
            return {}

        is_hk = norm.endswith(".HK")
        raw_sym = parts[2].strip() if len(parts) > 2 else norm
        full_code = f"hk{raw_sym.zfill(5)}" if is_hk else f"us{raw_sym}"
        name = (parts[46].strip() if (not is_hk and len(parts) > 46 and parts[46].strip()) else parts[1].strip()) or norm
        type_tag = parts[56].upper() if len(parts) > 56 else ""
        is_etf = ("ETF" in type_tag) or ("ETF" in name.upper()) or (norm in {"VOO", "QQQM", "QQQ", "SPY", "IVV", "VTI", "SCHD", "3195.HK"})
        pe_val = _to_float(parts[39]) if len(parts) > 39 else None
        mkt_cap_yi = _to_float(parts[45]) if len(parts) > 45 else None
        pb_val = _to_float(parts[51]) if (not is_hk and len(parts) > 51) else (_to_float(parts[46]) if is_hk and len(parts) > 46 else None)
        div_pct = _to_float(parts[52]) if (not is_hk and len(parts) > 52) else None

        return {
            "shortName": name,
            "longName": name,
            "quoteType": "ETF" if is_etf else "EQUITY",
            "currency": "HKD" if is_hk else "USD",
            "financialCurrency": "HKD" if is_hk else "USD",
            "currentPrice": price,
            "regularMarketPrice": price,
            "trailingPE": pe_val if (pe_val and pe_val > 0) else None,
            "priceToBook": pb_val if (pb_val and pb_val > 0) else None,
            "marketCap": (mkt_cap_yi * 1e8) if (mkt_cap_yi and mkt_cap_yi > 0) else None,
            "dividendYield": (div_pct / 100.0) if (div_pct and 0 < div_pct < 30) else None,
            "_tencent_full_code": full_code,
            "_source": "tencent_fallback",
        }
    except Exception as exc:
        logger.debug("Tencent info fallback failed for %s: %s", norm, exc)
        return {}


def _adjust_unadjusted_splits(df: pd.DataFrame) -> pd.DataFrame:
    """Detect and forward-adjust unadjusted stock-split cliffs (e.g. NVDA 4:1, 10:1) on fallback feeds."""
    if df is None or len(df) < 3 or "Close" not in df.columns:
        return df
    out = df.copy()
    closes = out["Close"].astype(float).tolist()
    common_ratios = (2, 3, 4, 5, 7, 10, 20)
    # Scan backwards so cumulative splits compound cleanly
    for i in range(len(closes) - 1, 0, -1):
        prev_c = closes[i - 1]
        curr_c = closes[i]
        if prev_c <= 0 or curr_c <= 0:
            continue
        ratio = prev_c / curr_c
        if ratio < 1.85:
            continue
        matched = next((r for r in common_ratios if abs(ratio - r) / r <= 0.14), None)
        if matched is not None:
            for col in ("Close", "High", "Low", "Open"):
                if col in out.columns:
                    out.iloc[:i, out.columns.get_loc(col)] = out.iloc[:i, out.columns.get_loc(col)] / float(matched)
            for j in range(i):
                closes[j] /= float(matched)
    return out


def _fetch_tencent_history_fallback(norm: str, period: str = "3y") -> pd.DataFrame:
    """Fetch historical price data (up to IPO/max) from Tencent Finance when Yahoo chart API fails."""
    info = _YF_INFO_CACHE.get(norm, (0.0, {}))[1]
    full_code = info.get("_tencent_full_code")
    if not full_code:
        fb = _fetch_tencent_info_fallback(norm)
        full_code = fb.get("_tencent_full_code") or _to_tencent_base_code(norm)
    if not full_code:
        return pd.DataFrame()
    ktype = "day" if period in {"1mo", "3mo", "6mo", "1y"} else ("month" if period == "max" else "week")
    count_map = {
        "1mo": 30,
        "3mo": 90,
        "6mo": 140,
        "1y": 260,
        "3y": 160,
        "5y": 265,
        "10y": 525,
        "max": 480,
    }
    bars = count_map.get(period, 160)
    try:
        url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={full_code},{ktype},,,{bars},qfq"
        data = httpx.get(url, timeout=6.0).json()
        node = (data.get("data") or {}).get(full_code) or {}
        used_qfq = f"qfq{ktype}" in node and bool(node.get(f"qfq{ktype}"))
        rows = node.get(f"qfq{ktype}") or node.get(ktype) or []
        if not rows:
            return pd.DataFrame()
        dates: list[str] = []
        closes: list[float] = []
        highs: list[float] = []
        lows: list[float] = []
        for r in rows:
            if len(r) >= 3:
                c = _to_float(r[2])
                if c is not None and c > 0:
                    dates.append(str(r[0]))
                    closes.append(c)
                    h = _to_float(r[3]) if len(r) >= 4 else c
                    lo = _to_float(r[4]) if len(r) >= 5 else c
                    highs.append(h if (h and h > 0) else c)
                    lows.append(lo if (lo and lo > 0) else c)
        if not dates:
            return pd.DataFrame()
        idx = pd.to_datetime(dates)
        df = pd.DataFrame({"Close": closes, "High": highs, "Low": lows}, index=idx)
        # Tencent US klines lack qfq forward-adjustment; auto-fix split cliffs (e.g. NVDA 4:1, 10:1)
        if not used_qfq:
            df = _adjust_unadjusted_splits(df)
        return df
    except Exception as exc:
        logger.debug("Tencent history fallback failed for %s: %s", norm, exc)
        return pd.DataFrame()


def _get_ticker_info_cached(norm: str) -> dict[str, Any]:
    global _YF_COOLDOWN_UNTIL
    now = time.time()
    cached = _YF_INFO_CACHE.get(norm)
    if cached and (now - cached[0]) < _YF_CACHE_TTL_SEC:
        return cached[1]
    lock = _get_ticker_lock(norm)
    with lock:
        now = time.time()
        cached = _YF_INFO_CACHE.get(norm)
        if cached and (now - cached[0]) < _YF_CACHE_TTL_SEC:
            return cached[1]
        if now >= _YF_COOLDOWN_UNTIL:
            try:
                info = yf.Ticker(norm).info or {}
                if info and (info.get("regularMarketPrice") or info.get("currentPrice") or info.get("shortName")):
                    _YF_INFO_CACHE[norm] = (time.time(), info)
                    return info
            except Exception as exc:
                if _is_rate_limit_exc(exc):
                    logger.warning("Yahoo Finance 429 on %s — brief 45s cooldown + Tencent fallback.", norm)
                    _YF_COOLDOWN_UNTIL = time.time() + 45.0
                else:
                    logger.debug("yfinance info failed for %s: %s", norm, exc)
        # Short-lived fallback to Tencent Finance only when Yahoo is temporarily unavailable
        fb = _fetch_tencent_info_fallback(norm)
        if fb:
            _YF_INFO_CACHE[norm] = (time.time() - (_YF_CACHE_TTL_SEC - 120.0), fb)
            return fb
        return {}


def _get_ticker_history_cached(norm: str, period: str = "3y", interval: str = "1d") -> pd.DataFrame:
    key = (norm, f"{period}:{interval}")
    now = time.time()
    cached = _YF_HIST_CACHE.get(key)
    if cached and (now - cached[0]) < _YF_CACHE_TTL_SEC:
        return cached[1]
    lock = _get_ticker_lock(norm)
    with lock:
        now = time.time()
        cached = _YF_HIST_CACHE.get(key)
        if cached and (now - cached[0]) < _YF_CACHE_TTL_SEC:
            return cached[1]
        # Always try Yahoo Finance chart API first (split-adjusted auto_adjust=True, separate quota from .info)
        try:
            hist = yf.Ticker(norm).history(period=period, interval=interval, auto_adjust=True)
            if hist is not None and not hist.empty:
                _YF_HIST_CACHE[key] = (time.time(), hist)
                return hist
        except Exception as exc:
            logger.debug("yfinance history failed for %s (%s/%s): %s", norm, period, interval, exc)
        fb_hist = _fetch_tencent_history_fallback(norm, period=period)
        if not fb_hist.empty:
            _YF_HIST_CACHE[key] = (time.time() - (_YF_CACHE_TTL_SEC - 120.0), fb_hist)
            return fb_hist
        return pd.DataFrame()


def _extract_statement_fallbacks(ticker_obj: yf.Ticker, info: dict[str, Any]) -> dict[str, float | None]:
    """Fallback to income_stmt & balance_sheet when yfinance .info omits HK/global corporate ratios."""
    out: dict[str, float | None] = {
        "roe_pct": None,
        "rev_growth_pct": None,
        "ni_growth_pct": None,
        "total_cash": None,
        "total_debt": None,
        "debt_to_equity": None,
    }
    need_income = info.get("returnOnEquity") is None or info.get("revenueGrowth") is None or info.get("earningsGrowth") is None
    need_balance = info.get("returnOnEquity") is None or info.get("totalCash") is None or info.get("totalDebt") is None or info.get("debtToEquity") is None
    if not need_income and not need_balance:
        return out
    if time.time() < _YF_COOLDOWN_UNTIL or info.get("_source") == "tencent_fallback":
        return out

    def _first_two(df: pd.DataFrame | None, labels: tuple[str, ...]) -> tuple[float | None, float | None]:
        if df is None or df.empty:
            return None, None
        for lb in labels:
            if lb in df.index:
                vals = [_to_float(v) for v in df.loc[lb].dropna().tolist()]
                vals = [v for v in vals if v is not None]
                if vals:
                    return vals[0], (vals[1] if len(vals) >= 2 else None)
        return None, None

    latest_ni: float | None = None
    try:
        if need_income:
            inc = ticker_obj.income_stmt
            rev0, rev1 = _first_two(inc, ("Total Revenue", "Operating Revenue", "Revenue"))
            if rev0 is not None and rev1 is not None and abs(rev1) > 0:
                out["rev_growth_pct"] = safe_round(((rev0 - rev1) / abs(rev1)) * 100.0, 2)
            ni0, ni1 = _first_two(
                inc,
                ("Net Income", "Net Income Common Stockholders", "Net Income Including Noncontrolling Interests"),
            )
            latest_ni = ni0
            if ni0 is not None and ni1 is not None and abs(ni1) > 0:
                out["ni_growth_pct"] = safe_round(((ni0 - ni1) / abs(ni1)) * 100.0, 2)
    except Exception as exc:  # pragma: no cover - defensive
        logger.debug("Income statement fallback failed: %s", exc)

    try:
        if need_balance:
            bs = ticker_obj.balance_sheet
            cash0, _ = _first_two(
                bs,
                ("Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments", "Cash Financial"),
            )
            debt0, _ = _first_two(bs, ("Total Debt", "Long Term Debt And Capital Lease Obligation", "Long Term Debt"))
            eq0, _ = _first_two(
                bs,
                ("Stockholders Equity", "Total Equity Gross Minority Interest", "Common Stock Equity"),
            )
            out["total_cash"] = cash0
            out["total_debt"] = debt0
            if debt0 is not None and eq0 is not None and eq0 > 0:
                out["debt_to_equity"] = safe_round(debt0 / eq0, 2)
            if latest_ni is not None and eq0 is not None and eq0 > 0:
                out["roe_pct"] = safe_round((latest_ni / eq0) * 100.0, 2)
    except Exception as exc:  # pragma: no cover - defensive
        logger.debug("Balance sheet fallback failed: %s", exc)

    return out


def fetch_asset_profile(ticker: str) -> AssetProfile:
    norm = normalize_ticker(ticker)
    info = _get_ticker_info_cached(norm)

    asset_type = _detect_asset_type(info)
    name = info.get("shortName") or info.get("longName") or norm
    trading_ccy = canonical_currency(info.get("currency"), default="USD")
    fin_ccy = (
        canonical_currency(info.get("financialCurrency"), default=trading_ccy)
        if asset_type == "EQUITY"
        else None
    )

    summary_note = None
    if asset_type == "ETF":
        summary_note = (
            "Detected ETF asset. Routed to ETF evaluation mode "
            "(3Y price position, expense ratio, CAGR/drawdown, holdings concentration)."
        )

    return AssetProfile(
        ticker=ticker,
        normalized_ticker=norm,
        name=name,
        asset_type=asset_type,
        exchange=info.get("exchange"),
        sector=info.get("sector"),
        industry=info.get("industry"),
        currency=trading_ccy,
        financial_currency=fin_ccy,
        summary_note=summary_note,
    )


def fetch_equity_fundamentals(ticker: str, max_fair_pe: float = 28.0) -> EquityFundamentals:
    norm = normalize_ticker(ticker)
    t = yf.Ticker(norm)
    info = _get_ticker_info_cached(norm)
    hist = _get_ticker_history_cached(norm, period="3y")
    stats = _extract_price_stats(hist)
    missing: dict[str, str] = {}

    name = info.get("shortName") or info.get("longName") or norm
    current_price = _to_float(info.get("currentPrice")) or _to_float(info.get("regularMarketPrice")) or stats["last_close"]
    current_price = safe_round(current_price, 2)
    if current_price is None:
        missing["current_price"] = "Current market price unavailable from yfinance."

    high_3y = safe_round(stats["high_3y"], 2)
    low_3y = safe_round(stats["low_3y"], 2)
    ma_200d = safe_round(stats["ma_200d"], 2)

    price_pos_3y = None
    if current_price is not None and high_3y is not None and low_3y is not None and high_3y > low_3y:
        price_pos_3y = safe_round((current_price - low_3y) / (high_3y - low_3y) * 100.0, 1)

    dist_200d = None
    if current_price is not None and ma_200d is not None and ma_200d > 0:
        dist_200d = safe_round((current_price - ma_200d) / ma_200d * 100.0, 2)

    # Currency audit & normalization (e.g., 0700.HK trades in HKD, reports in CNY)
    currency_audit = build_currency_audit(
        trading_currency=info.get("currency"),
        reporting_currency=info.get("financialCurrency"),
    )

    market_cap = _to_float(info.get("marketCap"))
    stmt_fb = _extract_statement_fallbacks(t, info)
    raw_fcf = _extract_fcf_fallback(t, info)
    raw_cash = _to_float(info.get("totalCash"))
    if raw_cash is None:
        raw_cash = stmt_fb["total_cash"]
    raw_debt = _to_float(info.get("totalDebt"))
    if raw_debt is None:
        raw_debt = stmt_fb["total_debt"]

    converted_fcf = convert_to_trading_currency(raw_fcf, currency_audit)
    converted_cash = convert_to_trading_currency(raw_cash, currency_audit)
    converted_debt = convert_to_trading_currency(raw_debt, currency_audit)

    fcf_yield_pct = None
    if converted_fcf is not None and market_cap is not None and market_cap > 0:
        fcf_yield_pct = safe_round((converted_fcf / market_cap) * 100.0, 2)
    else:
        missing["fcf_yield_pct"] = "Free cash flow or market cap unavailable."

    cash_to_debt = None
    if converted_cash is not None and converted_debt is not None and converted_debt > 0:
        cash_to_debt = safe_round(converted_cash / converted_debt, 2)
    elif converted_cash is not None and (converted_debt is None or converted_debt == 0):
        missing["cash_to_debt"] = "Total debt is zero or unavailable."

    # Valuation multiples + Negative/Distorted Trailing PE safeguard
    trailing_pe = safe_round(_to_float(info.get("trailingPE")), 2)
    forward_pe = safe_round(_to_float(info.get("forwardPE")), 2)
    price_to_sales = safe_round(_to_float(info.get("priceToSalesTrailing12Months")), 2)
    trailing_pe_status, trailing_pe_note = classify_trailing_pe(trailing_pe, forward_pe)
    if trailing_pe is None:
        missing["trailing_pe"] = trailing_pe_note or "Trailing PE unavailable."

    # Profitability, Growth & Leverage (with financial statement fallbacks for HK/global stocks)
    raw_roe = _to_float(info.get("returnOnEquity"))
    roe_pct = safe_round(raw_roe * 100.0, 2) if raw_roe is not None else stmt_fb["roe_pct"]
    if roe_pct is None:
        missing["roe_pct"] = "Return on Equity (ROE) unavailable from data source."

    raw_rev_g = _to_float(info.get("revenueGrowth"))
    rev_growth_pct = safe_round(raw_rev_g * 100.0, 2) if raw_rev_g is not None else stmt_fb["rev_growth_pct"]
    if rev_growth_pct is None:
        missing["revenue_growth_yoy_pct"] = "YoY revenue growth unavailable from data source."

    raw_ni_g = _to_float(info.get("earningsGrowth"))
    ni_growth_pct = safe_round(raw_ni_g * 100.0, 2) if raw_ni_g is not None else stmt_fb["ni_growth_pct"]
    if ni_growth_pct is None:
        missing["net_income_growth_yoy_pct"] = "YoY net income growth unavailable from data source."

    # yfinance reports debtToEquity as a percentage (e.g., 150.0 = 1.50x)
    raw_dte = _to_float(info.get("debtToEquity"))
    debt_to_equity = safe_round(raw_dte / 100.0, 2) if raw_dte is not None else stmt_fb["debt_to_equity"]
    if debt_to_equity is None:
        missing["debt_to_equity"] = "Debt-to-Equity ratio unavailable from data source."

    dividend_yield_pct = _extract_dividend_yield_pct(info, current_price)

    analyst_target = safe_round(_to_float(info.get("targetMeanPrice")), 2)
    analyst_upside = None
    if analyst_target is not None and current_price is not None and current_price > 0:
        analyst_upside = safe_round((analyst_target - current_price) / current_price * 100.0, 2)
    else:
        missing["analyst_target_mean"] = "Analyst consensus target price unavailable."

    thermometer = compute_equity_thermometer(
        current_price=current_price,
        low_3y=low_3y,
        high_3y=high_3y,
        forward_pe=forward_pe,
        trailing_pe=trailing_pe,
        trailing_pe_status=trailing_pe_status,
        analyst_target_mean=analyst_target,
        fcf_yield_pct=fcf_yield_pct,
        dividend_yield_pct=dividend_yield_pct,
        max_fair_pe=max_fair_pe,
    )
    thermometer = enrich_equity_2d_score(
        thermometer,
        roe_pct=roe_pct,
        free_cash_flow=converted_fcf,
        fcf_yield_pct=fcf_yield_pct,
        revenue_growth_yoy_pct=rev_growth_pct,
        net_income_growth_yoy_pct=ni_growth_pct,
        debt_to_equity=debt_to_equity,
        cash_to_debt=cash_to_debt,
    )

    return EquityFundamentals(
        ticker=norm,
        name=name,
        current_price=current_price,
        currency=currency_audit.trading_currency,
        market_cap=safe_round(market_cap, 2),
        high_3y=high_3y,
        low_3y=low_3y,
        price_position_3y_pct=price_pos_3y,
        ma_200d=ma_200d,
        distance_from_200d_ma_pct=dist_200d,
        trailing_pe=trailing_pe,
        trailing_pe_status=trailing_pe_status,
        trailing_pe_note=trailing_pe_note,
        forward_pe=forward_pe,
        price_to_sales=price_to_sales,
        roe_pct=roe_pct,
        free_cash_flow=converted_fcf,
        fcf_yield_pct=fcf_yield_pct,
        revenue_growth_yoy_pct=rev_growth_pct,
        net_income_growth_yoy_pct=ni_growth_pct,
        debt_to_equity=debt_to_equity,
        total_cash=converted_cash,
        total_debt=converted_debt,
        cash_to_debt=cash_to_debt,
        dividend_yield_pct=dividend_yield_pct,
        analyst_target_mean=analyst_target,
        analyst_upside_pct=analyst_upside,
        currency_audit=currency_audit,
        valuation_thermometer=thermometer,
        missing_fields=missing,
    )


def fetch_etf_fundamentals(ticker: str) -> EtfFundamentals:
    norm = normalize_ticker(ticker)
    t = yf.Ticker(norm)
    info = _get_ticker_info_cached(norm)
    hist = _get_ticker_history_cached(norm, period="3y")
    stats = _extract_price_stats(hist)
    missing: dict[str, str] = {}

    name = info.get("shortName") or info.get("longName") or norm
    currency = canonical_currency(info.get("currency"), default="USD")
    current_price = (
        _to_float(info.get("regularMarketPrice"))
        or _to_float(info.get("navPrice"))
        or stats["last_close"]
    )
    current_price = safe_round(current_price, 2)
    if current_price is None:
        missing["current_price"] = "Current ETF price unavailable from yfinance."

    high_3y = safe_round(stats["high_3y"], 2)
    low_3y = safe_round(stats["low_3y"], 2)
    ma_200d = safe_round(stats["ma_200d"], 2)

    price_pos_3y = None
    if current_price is not None and high_3y is not None and low_3y is not None and high_3y > low_3y:
        price_pos_3y = safe_round((current_price - low_3y) / (high_3y - low_3y) * 100.0, 1)

    dist_200d = None
    if current_price is not None and ma_200d is not None and ma_200d > 0:
        dist_200d = safe_round((current_price - ma_200d) / ma_200d * 100.0, 2)

    drawdown_from_high = None
    if current_price is not None and high_3y is not None and high_3y > 0:
        drawdown_from_high = safe_round(max(0.0, (high_3y - current_price) / high_3y * 100.0), 2)

    expense_ratio_pct = _extract_expense_ratio_pct(info)
    if expense_ratio_pct is None:
        missing["expense_ratio_pct"] = "ETF expense ratio unavailable in yfinance."

    dividend_yield_pct = _extract_dividend_yield_pct(info, current_price)
    if dividend_yield_pct is None:
        missing["dividend_yield_pct"] = "ETF dividend yield unavailable."

    cagr_3y = None
    max_dd_3y = None
    if hist is not None and not hist.empty and "Close" in hist.columns and stats["years_span"]:
        closes = [float(x) for x in hist["Close"].dropna().tolist()]
        cagr_3y, max_dd_3y = compute_cagr_and_max_drawdown(closes, stats["years_span"])
    else:
        missing["cagr_3y_pct"] = "Insufficient 3Y price history for CAGR/Max Drawdown."

    # Top holdings via yfinance funds_data (best-effort)
    top_holdings: list[TopHolding] = []
    top_10_weight_pct: float | None = None
    concentration_note: str | None = None
    try:
        funds_data = t.funds_data
        holdings_df = funds_data.top_holdings if funds_data is not None else None
        if holdings_df is not None and not holdings_df.empty:
            total_w = 0.0
            for idx, row in holdings_df.head(10).iterrows():
                symbol = str(idx)
                h_name = str(row.get("Name") or symbol)
                raw_w = _to_float(row.get("Holding Percent"))
                w_pct = safe_round(raw_w * 100.0, 2) if raw_w is not None else None
                if w_pct is not None:
                    total_w += w_pct
                top_holdings.append(TopHolding(symbol=symbol, name=h_name, weight_pct=w_pct))
            if total_w > 0:
                top_10_weight_pct = round(total_w, 2)
                if top_10_weight_pct >= 50.0:
                    concentration_note = f"High top-10 concentration ({top_10_weight_pct:.1f}%)."
                elif top_10_weight_pct >= 30.0:
                    concentration_note = f"Moderate top-10 concentration ({top_10_weight_pct:.1f}%)."
                else:
                    concentration_note = f"Well-diversified top-10 weight ({top_10_weight_pct:.1f}%)."
    except Exception as exc:  # pragma: no cover - defensive
        logger.debug("ETF top holdings lookup unavailable for %s: %s", norm, exc)
        missing["top_holdings"] = "Top holdings breakdown unavailable from yfinance."

    thermometer = compute_etf_thermometer(
        current_price=current_price,
        low_3y=low_3y,
        high_3y=high_3y,
        ma_200d=ma_200d,
    )
    thermometer = enrich_etf_2d_score(
        thermometer,
        expense_ratio_pct=expense_ratio_pct,
        cagr_3y_pct=cagr_3y,
        max_drawdown_3y_pct=max_dd_3y,
        top_10_weight_pct=top_10_weight_pct,
    )

    return EtfFundamentals(
        ticker=norm,
        name=name,
        current_price=current_price,
        currency=currency,
        high_3y=high_3y,
        low_3y=low_3y,
        price_position_3y_pct=price_pos_3y,
        ma_200d=ma_200d,
        distance_from_200d_ma_pct=dist_200d,
        drawdown_from_3y_high_pct=drawdown_from_high,
        expense_ratio_pct=expense_ratio_pct,
        dividend_yield_pct=dividend_yield_pct,
        cagr_3y_pct=cagr_3y,
        max_drawdown_3y_pct=max_dd_3y,
        top_holdings=top_holdings,
        top_10_weight_pct=top_10_weight_pct,
        concentration_note=concentration_note,
        valuation_thermometer=thermometer,
        missing_fields=missing,
    )


def fetch_price_history_filtered(
    ticker: str,
    *,
    range_key: str = "3y",
    granularity: str = "week",
) -> dict[str, Any]:
    """Fetch flexible historical price series (1m..10y) resampled by day/week/month/year."""
    norm = normalize_ticker(ticker)
    period_map = {
        "1m": "1mo",
        "6m": "6mo",
        "1y": "1y",
        "3y": "3y",
        "5y": "5y",
        "10y": "10y",
        "max": "max",
    }
    yf_period = period_map.get(range_key, "3y")
    yf_interval = (
        "1mo"
        if (yf_period == "max" and granularity in {"month", "year"})
        else ("1wk" if (yf_period in {"10y", "max"} and granularity == "week") else "1d")
    )
    hist = _get_ticker_history_cached(norm, period=yf_period, interval=yf_interval)
    if hist is None or hist.empty or "Close" not in hist.columns:
        return {
            "ticker": norm,
            "range": range_key,
            "granularity": granularity,
            "high": None,
            "low": None,
            "change_pct": None,
            "points": [],
        }

    cols = ["Close"]
    if "High" in hist.columns:
        cols.append("High")
    if "Low" in hist.columns:
        cols.append("Low")
    df = hist[cols].dropna(subset=["Close"]).copy()
    if df.empty:
        return {
            "ticker": norm,
            "range": range_key,
            "granularity": granularity,
            "high": None,
            "low": None,
            "change_pct": None,
            "points": [],
        }

    # Compute 200D MA on raw series before resampling (approx 40 bars if weekly)
    avg_gap_days = 7.0
    if len(df.index) >= 3:
        diffs = df.index.to_series().diff().dropna().dt.days
        if not diffs.empty:
            avg_gap_days = max(1.0, float(diffs.median()))
    ma_window = 200 if avg_gap_days <= 2.5 else 40
    df["MA200"] = df["Close"].rolling(window=ma_window, min_periods=min(10, ma_window)).mean()

    if granularity == "day":
        sampled = df
        date_fmt = "%Y-%m-%d"
    elif granularity == "month":
        agg: dict[str, str] = {"Close": "last", "MA200": "last"}
        if "High" in df.columns:
            agg["High"] = "max"
        if "Low" in df.columns:
            agg["Low"] = "min"
        sampled = df.resample("ME").agg(agg).dropna(subset=["Close"])
        date_fmt = "%Y-%m"
    elif granularity == "year":
        agg = {"Close": "last", "MA200": "last"}
        if "High" in df.columns:
            agg["High"] = "max"
        if "Low" in df.columns:
            agg["Low"] = "min"
        sampled = df.resample("YE").agg(agg).dropna(subset=["Close"])
        date_fmt = "%Y"
    else:
        agg = {"Close": "last", "MA200": "last"}
        if "High" in df.columns:
            agg["High"] = "max"
        if "Low" in df.columns:
            agg["Low"] = "min"
        sampled = df.resample("W-FRI").agg(agg).dropna(subset=["Close"])
        date_fmt = "%Y-%m-%d"

    points: list[dict[str, Any]] = []
    for ts, row in sampled.iterrows():
        c_val = safe_round(float(row["Close"]), 2)
        if c_val is None:
            continue
        pt: dict[str, Any] = {
            "date": ts.strftime(date_fmt),
            "close": c_val,
            "ma_200d": safe_round(float(row["MA200"]), 2) if pd.notna(row["MA200"]) else None,
        }
        if "High" in sampled.columns and pd.notna(row["High"]):
            pt["high"] = safe_round(float(row["High"]), 2)
        if "Low" in sampled.columns and pd.notna(row["Low"]):
            pt["low"] = safe_round(float(row["Low"]), 2)
        points.append(pt)

    closes = [p["close"] for p in points]
    period_high = safe_round(max(closes), 2) if closes else None
    period_low = safe_round(min(closes), 2) if closes else None
    change_pct = (
        round(((closes[-1] - closes[0]) / closes[0]) * 100.0, 2)
        if len(closes) >= 2 and closes[0] > 0
        else None
    )
    return {
        "ticker": norm,
        "range": range_key,
        "granularity": granularity,
        "high": period_high,
        "low": period_low,
        "change_pct": change_pct,
        "points": points,
    }


def fetch_price_history(ticker: str, period: str = "3y") -> list[PricePoint]:
    norm = normalize_ticker(ticker)
    hist = _get_ticker_history_cached(norm, period=period)
    if hist is None or hist.empty or "Close" not in hist.columns:
        return []

    df = hist[["Close"]].dropna().copy()
    df["MA200"] = df["Close"].rolling(window=200, min_periods=20).mean()

    # Downsample to weekly Friday close for lightweight Recharts payload
    weekly = df.resample("W-FRI").last().dropna(subset=["Close"])
    points: list[PricePoint] = []
    for ts, row in weekly.iterrows():
        close_val = safe_round(float(row["Close"]), 2)
        ma_val = safe_round(float(row["MA200"]), 2) if pd.notna(row["MA200"]) else None
        if close_val is not None:
            points.append(PricePoint(date=ts.strftime("%Y-%m-%d"), close=close_val, ma_200d=ma_val))
    return points


# ==============================================================================
# MCP Tool Wrappers
# ==============================================================================


@mcp.tool()
def get_asset_profile(ticker: str) -> dict[str, Any]:
    """Normalize ticker, detect EQUITY vs ETF, and return asset metadata & currency info."""
    return fetch_asset_profile(ticker).model_dump()


@mcp.tool()
def get_equity_fundamentals(ticker: str, max_fair_pe: float = 28.0) -> dict[str, Any]:
    """Fetch corporate equity fundamentals with FX normalization and deterministic Valuation Thermometer."""
    return fetch_equity_fundamentals(ticker, max_fair_pe=max_fair_pe).model_dump()


@mcp.tool()
def get_etf_fundamentals(ticker: str) -> dict[str, Any]:
    """Fetch ETF-specific fundamentals (expense ratio, 3Y CAGR, max drawdown, top holdings, Thermometer)."""
    return fetch_etf_fundamentals(ticker).model_dump()


@mcp.tool()
def get_price_history(ticker: str, period: str = "3y") -> list[dict[str, Any]]:
    """Return downsampled weekly price points and 200-day moving average for charting."""
    return [pt.model_dump() for pt in fetch_price_history(ticker, period=period)]


if __name__ == "__main__":
    mcp.run()
