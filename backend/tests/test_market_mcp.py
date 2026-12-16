from __future__ import annotations

import pytest

from mcp_servers.market_data_mcp.calculators import (
    classify_trailing_pe,
    compute_cagr_and_max_drawdown,
    compute_equity_thermometer,
    compute_etf_thermometer,
    normalize_ticker,
)
from mcp_servers.market_data_mcp.fx_normalizer import (
    build_currency_audit,
    convert_to_trading_currency,
)
from mcp_servers.market_data_mcp.server import (
    _detect_asset_type,
    _extract_dividend_yield_pct,
    _extract_expense_ratio_pct,
)


def test_normalize_ticker_formats():
    assert normalize_ticker("nvda") == "NVDA"
    assert normalize_ticker("  aapl ") == "AAPL"
    assert normalize_ticker("0700") == "0700.HK"
    assert normalize_ticker("700") == "0700.HK"
    assert normalize_ticker("700.hk") == "0700.HK"
    assert normalize_ticker("9988.HK") == "9988.HK"

    with pytest.raises(ValueError):
        normalize_ticker("   ")


def test_asset_type_auto_routing():
    assert _detect_asset_type({"quoteType": "EQUITY"}) == "EQUITY"
    assert _detect_asset_type({"quoteType": "ETF"}) == "ETF"
    assert _detect_asset_type({"quoteType": "MUTUALFUND"}) == "ETF"
    assert _detect_asset_type({}) == "EQUITY"


def test_fx_normalizer_hkd_cny_mismatch():
    # Mock FX fetcher: 1 CNY = 1.09 HKD
    audit = build_currency_audit(
        trading_currency="HKD",
        reporting_currency="CNY",
        fx_fetcher=lambda src, dst: 1.09 if (src == "CNY" and dst == "HKD") else None,
    )
    assert audit.normalized is True
    assert audit.trading_currency == "HKD"
    assert audit.reporting_currency == "CNY"
    assert audit.fx_rate_applied == 1.09
    assert convert_to_trading_currency(100_000.0, audit) == 109_000.0
    assert convert_to_trading_currency(None, audit) is None


def test_fx_normalizer_same_currency():
    audit = build_currency_audit(trading_currency="USD", reporting_currency="USD")
    assert audit.normalized is False
    assert audit.fx_rate_applied == 1.0
    assert convert_to_trading_currency(500.0, audit) == 500.0


def test_negative_and_distorted_trailing_pe_safeguard():
    # TTWO-style negative or missing trailing PE
    status, note = classify_trailing_pe(trailing_pe=-42.5, forward_pe=29.0)
    assert status == "NEGATIVE_OR_DISTORTED"
    assert note is not None and "Forward PE" in note

    status_high, note_high = classify_trailing_pe(trailing_pe=320.0, forward_pe=35.0)
    assert status_high == "NEGATIVE_OR_DISTORTED"
    assert note_high is not None

    status_missing, note_missing = classify_trailing_pe(trailing_pe=None, forward_pe=28.0)
    assert status_missing == "MISSING"
    assert note_missing is not None

    status_ok, note_ok = classify_trailing_pe(trailing_pe=24.5, forward_pe=21.0)
    assert status_ok == "NORMAL"
    assert note_ok is None


def test_equity_thermometer_weight_renormalization_and_zones():
    # Hot stock near 3Y peak, high PE, above analyst target, low yield
    hot = compute_equity_thermometer(
        current_price=195.0,
        low_3y=50.0,
        high_3y=200.0,
        forward_pe=45.0,
        trailing_pe=60.0,
        trailing_pe_status="NORMAL",
        analyst_target_mean=180.0,
        fcf_yield_pct=0.8,
        dividend_yield_pct=0.0,
        max_fair_pe=28.0,
    )
    assert hot.zone == "HOT"
    assert hot.score > 65.0
    assert hot.missing_components == []
    assert abs(sum(item.weight_effective for item in hot.breakdown) - 1.0) < 1e-3

    # Cool stock with missing analyst target (verifies weight re-normalization)
    cool = compute_equity_thermometer(
        current_price=60.0,
        low_3y=50.0,
        high_3y=150.0,
        forward_pe=12.0,
        trailing_pe=None,
        trailing_pe_status="MISSING",
        analyst_target_mean=None,
        fcf_yield_pct=5.5,
        dividend_yield_pct=2.0,
        max_fair_pe=28.0,
    )
    assert cool.zone == "COOL"
    assert cool.score <= 35.0
    assert "Analyst Target Consensus" in cool.missing_components
    assert abs(sum(item.weight_effective for item in cool.breakdown) - 1.0) < 1e-3


