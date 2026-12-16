from __future__ import annotations

import json
import pytest
from httpx import ASGITransport, AsyncClient

from app.api import routes as api_routes
from app.config import Settings
from app.db.database import dispose_db, init_db, save_report
from app.main import create_app
from app.schemas.market import (
    CurrencyAudit,
    EquityFundamentals,
    PricePoint,
    ValuationThermometer,
)
from app.schemas.report import AnalysisReport, CompounderCard, GuardrailResult


def _mock_report(ticker: str = "AAPL", language: str = "en") -> AnalysisReport:
    return AnalysisReport(
        ticker=ticker,
        name=f"{ticker} Corp",
        asset_type="EQUITY",
        language=language,  # type: ignore[arg-type]
        strategy_id="steady_compounder",
        generated_at="2026-12-16T06:00:00Z",
        current_price=200.0,
        currency="USD",
        valuation_thermometer=ValuationThermometer(score=45.0, zone="FAIR", asset_type="EQUITY"),
        verdict_summary="Fairly valued long-term compounder.",
        compounder_cards=[
            CompounderCard(
                key="profitability_roe",
                title="Profitability (ROE)",
                value_display="25.0%",
                status="GREEN",
                analogy="Strong return on equity.",
            )
        ],
        price_history=[PricePoint(date="2026-12-12", close=200.0, ma_200d=190.0)],
        currency_audit=CurrencyAudit(
            trading_currency="USD",
            reporting_currency="USD",
            fx_rate_applied=1.0,
            normalized=False,
        ),
        fundamentals=EquityFundamentals(
            ticker=ticker,
            name=f"{ticker} Corp",
            current_price=200.0,
            currency="USD",
            currency_audit=CurrencyAudit(
                trading_currency="USD",
                reporting_currency="USD",
                fx_rate_applied=1.0,
                normalized=False,
            ),
            valuation_thermometer=ValuationThermometer(score=45.0, zone="FAIR", asset_type="EQUITY"),
        ),
        guardrail=GuardrailResult(passed=True, checked_numbers_count=5, matched_numbers_count=5),
    )


