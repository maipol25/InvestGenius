from __future__ import annotations

import httpx
import pytest

from app.config import Settings
from app.monitor.alerts import (
    evaluate_ticker_alerts,
    scan_portfolio_tickers,
    send_alert_notification,
)
from app.schemas.market import CurrencyAudit, EquityFundamentals, ValuationThermometer


def _sample_equity(*, score: float, zone: str, dist_200: float, high_3y: float, trap: str | None = None) -> EquityFundamentals:
    return EquityFundamentals(
        ticker="0700.HK",
        name="Tencent Holdings",
        current_price=380.0,
        currency="HKD",
        high_3y=high_3y,
        ma_200d=410.0,
        distance_from_200d_ma_pct=dist_200,
        currency_audit=CurrencyAudit(
            trading_currency="HKD",
            reporting_currency="CNY",
            fx_rate_applied=1.08,
            normalized=True,
        ),
        valuation_thermometer=ValuationThermometer(
            score=score,
            composite_score=round(100.0 - score, 1),
            zone=zone,  # type: ignore[arg-type]
            asset_type="EQUITY",
            value_trap_warning=trap,
        ),
    )


def test_zero_token_alert_rules_trigger_accurately() -> None:
    fund = _sample_equity(
        score=24.0,
        zone="COOL",
        dist_200=-7.3,
        high_3y=530.0,
        trap="Low quality score despite cheap multiple",
    )
    alerts = evaluate_ticker_alerts(fund)
    codes = {a.reason_code for a in alerts}
    assert "VALUE_BUY_ZONE" in codes
    assert "BELOW_200D_MA" in codes
    assert "DEEP_DRAWDOWN" in codes
    assert "VALUE_TRAP_WARNING" in codes


@pytest.mark.asyncio
async def test_scan_portfolio_uses_zero_tokens_and_formats_digest() -> None:
    fund = _sample_equity(score=22.0, zone="COOL", dist_200=-6.0, high_3y=430.0)
    res = await scan_portfolio_tickers(["0700.HK"], fetch_fn=lambda _tk: fund)
    assert res["llm_tokens_used"] == 0
    assert res["scanned_count"] == 1
    assert res["alert_count"] >= 2
    assert "0700.HK" in res["digest"]


@pytest.mark.asyncio
async def test_send_alert_notification_telegram_and_unconfigured() -> None:
    # Unconfigured -> clean no-op
    noop = await send_alert_notification("hello", settings=Settings(telegram_bot_token="", telegram_chat_id="", alert_webhook_url=""))
    assert noop["sent"] is False

    # Configured Telegram -> sends POST cleanly
    captured: list[str] = []

    def _handler(req: httpx.Request) -> httpx.Response:
        captured.append(str(req.url))
        return httpx.Response(200, json={"ok": True})

    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(transport=transport) as client:
        res = await send_alert_notification(
            "Test Alert",
            settings=Settings(telegram_bot_token="123:ABC", telegram_chat_id="99999"),
            http_client=client,
        )
    assert res["sent"] is True
    assert res["channels"] == ["telegram"]
    assert any("api.telegram.org/bot123:ABC/sendMessage" in u for u in captured)
