from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

from app.schemas.market import (
    AssetType,
    CurrencyAudit,
    EquityFundamentals,
    EtfFundamentals,
    NewsItem,
    PricePoint,
    ValuationThermometer,
)

TrafficLightStatus = Literal["GREEN", "YELLOW", "RED", "NA"]
RiskSeverity = Literal["LOW", "MEDIUM", "HIGH"]


class CompounderCard(BaseModel):
    key: str
    title: str
    value_display: str
    status: TrafficLightStatus
    analogy: str


class DebatePoint(BaseModel):
    title: str
    detail: str


class RiskEvent(BaseModel):
    category: Literal["Regulatory", "Earnings/Guidance", "Competition/Insider", "Macro/Other"]
    severity: RiskSeverity
    headline: str
    summary: str
    source: str
    published_at: str
    url: str


class GuardrailMismatch(BaseModel):
    claimed_value: str
    context: str
    reason: str


class GuardrailResult(BaseModel):
    passed: bool
    checked_numbers_count: int = 0
    matched_numbers_count: int = 0
    mismatches: list[GuardrailMismatch] = Field(default_factory=list)
    invalid_urls: list[str] = Field(default_factory=list)
    retry_count: int = 0
    warning: str | None = None


class TraceEvent(BaseModel):
    node: str
    action: str
    summary: str
    latency_ms: int = 0
    model_used: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0


class AnalysisReport(BaseModel):
    report_id: str | None = None
    ticker: str
    name: str
    asset_type: AssetType
    language: Literal["en", "zh"] = "en"
    strategy_id: str
    generated_at: str

    # Layer 1 — Beginner Decision View
    current_price: float | None = None
    currency: str = "USD"
    valuation_thermometer: ValuationThermometer
    verdict_summary: str
    compounder_cards: list[CompounderCard] = Field(default_factory=list)
    price_history: list[PricePoint] = Field(default_factory=list)
    bull_case: list[DebatePoint] = Field(default_factory=list)
    bear_case: list[DebatePoint] = Field(default_factory=list)
    cross_verification_notes: list[str] = Field(default_factory=list)
    risk_radar: list[RiskEvent] = Field(default_factory=list)

    # Layer 2 — Engineering & Audit View
    currency_audit: CurrencyAudit | None = None
    fundamentals: EquityFundamentals | EtfFundamentals
    news_items: list[NewsItem] = Field(default_factory=list)
    guardrail: GuardrailResult
    trace: list[TraceEvent] = Field(default_factory=list)
    disclaimer: str = "For informational and research purposes only. Not financial advice."