@pytest.mark.asyncio
async def test_api_health_strategies_presets_and_sse_rate_limit(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    db_file = tmp_path / "test_vg.db"
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    await init_db(db_url)

    # Seed one preset report
    await save_report(_mock_report("VOO", "en"), is_preset=True)

    # Override settings for deterministic rate-limit testing
    test_settings = Settings(
        openrouter_api_key="test-key",
        database_url=db_url,
        daily_rate_limit_per_ip=2,
        admin_passcode="secret-admin",
    )
    monkeypatch.setattr(api_routes, "get_settings", lambda: test_settings)

    async def fake_run_analysis(ticker: str, **kwargs):
        cb = kwargs.get("event_callback")
        if cb:
            await cb("node_start", {"node": "planner", "message": f"Planning {ticker}"})
            await cb("guardrail_check", {"passed": True, "mismatches": [], "retry_count": 0})
        return _mock_report(ticker.upper(), kwargs.get("language", "en"))

    monkeypatch.setattr(api_routes, "run_analysis", fake_run_analysis)

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Health
        health = await client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["database"]["connected"] is True

        # 2. Strategies
        strategies = await client.get("/api/strategies")
        assert strategies.status_code == 200
        assert len(strategies.json()) == 3

        # 3. Presets
        presets = await client.get("/api/presets?lang=en")
        assert presets.status_code == 200
        assert len(presets.json()) == 1
        assert presets.json()[0]["ticker"] == "VOO"

        # 4. SSE live stream (run 1 & 2 succeed, run 3 hits daily IP limit)
        headers = {"x-forwarded-for": "203.0.113.10"}
        resp1 = await client.post("/api/analyze/stream", json={"ticker": "AAPL", "language": "en"}, headers=headers)
        assert resp1.status_code == 200
        assert "event: node_start" in resp1.text
        assert "event: guardrail_check" in resp1.text
        assert "event: report_ready" in resp1.text

        # Extract saved report_id and verify GET /api/reports/{id}
        ready_line = [line for line in resp1.text.splitlines() if line.startswith("data:")][-1]
        ready_payload = json.loads(ready_line.removeprefix("data:").strip())
        report_id = ready_payload["report_id"]
        archived = await client.get(f"/api/reports/{report_id}")
        assert archived.status_code == 200
        assert archived.json()["ticker"] == "AAPL"

        resp2 = await client.post("/api/analyze/stream", json={"ticker": "NVDA", "language": "en"}, headers=headers)
        assert resp2.status_code == 200

        resp3 = await client.post("/api/analyze/stream", json={"ticker": "TTWO", "language": "en"}, headers=headers)
        assert resp3.status_code == 429
        assert "RATE_LIMIT_EXCEEDED" in resp3.text

        # 5. Bypass passcode allows unlimited runs
        resp4 = await client.post(
            "/api/analyze/stream",
            json={"ticker": "TTWO", "language": "en", "bypass_passcode": "secret-admin"},
            headers=headers,
        )
        assert resp4.status_code == 200
        assert "event: report_ready" in resp4.text

        # 6. Search, Quotes, and Context-Aware Chat endpoints
        monkeypatch.setattr(
            api_routes,
            "_search_tickers_sync",
            lambda q: [api_routes.SearchResultItem(symbol="AAPL", name="Apple Inc.", exchange="NMS", asset_type="EQUITY")],
        )
        monkeypatch.setattr(api_routes, "_fetch_tencent_batch_quotes_sync", lambda tickers: {})
        monkeypatch.setattr(
            api_routes,
            "_fetch_single_quote_sync",
            lambda t, force=False: api_routes.QuoteItem(ticker=t, name=t, price=205.5, prev_close=200.0, change=5.5, change_pct=2.75),
        )

        class _FakeChatRouter:
            async def generate_chat(self, *, system_prompt: str, messages: list[dict[str, str]], temperature: float = 0.35):
                from app.llm.router import LLMUsage
                assert "ACTIVE ASSET REPORT CONTEXT" in system_prompt
                assert "USER PAPER PORTFOLIO" in system_prompt
                return "AAPL looks fairly valued with 25% ROE.", LLMUsage(model_used="mock/chat", latency_ms=12)

        monkeypatch.setattr(api_routes, "get_llm_router", lambda: _FakeChatRouter())

        s_resp = await client.get("/api/search?q=Apple")
        assert s_resp.status_code == 200
        assert s_resp.json()[0]["symbol"] == "AAPL"

        q_resp = await client.post("/api/quotes", json={"tickers": ["AAPL"]})
        assert q_resp.status_code == 200
        assert q_resp.json()["AAPL"]["price"] == 205.5

        c_resp = await client.post(
            "/api/chat",
            json={
                "message": "Summarize AAPL for my portfolio",
                "language": "en",
                "active_report": _mock_report("AAPL", "en").model_dump(mode="json"),
                "portfolio_summary": {"cash": 10000, "positions": [{"ticker": "AAPL", "shares": 10, "avg_cost": 180}]},
            },
            headers=headers,
        )
        assert c_resp.status_code == 200
        assert "AAPL" in c_resp.json()["reply"]

        # 7. Settings endpoint requires ADMIN_PASSCODE when configured
        set_denied = await client.post("/api/settings", json={"daily_rate_limit_per_ip": 50})
        assert set_denied.status_code == 403

        set_wrong = await client.post(
            "/api/settings",
            json={"daily_rate_limit_per_ip": 50, "admin_passcode": "wrong-pass"},
        )
        assert set_wrong.status_code == 403

        set_ok = await client.post(
            "/api/settings",
            json={"daily_rate_limit_per_ip": 5, "admin_passcode": "secret-admin"},
        )
        assert set_ok.status_code == 200
        assert set_ok.json()["daily_rate_limit_per_ip"] == 5

    await dispose_db()
