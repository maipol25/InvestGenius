from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, TypedDict

from app.schemas.market import (
    AssetProfile,
    EquityFundamentals,
    EtfFundamentals,
    NewsItem,
    PricePoint,
)
from app.schemas.report import (
    AnalysisReport,
    CompounderCard,
    GuardrailResult,
    TraceEvent,
)
from app.schemas.strategy import StrategyPlaybook


class AgentState(TypedDict, total=False):
    # Inputs
    ticker: str
    language: Literal["en", "zh"]
    strategy: StrategyPlaybook
    interactive_mode: bool
    human_focus: str

    # Planner outputs
    profile: AssetProfile
    search_queries: list[str]

    # Parallel branch outputs
    fundamentals: EquityFundamentals | EtfFundamentals
    price_history: list[PricePoint]
    news_items: list[NewsItem]

    # Strategy & Debate outputs
    base_cards: list[CompounderCard]
    draft_narrative: dict[str, Any]

    # Critic Guardrail loop state
    guardrail_result: GuardrailResult
    retry_count: int

    # Accumulated trace across parallel and sequential nodes
    trace: Annotated[list[TraceEvent], operator.add]

    # Final composed output
    report: AnalysisReport
