from __future__ import annotations

import asyncio
import json
import time
import httpx
import pytest
from openai import RateLimitError
from pydantic import BaseModel

from app.agents.graph import run_analysis
from app.agents.nodes import GraphNodes
from app.config import Settings
from app.llm.router import LLMRouter
from app.schemas.market import (
    AssetProfile,
    EtfFundamentals,
    NewsItem,
    PricePoint,
    TopHolding,
    ValuationThermometer,
)


class _SimpleOutput(BaseModel):
    answer: str
    score: int


@pytest.mark.asyncio
async def test_router_retries_429_and_falls_back_to_backup_model() -> None:
    calls: list[str] = []

    async def flaky_completion(model: str, messages: list[dict[str, str]], temperature: float) -> tuple[str, int, int]:
        calls.append(model)
        if model == "mock/primary:free":
            req = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
            resp = httpx.Response(429, request=req)
            raise RateLimitError("Rate limit exceeded", response=resp, body=None)
        return json.dumps({"answer": "ok", "score": 42}), 25, 10

    settings = Settings(
        openrouter_api_key="test-key",
        llm_primary_model="mock/primary:free",
        llm_fallback_models="mock/backup:free",
        llm_max_concurrency=2,
    )
    router = LLMRouter(
        settings=settings,
        completion_fn=flaky_completion,
        max_retries_per_model=2,
        base_backoff_seconds=0.01,
        enable_openrouter_free_fallback=False,
    )

    res = await router.generate_structured(
        system_prompt="Return answer and score.",
        user_prompt="Test",
        response_model=_SimpleOutput,
    )
    assert res.data.answer == "ok"
    assert res.data.score == 42
    assert res.usage.model_used == "mock/backup:free"
    assert calls == ["mock/primary:free", "mock/primary:free", "mock/backup:free"]


@pytest.mark.asyncio
async def test_router_repairs_malformed_json_in_one_shot() -> None:
    attempt = 0

    async def broken_then_fixed(model: str, messages: list[dict[str, str]], temperature: float) -> tuple[str, int, int]:
        nonlocal attempt
        attempt += 1
        if attempt == 1:
            return '{"answer": "missing_score_field"}', 20, 5
        assert "failed schema validation" in messages[-1]["content"]
        return '```json\n{"answer": "repaired", "score": 99}\n```', 30, 12

    settings = Settings(
        openrouter_api_key="test-key",
        llm_primary_model="mock/primary:free",
        llm_fallback_models="",
    )
    router = LLMRouter(
        settings=settings,
        completion_fn=broken_then_fixed,
        enable_openrouter_free_fallback=False,
    )
    res = await router.generate_structured(
        system_prompt="Return JSON.",
        user_prompt="Hi",
        response_model=_SimpleOutput,
    )
    assert attempt == 2
    assert res.data.answer == "repaired"
    assert res.data.score == 99
    assert res.usage.prompt_tokens == 50
    assert res.usage.completion_tokens == 17


@pytest.mark.asyncio
async def test_router_concurrency_semaphore_caps_parallel_calls() -> None:
    active = 0
    peak_active = 0

    async def slow_completion(model: str, messages: list[dict[str, str]], temperature: float) -> tuple[str, int, int]:
        nonlocal active, peak_active
        active += 1
        peak_active = max(peak_active, active)
        await asyncio.sleep(0.05)
        active -= 1
        return '{"answer": "ok", "score": 1}', 10, 5

    settings = Settings(
        openrouter_api_key="test-key",
        llm_primary_model="mock/primary:free",
        llm_fallback_models="",
        llm_max_concurrency=2,
    )
    router = LLMRouter(settings=settings, completion_fn=slow_completion, enable_openrouter_free_fallback=False)

    await asyncio.gather(
        *[
            router.generate_structured(system_prompt="s", user_prompt="u", response_model=_SimpleOutput)
            for _ in range(5)
        ]
    )
    assert peak_active <= 2


