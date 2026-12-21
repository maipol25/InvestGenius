from __future__ import annotations

import json

import pytest
from langgraph.checkpoint.memory import MemorySaver

from app.agents.graph import resume_analysis_session, start_analysis_session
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


@pytest.mark.asyncio
async def test_hitl_interrupt_and_checkpoint_resume_does_not_rerun_quant() -> None:
    """Proves interactive_mode pauses after quant/news fan-in and resumes from checkpoint
    without re-executing quant_agent or news_agent."""
    quant_calls = 0
    news_calls = 0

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

    def count_etf(_t: str) -> EtfFundamentals:
        nonlocal quant_calls
        quant_calls += 1
        return etf_fund

    def count_news(_t: str, _q: list[str] | None, _d: int) -> list[NewsItem]:
        nonlocal news_calls
        news_calls += 1
        return news

    captured_prompts: list[str] = []

    async def mock_llm(model: str, messages: list[dict[str, str]], temperature: float) -> tuple[str, int, int]:
        captured_prompts.append(messages[-1]["content"])
        if "Research Planner" in messages[0]["content"]:
            return json.dumps({"search_queries": ["VOO inflows", "S&P 500 valuation", "VOO risks"]}), 20, 10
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
            60,
            40,
        )

    router = LLMRouter(
        settings=Settings(
            openrouter_api_key="test-key",
            llm_primary_model="mock/primary:free",
            llm_fallback_models="",
        ),
        completion_fn=mock_llm,
        enable_openrouter_free_fallback=False,
    )
    nodes = GraphNodes(
        router=router,
        profile_fn=lambda _: profile,
        etf_fn=count_etf,
        history_fn=lambda _t, _p: [PricePoint(date="2026-12-12", close=600.0, ma_200d=580.0)],
        news_fn=count_news,
    )
    cp = MemorySaver()

    # Step 1: Start in interactive_mode -> pauses at hitl_review
    started = await start_analysis_session(
        "VOO",
        language="zh",
        interactive_mode=True,
        router=router,
        nodes=nodes,
        checkpointer=cp,
    )
    assert started["status"] == "interrupted"
    assert started["interrupt_payload"]["ticker"] == "VOO"
    assert len(started["interrupt_payload"]["options"]) == 3
    assert quant_calls == 1
    assert news_calls == 1

    # Step 2: Resume from saved checkpoint with boss's chosen focus
    report = await resume_analysis_session(
        started["thread_id"],
        {"focus_key": "valuation_margin", "custom_note": "关注分批定投节奏"},
        router=router,
        nodes=nodes,
        checkpointer=cp,
    )

    assert report.ticker == "VOO"
    assert report.guardrail.passed is True
    # Crucial check: quant & news were NOT re-executed on resume!
    assert quant_calls == 1
    assert news_calls == 1
    assert any("关注分批定投节奏" in p for p in captured_prompts)
    assert any(t.node == "hitl_review" for t in report.trace)
