from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import httpx

from app.config import Settings, get_settings
from app.schemas.market import EquityFundamentals, EtfFundamentals

logger = logging.getLogger(__name__)
HKT = timezone(timedelta(hours=8))


@dataclass
class AlertItem:
    ticker: str
    name: str
    severity: str  # HIGH | MEDIUM | INFO
    reason_code: str
    title: str
    detail: str
    current_price: float
    currency: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def evaluate_ticker_alerts(
    fundamentals: EquityFundamentals | EtfFundamentals,
) -> list[AlertItem]:
    """Pure-Python zero-token anomaly & valuation threshold scanner."""
    alerts: list[AlertItem] = []
    th = fundamentals.valuation_thermometer
    composite = th.composite_score if th.composite_score is not None else round(100.0 - th.score, 1)
    ticker = fundamentals.ticker
    name = fundamentals.name
    price = fundamentals.current_price
    ccy = fundamentals.currency

    if th.value_trap_warning:
        alerts.append(
            AlertItem(
                ticker=ticker,
                name=name,
                severity="HIGH",
                reason_code="VALUE_TRAP_WARNING",
                title=f"⚠️ {ticker} 触发价值陷阱预警",
                detail=f"现价 {price:.2f} {ccy} · 综合分 {composite:.1f} · {th.value_trap_warning}",
                current_price=price,
                currency=ccy,
            )
        )

    if th.zone == "COOL" or composite >= 70.0:
        alerts.append(
            AlertItem(
                ticker=ticker,
                name=name,
                severity="MEDIUM",
                reason_code="VALUE_BUY_ZONE",
                title=f"🟢 {ticker} 进入高安全边际买区",
                detail=f"现价 {price:.2f} {ccy} · 综合评分 {composite:.1f}/100（安全边际充足，可关注分批建仓）",
                current_price=price,
                currency=ccy,
            )
        )
    elif th.zone == "HOT" or composite <= 30.0:
        alerts.append(
            AlertItem(
                ticker=ticker,
                name=name,
                severity="MEDIUM",
                reason_code="HOT_OVERVALUED",
                title=f"🔴 {ticker} 估值偏热 / 追高风险",
                detail=f"现价 {price:.2f} {ccy} · 综合评分 {composite:.1f}/100（建议谨慎追高或逢高止盈）",
                current_price=price,
                currency=ccy,
            )
        )

    dist_200 = getattr(fundamentals, "distance_from_200d_ma_pct", None)
    if dist_200 is not None and dist_200 <= -5.0:
        alerts.append(
            AlertItem(
                ticker=ticker,
                name=name,
                severity="MEDIUM",
                reason_code="BELOW_200D_MA",
                title=f"📉 {ticker} 跌破 200 日均线 {abs(dist_200):.1f}%",
                detail=f"现价 {price:.2f} {ccy}，低于 200D 均线（{fundamentals.ma_200d or 0:.2f}），建议复核基本面变化",
                current_price=price,
                currency=ccy,
            )
        )

    dd_3y = getattr(fundamentals, "drawdown_from_3y_high_pct", None)
    if dd_3y is None:
        high_3y = getattr(fundamentals, "high_3y", None)
        if high_3y and high_3y > 0 and price > 0:
            dd_3y = round(max(0.0, (high_3y - price) / high_3y * 100.0), 1)
    if dd_3y is not None and dd_3y >= 25.0:
        alerts.append(
            AlertItem(
                ticker=ticker,
                name=name,
                severity="INFO",
                reason_code="DEEP_DRAWDOWN",
                title=f"🔎 {ticker} 距 3 年高点回撤 {dd_3y:.1f}%",
                detail=f"现价 {price:.2f} {ccy}，较 3 年高点大幅回撤，适合打开终端检查是否错杀",
                current_price=price,
                currency=ccy,
            )
        )

    return alerts


def format_alert_digest(
    alerts: list[AlertItem],
    scanned_tickers: list[str],
) -> str:
    now_hkt = datetime.now(HKT).strftime("%Y-%m-%d %H:%M HKT")
    if not alerts:
        return (
            f"📊 InvestGenius 每日持仓巡检 ({now_hkt})\n"
            f"已扫描 {len(scanned_tickers)} 只标的（0 Token），当前无触发阈值异动。"
        )
    lines = [
        f"📊 InvestGenius 每日持仓异动简报 ({now_hkt})",
        f"扫描标的：{len(scanned_tickers)} 只 · 触发提醒：{len(alerts)} 条（纯 Python 零 Token 巡检）",
        "",
    ]
    for a in alerts[:15]:
        lines.append(f"• {a.title}\n  {a.detail}")
    return "\n".join(lines)