@pytest.mark.asyncio
async def test_graph_runs_quant_and_news_in_parallel_for_etf() -> None:
    profile = AssetProfile(
        ticker="VOO",
        normalized_ticker="VOO",
        name="Vanguard S&P 500 ETF",
        asset_type="ETF",
        currency="USD",
    )
    etf_fund = EtfFundamentals(
        ticker="VOO",
        name="Vanguard S&P 500 ETF",
        current_price=600.0,
        currency="USD",
        high_3y=650.0,
        low_3y=400.0,
        price_position_3y_pct=80.0,
        ma_200d=580.0,
        distance_from_200d_ma_pct=3.45,
        drawdown_from_3y_high_pct=7.69,
        expense_ratio_pct=0.03,
        dividend_yield_pct=1.25,
        cagr_3y_pct=14.5,
        max_drawdown_3y_pct=18.2,
        top_holdings=[TopHolding(symbol="AAPL", name="Apple", weight_pct=7.5)],
        top_10_weight_pct=34.0,
        valuation_thermometer=ValuationThermometer(score=61.0, zone="FAIR", asset_type="ETF"),
    )
    news = [
        NewsItem(
            title="S&P 500 ETF inflows hit record",
            source="Bloomberg",
            published_at="2026-12-14T12:00:00Z",
            url="https://bloomberg.example.com/voo-inflows",
            snippet="Passive investors continue buying low-fee index funds.",
            provider="ddg",
        )
    ]

    def slow_etf(_t: str) -> EtfFundamentals:
        time.sleep(0.15)
        return etf_fund

    def slow_news(_t: str, _q: list[str] | None, _d: int) -> list[NewsItem]:
        time.sleep(0.15)
        return news

    async def mock_llm(model: str, messages: list[dict[str, str]], temperature: float) -> tuple[str, int, int]:
        if "Research Planner" in messages[0]["content"]:
            return json.dumps({"search_queries": ["VOO inflows", "S&P 500 valuation", "VOO risks"]}), 30, 15
        return (
            json.dumps(
                {
                    "verdict_summary": "VOO sits at 61.0/100 (FAIR) with a tiny 0.03% fee.",
                    "card_analogies": {"fee_efficiency": "Only 0.03% annual fee keeps compounding intact."},
                    "bull_case": [{"title": "Low fee", "detail": "0.03% expense ratio with 14.5% 3Y CAGR."}],
                    "bear_case": [{"title": "Near highs", "detail": "80.0% of 3-year price range."}],
                    "cross_verification_notes": ["Strong inflows match 14.5% 3Y CAGR."],
                    "risk_radar": [
                        {
                            "category": "Macro/Other",
                            "severity": "LOW",
                            "headline": "Record passive inflows",
                            "summary": "Continued inflows into S&P 500 trackers.",
                            "source": "Bloomberg",
                            "published_at": "2026-12-14T12:00:00Z",
                            "url": "https://bloomberg.example.com/voo-inflows",
                        }
                    ],
                }
            ),
            80,
            60,
        )

    settings = Settings(
        openrouter_api_key="test-key",
        llm_primary_model="mock/primary:free",
        llm_fallback_models="",
    )
    router = LLMRouter(settings=settings, completion_fn=mock_llm, enable_openrouter_free_fallback=False)
    nodes = GraphNodes(
        router=router,
        profile_fn=lambda _: profile,
        etf_fn=slow_etf,
        history_fn=lambda _t, _p: [PricePoint(date="2026-12-12", close=600.0, ma_200d=580.0)],
        news_fn=slow_news,
    )

    events: list[str] = []
    t0 = time.perf_counter()
    report = await run_analysis("VOO", router=router, nodes=nodes, event_callback=lambda e, _p: events.append(e))
    elapsed = time.perf_counter() - t0

    # Parallel execution should complete well under the 0.30s sequential sum
    assert elapsed < 0.28
    assert report.asset_type == "ETF"
    assert report.currency_audit is None
    assert report.guardrail.passed is True
    assert len(report.compounder_cards) == 4
    assert report.compounder_cards[1].key == "fee_efficiency"
    assert report.compounder_cards[1].status == "GREEN"
    assert "guardrail_check" in events
