from __future__ import annotations

import json
import pytest

from app.agents.graph import run_analysis
from app.agents.guardrail import verify_draft_report
from app.agents.nodes import GraphNodes, get_strategy_by_id
from app.config import Settings
from app.llm.router import LLMRouter
from app.schemas.market import (
    AssetProfile,
    CurrencyAudit,
    EquityFundamentals,
    NewsItem,
    PricePoint,
    ThermometerBreakdownItem,
    ValuationThermometer,
)


def _sample_equity_fundamentals() -> EquityFundamentals:
    return EquityFundamentals(
        ticker="NVDA",
        name="NVIDIA Corporation",
        current_price=120.0,
        currency="USD",
        market_cap=2_900_000_000_000.0,
        high_3y=150.0,
        low_3y=40.0,
        price_position_3y_pct=72.7,
        ma_200d=110.0,
        distance_from_200d_ma_pct=9.09,
        trailing_pe=45.0,
        trailing_pe_status="NORMAL",
        forward_pe=28.5,
        price_to_sales=20.1,
        roe_pct=65.4,
        free_cash_flow=60_000_000_000.0,
        fcf_yield_pct=2.07,
        revenue_growth_yoy_pct=94.0,
        net_income_growth_yoy_pct=102.0,
        debt_to_equity=0.18,
        total_cash=35_000_000_000.0,
        total_debt=10_000_000_000.0,
        cash_to_debt=3.5,
        dividend_yield_pct=0.03,
        analyst_target_mean=165.0,
        analyst_upside_pct=37.5,
        currency_audit=CurrencyAudit(
            trading_currency="USD",
            reporting_currency="USD",
            fx_rate_applied=1.0,
            normalized=False,
        ),
        valuation_thermometer=ValuationThermometer(
            score=52.3,
            zone="FAIR",
            asset_type="EQUITY",
            breakdown=[
                ThermometerBreakdownItem(
                    component="3Y Price Position",
                    weight_original=0.35,
                    weight_effective=0.35,
                    sub_score=72.7,
                    detail="72.7%",
                )
            ],
        ),
    )


def _sample_news() -> list[NewsItem]:
    return [
        NewsItem(
            title="NVIDIA unveils next-gen AI architecture",
            source="Reuters",
            published_at="2026-12-10T10:00:00Z",
            url="https://reuters.example.com/nvda-ai-2026",
            snippet="Revenue jumped 94% YoY with strong datacenter demand.",
            provider="yfinance",
        )
    ]


def test_guardrail_passes_grounded_numbers_and_rounding_tolerance() -> None:
    fundamentals = _sample_equity_fundamentals()
    news = _sample_news()
    strategy = get_strategy_by_id("steady_compounder")

    draft = {
        "verdict_summary": (
            "Trading at $120.00 with a Valuation Thermometer of 52.3/100, "
            "NVDA posts 65.4% ROE and $60.0B in free cash flow."
        ),
        "card_analogies": {
            "profitability_roe": "ROE of 65.4% easily clears the 15% strategy hurdle.",
            "real_cash_fcf": "Generates $60B cash (2.1% FCF yield).",  # 2.07% rounded to 2.1% within tolerance
        },
        "bull_case": [
            {"title": "Strong growth", "detail": "Revenue grew 94% YoY with Forward PE of 28.5x."},
        ],
        "bear_case": [
            {"title": "Elevated 3Y position", "detail": "Sits at 72.7% of its 3-year range, far above S&P 500 averages."},
        ],
        "cross_verification_notes": ["News demand aligns with 94% revenue expansion and 0.18 D/E."],
        "risk_radar": [
            {
                "category": "Competition/Insider",
                "severity": "MEDIUM",
                "headline": "AI chip cycle watch",
                "summary": "Datacenter demand pushed revenue up 94%.",
                "source": "Reuters",
                "published_at": "2026-12-10T10:00:00Z",
                "url": "https://reuters.example.com/nvda-ai-2026",
            }
        ],
    }

    result = verify_draft_report(
        draft_narrative=draft,
        fundamentals=fundamentals,
        news_items=news,
        strategy=strategy,
    )
    assert result.passed is True
    assert result.checked_numbers_count >= 8
    assert result.matched_numbers_count == result.checked_numbers_count
    assert result.mismatches == []
    assert result.invalid_urls == []