async def scan_portfolio_tickers(
    tickers: list[str],
    *,
    fetch_fn: Callable[[str], EquityFundamentals | EtfFundamentals] | None = None,
) -> dict[str, Any]:
    """Scan a list of tickers deterministically (zero LLM tokens) and return triggered alerts."""
    unique = list(dict.fromkeys(t.strip().upper() for t in tickers if t and t.strip()))[:20]

    def _default_fetch(tk: str) -> EquityFundamentals | EtfFundamentals:
        from mcp_servers.market_data_mcp.server import (
            fetch_asset_profile,
            fetch_equity_fundamentals,
            fetch_etf_fundamentals,
        )

        prof = fetch_asset_profile(tk)
        if prof.asset_type == "ETF":
            return fetch_etf_fundamentals(prof.normalized_ticker)
        return fetch_equity_fundamentals(prof.normalized_ticker)

    fetcher = fetch_fn or _default_fetch
    all_alerts: list[AlertItem] = []
    errors: list[dict[str, str]] = []

    for tk in unique:
        try:
            fund = await asyncio.to_thread(fetcher, tk)
            all_alerts.extend(evaluate_ticker_alerts(fund))
        except Exception as exc:
            errors.append({"ticker": tk, "error": str(exc)})

    digest = format_alert_digest(all_alerts, unique)
    return {
        "scanned_count": len(unique),
        "scanned_tickers": unique,
        "alert_count": len(all_alerts),
        "alerts": [a.to_dict() for a in all_alerts],
        "errors": errors,
        "digest": digest,
        "llm_tokens_used": 0,
    }


async def send_alert_notification(
    message: str,
    *,
    settings: Settings | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Deliver alert digest to Telegram Bot and/or generic Webhook (no-op if unconfigured)."""
    cfg = settings or get_settings()
    channels: list[str] = []
    errors: list[str] = []

    own_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=12.0)
    try:
        if cfg.telegram_bot_token.strip() and cfg.telegram_chat_id.strip():
            url = f"https://api.telegram.org/bot{cfg.telegram_bot_token.strip()}/sendMessage"
            try:
                resp = await client.post(
                    url,
                    json={
                        "chat_id": cfg.telegram_chat_id.strip(),
                        "text": message[:4000],
                        "disable_web_page_preview": True,
                    },
                )
                if resp.status_code < 300:
                    channels.append("telegram")
                else:
                    errors.append(f"telegram:{resp.status_code}")
            except Exception as exc:
                errors.append(f"telegram:{exc}")

        if cfg.alert_webhook_url.strip():
            try:
                resp = await client.post(
                    cfg.alert_webhook_url.strip(),
                    json={"text": message[:4000], "source": "investgenius"},
                )
                if resp.status_code < 300:
                    channels.append("webhook")
                else:
                    errors.append(f"webhook:{resp.status_code}")
            except Exception as exc:
                errors.append(f"webhook:{exc}")
    finally:
        if own_client:
            await client.aclose()

    if not channels and not errors:
        return {"sent": False, "channels": [], "reason": "No Telegram or Webhook configured."}
    return {"sent": bool(channels), "channels": channels, "errors": errors}


def _load_private_tickers(portfolio_path: Path) -> list[str]:
    if not portfolio_path.is_file():
        return []
    try:
        data = json.loads(portfolio_path.read_text(encoding="utf-8"))
        pos = [str(p.get("ticker", "")) for p in data.get("positions", []) if isinstance(p, dict)]
        wl = [str(w.get("ticker", "")) for w in data.get("watchlist", []) if isinstance(w, dict)]
        return list(dict.fromkeys(t.strip().upper() for t in (*pos, *wl) if t.strip()))
    except Exception:
        return []


async def run_daily_alert_loop(
    stop_event: asyncio.Event,
    portfolio_path: Path,
) -> None:
    """Zero-dependency background daily HKT scheduler for zero-token portfolio scans."""
    settings = get_settings()
    last_run_date = ""
    logger.info(
        "Daily zero-token portfolio alert scheduler started (trigger hour=%02d:30 HKT)",
        settings.daily_alert_hour_hkt,
    )
    while not stop_event.is_set():
        try:
            now_hkt = datetime.now(HKT)
            today_str = now_hkt.strftime("%Y-%m-%d")
            if (
                now_hkt.weekday() < 5  # Mon-Fri
                and now_hkt.hour == settings.daily_alert_hour_hkt
                and now_hkt.minute >= 30
                and last_run_date != today_str
            ):
                last_run_date = today_str
                tickers = _load_private_tickers(portfolio_path)
                if tickers:
                    result = await scan_portfolio_tickers(tickers)
                    if result["alert_count"] > 0:
                        await send_alert_notification(result["digest"], settings=settings)
                    logger.info(
                        "Daily alert scan complete: %d tickers, %d alerts",
                        result["scanned_count"],
                        result["alert_count"],
                    )
        except Exception as exc:
            logger.warning("Daily alert scheduler iteration warning: %s", exc)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=300.0)
        except asyncio.TimeoutError:
            continue
