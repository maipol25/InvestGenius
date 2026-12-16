from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

AssetType = Literal["EQUITY", "ETF"]
ThermometerZone = Literal["COOL", "FAIR", "HOT"]
TrailingPeStatus = Literal["NORMAL", "NEGATIVE_OR_DISTORTED", "MISSING"]


class CurrencyAudit(BaseModel):
    trading_currency: str
    reporting_currency: str
    fx_rate_applied: float = 1.0
    normalized: bool = False
    note: str = ""


class ThermometerBreakdownItem(BaseModel):
    component: str
    weight_original: float
    weight_effective: float
    sub_score: float | None = None
    detail: str


QuadrantCode = Literal[
    "GOLDEN_ZONE",
    "QUALITY_EXPENSIVE",
    "VALUE_CASH_COW",
    "VALUE_TRAP",
    "LOW_CONFIDENCE",
    "BALANCED",
]


class ValuationThermometer(BaseModel):
    score: float = Field(..., ge=0.0, le=100.0)
    zone: ThermometerZone
    asset_type: AssetType
    breakdown: list[ThermometerBreakdownItem] = Field(default_factory=list)
    missing_components: list[str] = Field(default_factory=list)
    # 2D Anti-Value-Trap Scoring (higher = stronger / safer)
    valuation_safety_score: float | None = Field(default=None, ge=0.0, le=100.0)
    quality_score: float | None = Field(default=None, ge=0.0, le=100.0)
    composite_score: float | None = Field(default=None, ge=0.0, le=100.0)
    data_completeness_pct: int = Field(default=0, ge=0, le=100)
    confidence_level: Literal["HIGH", "MEDIUM", "LOW"] = "LOW"
    quadrant: QuadrantCode = "BALANCED"
    value_trap_warning: str | None = None


class AssetProfile(BaseModel):
    ticker: str
    normalized_ticker: str
    name: str
    asset_type: AssetType
    exchange: str | None = None
    sector: str | None = None
    industry: str | None = None
    currency: str = "USD"
    financial_currency: str | None = None
    summary_note: str | None = None


class EquityFundamentals(BaseModel):
    ticker: str
    name: str
    asset_type: Literal["EQUITY"] = "EQUITY"
    current_price: float | None = None
    currency: str = "USD"
    market_cap: float | None = None

    # 3-Year Price Context
    high_3y: float | None = None
    low_3y: float | None = None
    price_position_3y_pct: float | None = None
    ma_200d: float | None = None
    distance_from_200d_ma_pct: float | None = None

    # Valuation Multiples & Negative PE Safeguard
    trailing_pe: float | None = None
    trailing_pe_status: TrailingPeStatus = "MISSING"
    trailing_pe_note: str | None = None
    forward_pe: float | None = None
    price_to_sales: float | None = None

    # Profitability, Cash Flow & Growth
    roe_pct: float | None = None
    free_cash_flow: float | None = None
    fcf_yield_pct: float | None = None
    revenue_growth_yoy_pct: float | None = None
    net_income_growth_yoy_pct: float | None = None

    # Balance Sheet Fortress
    debt_to_equity: float | None = None
    total_cash: float | None = None
    total_debt: float | None = None
    cash_to_debt: float | None = None

    # Shareholder Yield & Consensus
    dividend_yield_pct: float | None = None
    analyst_target_mean: float | None = None
    analyst_upside_pct: float | None = None

    # Audit & Deterministic Thermometer
    currency_audit: CurrencyAudit
    valuation_thermometer: ValuationThermometer
    missing_fields: dict[str, str] = Field(default_factory=dict)


class TopHolding(BaseModel):
    symbol: str
    name: str
    weight_pct: float | None = None


class EtfFundamentals(BaseModel):
    ticker: str
    name: str
    asset_type: Literal["ETF"] = "ETF"
    current_price: float | None = None
    currency: str = "USD"

    # 3-Year Price Context
    high_3y: float | None = None
    low_3y: float | None = None
    price_position_3y_pct: float | None = None
    ma_200d: float | None = None
    distance_from_200d_ma_pct: float | None = None
    drawdown_from_3y_high_pct: float | None = None

    # ETF-Specific Metrics
    expense_ratio_pct: float | None = None
    dividend_yield_pct: float | None = None
    cagr_3y_pct: float | None = None
    max_drawdown_3y_pct: float | None = None
    top_holdings: list[TopHolding] = Field(default_factory=list)
    top_10_weight_pct: float | None = None
    concentration_note: str | None = None

    # Deterministic Thermometer
    valuation_thermometer: ValuationThermometer
    missing_fields: dict[str, str] = Field(default_factory=dict)


class PricePoint(BaseModel):
    date: str
    close: float
    ma_200d: float | None = None


class NewsItem(BaseModel):
    title: str
    source: str
    published_at: str
    url: str
    snippet: str = ""
    provider: str = "unknown"