def test_guardrail_catches_hallucinated_number_and_fake_url() -> None:
    fundamentals = _sample_equity_fundamentals()
    news = _sample_news()

    draft = {
        "verdict_summary": "NVDA trades at $999.99 with an invented ROE of 88.8%.",
        "card_analogies": {},
        "bull_case": [{"title": "Fake multiple", "detail": "Forward PE is only 9.5x."}],
        "bear_case": [],
        "cross_verification_notes": [],
        "risk_radar": [
            {
                "category": "Regulatory",
                "severity": "HIGH",
                "headline": "Invented fine",
                "summary": "Faced a $5.5B fine.",
                "source": "FakeNews",
                "published_at": "2026-12-11T00:00:00Z",
                "url": "https://hallucinated.invalid/article",
            }
        ],
    }

    result = verify_draft_report(
        draft_narrative=draft,
        fundamentals=fundamentals,
        news_items=news,
        retry_count=2,
    )
    assert result.passed is False
    claimed_values = {m.claimed_value for m in result.mismatches}
    assert "$999.99" in claimed_values
    assert "88.8%" in claimed_values
    assert "9.5x" in claimed_values
    assert result.invalid_urls == ["https://hallucinated.invalid/article"]
    assert result.warning is not None


@pytest.mark.asyncio
async def test_hallucinated_draft_triggers_critic_retry_and_self_correction() -> None:
    """Proves injecting a fake number into the draft report triggers critic_guardrail_node
    failure and routes back to strategy_and_debate_node for self-correction.
    """
    fundamentals = _sample_equity_fundamentals()
    news = _sample_news()
    profile = AssetProfile(
        ticker="NVDA",
        normalized_ticker="NVDA",
        name="NVIDIA Corporation",
        asset_type="EQUITY",
        currency="USD",
        financial_currency="USD",
    )

    call_log: list[str] = []
    debate_calls = 0

    async def fake_completion(model: str, messages: list[dict[str, str]], temperature: float) -> tuple[str, int, int]:
        nonlocal debate_calls
        sys_msg = messages[0]["content"]
        user_msg = messages[-1]["content"]

        if "Research Planner" in sys_msg:
            call_log.append("planner")
            return json.dumps({"search_queries": ["NVDA earnings", "NVDA risks", "NVDA AI"]}), 50, 20

        debate_calls += 1
        call_log.append(f"debate_{debate_calls}")

        if debate_calls == 1:
            # First draft intentionally hallucinates price ($777.00) and ROE (99.9%)
            payload = {
                "verdict_summary": "NVDA trades at $777.00 with ROE of 99.9%.",
                "card_analogies": {"profitability_roe": "Very profitable at 99.9%."},
                "bull_case": [{"title": "Growth", "detail": "Revenue grew 94%."}],
                "bear_case": [{"title": "Valuation", "detail": "Thermometer at 52.3/100."}],
                "cross_verification_notes": ["Matches demand."],
                "risk_radar": [],
            }
            return json.dumps(payload), 120, 80

        # Second draft must receive SELF_CORRECTION_FEEDBACK with the exact mismatches
        assert "SELF_CORRECTION_FEEDBACK" in user_msg
        assert "$777.00" in user_msg or "99.9%" in user_msg

        corrected = {
            "verdict_summary": "NVDA trades at $120.00 with a 52.3/100 Valuation Thermometer and 65.4% ROE.",
            "card_analogies": {"profitability_roe": "Strong 65.4% ROE."},
            "bull_case": [{"title": "Growth", "detail": "Revenue grew 94% YoY."}],
            "bear_case": [{"title": "Price Position", "detail": "Price sits at 72.7% of 3Y range."}],
            "cross_verification_notes": ["News demand aligns with 94% revenue growth."],
            "risk_radar": [
                {
                    "category": "Competition/Insider",
                    "severity": "MEDIUM",
                    "headline": "AI launch",
                    "summary": "Strong datacenter demand lifted revenue 94%.",
                    "source": "Reuters",
                    "published_at": "2026-12-10T10:00:00Z",
                    "url": "https://reuters.example.com/nvda-ai-2026",
                }
            ],
        }
        return json.dumps(corrected), 140, 90

    settings = Settings(
        openrouter_api_key="test-key",
        llm_primary_model="mock/model-a:free",
        llm_fallback_models="",
    )
    router = LLMRouter(settings=settings, completion_fn=fake_completion, enable_openrouter_free_fallback=False)
    nodes = GraphNodes(
        router=router,
        profile_fn=lambda _: profile,
        equity_fn=lambda _t, _pe: fundamentals,
        history_fn=lambda _t, _p: [PricePoint(date="2026-12-12", close=120.0, ma_200d=110.0)],
        news_fn=lambda _t, _q, _d: news,
    )

    report = await run_analysis("NVDA", router=router, nodes=nodes)

    assert debate_calls == 2
    assert call_log == ["planner", "debate_1", "debate_2"]
    assert report.guardrail.passed is True
    assert report.guardrail.retry_count == 1
    assert report.guardrail.mismatches == []
    assert "$120.00" in report.verdict_summary
    assert report.disclaimer == "For informational and research purposes only. Not financial advice."