def test_etf_thermometer_and_cagr_drawdown():
    etf_t = compute_etf_thermometer(
        current_price=550.0,
        low_3y=350.0,
        high_3y=555.0,
        ma_200d=500.0,
    )
    assert etf_t.asset_type == "ETF"
    assert etf_t.zone == "HOT"
    assert etf_t.score > 70.0

    # 3-year series: 100 -> 150 -> 120 (20% drawdown) -> 133.1 (~10% CAGR over 3 years)
    cagr, max_dd = compute_cagr_and_max_drawdown([100.0, 150.0, 120.0, 133.1], years=3.0)
    assert cagr == pytest.approx(10.0, abs=0.1)
    assert max_dd == pytest.approx(20.0, abs=0.1)


def test_expense_ratio_and_dividend_yield_extractors():
    # yfinance netExpenseRatio already in percent (0.03 = 0.03%)
    assert _extract_expense_ratio_pct({"netExpenseRatio": 0.03}) == 0.03
    # legacy decimal annualReportExpenseRatio (0.0015 = 0.15%)
    assert _extract_expense_ratio_pct({"annualReportExpenseRatio": 0.0015}) == 0.15
    # dividendRate / price is unambiguous
    assert _extract_dividend_yield_pct({"dividendRate": 2.0}, current_price=100.0) == 2.0
    assert _extract_dividend_yield_pct({"trailingAnnualDividendYield": 0.0135}, current_price=100.0) == 1.35


def test_2d_anti_value_trap_and_missing_data_confidence_cap() -> None:
    from app.schemas.market import ValuationThermometer
    from mcp_servers.market_data_mcp.calculators import enrich_equity_2d_score

    # Case 1: Cheap stock (heat 13.3 -> safety 86.7) with 3 of 4 core metrics missing (like 6862.HK)
    cheap_th = ValuationThermometer(score=13.3, zone="COOL", asset_type="EQUITY")
    capped_missing = enrich_equity_2d_score(
        cheap_th,
        roe_pct=None,
        free_cash_flow=3.9e9,
        fcf_yield_pct=6.98,
        revenue_growth_yoy_pct=None,
        net_income_growth_yoy_pct=None,
        debt_to_equity=None,
        cash_to_debt=None,
    )
    assert capped_missing.data_completeness_pct == 25
    assert capped_missing.confidence_level == "LOW"
    assert capped_missing.composite_score is not None and capped_missing.composite_score <= 55.0
    assert capped_missing.value_trap_warning is not None

    # Case 2: Cheap stock with full data but terrible fundamentals -> Value Trap cap (<= 59)
    value_trap = enrich_equity_2d_score(
        cheap_th,
        roe_pct=2.0,
        free_cash_flow=-5e8,
        fcf_yield_pct=-3.0,
        revenue_growth_yoy_pct=-12.0,
        net_income_growth_yoy_pct=-25.0,
        debt_to_equity=3.2,
        cash_to_debt=0.15,
    )
    assert value_trap.data_completeness_pct == 100
    assert value_trap.quality_score is not None and value_trap.quality_score < 50.0
    assert value_trap.composite_score is not None and value_trap.composite_score <= 59.0
    assert value_trap.value_trap_warning is not None

    # Case 3: High-quality compounder at fair price -> strong uncapped composite score
    fair_th = ValuationThermometer(score=45.0, zone="FAIR", asset_type="EQUITY")
    compounder = enrich_equity_2d_score(
        fair_th,
        roe_pct=32.0,
        free_cash_flow=80e9,
        fcf_yield_pct=4.5,
        revenue_growth_yoy_pct=15.0,
        net_income_growth_yoy_pct=18.0,
        debt_to_equity=0.4,
        cash_to_debt=1.8,
    )
    assert compounder.data_completeness_pct == 100
    assert compounder.value_trap_warning is None
    assert compounder.composite_score is not None and compounder.composite_score >= 70.0

