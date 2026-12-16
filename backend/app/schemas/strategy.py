from __future__ import annotations

from pydantic import BaseModel, Field


class LocalizedText(BaseModel):
    en: str
    zh: str


class QuantRules(BaseModel):
    max_valuation_temp: int = Field(default=65, ge=0, le=100)
    min_roe_pct: float = Field(default=15.0)
    require_positive_fcf: bool = Field(default=True)
    min_revenue_growth_pct: float = Field(default=5.0)
    max_debt_to_equity: float = Field(default=1.5, ge=0.0)
    max_fair_pe: float = Field(default=28.0, gt=0.0)


class StrategyPlaybook(BaseModel):
    strategy_id: str
    name: LocalizedText
    description: LocalizedText
    quant_rules: QuantRules = Field(default_factory=QuantRules)
    qualitative_checks: list[str] = Field(default_factory=list)
    custom_focus: str = ""
