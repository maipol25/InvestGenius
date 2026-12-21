from __future__ import annotations

import asyncio
import inspect
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt
from pydantic import BaseModel, Field

from app.agents.guardrail import verify_draft_report
from app.agents.state import AgentState
from app.db.database import is_db_configured
from app.llm.router import LLMRouter, LLMRouterError
from app.rag import format_rag_context, hybrid_search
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
    DebatePoint,
    GuardrailResult,
    RiskEvent,
    TraceEvent,
    TrafficLightStatus,
)
from app.schemas.strategy import StrategyPlaybook
from mcp_servers.market_data_mcp.server import (
    fetch_asset_profile,
    fetch_equity_fundamentals,
    fetch_etf_fundamentals,
    fetch_price_history,
)
from mcp_servers.news_intel_mcp.server import fetch_recent_news_items

logger = logging.getLogger(__name__)

_PRESETS_PATH = Path(__file__).resolve().parents[1] / "strategies" / "presets.json"


def load_strategy_presets() -> list[StrategyPlaybook]:
    raw = json.loads(_PRESETS_PATH.read_text(encoding="utf-8"))
    return [StrategyPlaybook.model_validate(item) for item in raw]


def get_strategy_by_id(strategy_id: str = "steady_compounder") -> StrategyPlaybook:
    presets = load_strategy_presets()
    for preset in presets:
        if preset.strategy_id == strategy_id:
            return preset
    return presets[0]


# ==============================================================================
# Internal LLM Structured Output Schemas
# ==============================================================================


class PlannerOutput(BaseModel):
    search_queries: list[str] = Field(
        ...,
        min_length=1,
        max_length=5,
        description="3 targeted 90-day risk & catalyst search queries tailored to this ticker.",
    )


class StrategyDebateOutput(BaseModel):
    verdict_summary: str = Field(
        ...,
        description="2 plain-language sentences summarizing valuation heat and long-term quality.",
    )
    card_analogies: dict[str, str] = Field(
        default_factory=dict,
        description="1-line everyday analogy per card key explaining what the metric means for a beginner.",
    )
    bull_case: list[DebatePoint] = Field(
        ...,
        min_length=1,
        max_length=4,
        description="3 concise long-term bullish thesis points.",
    )
    bear_case: list[DebatePoint] = Field(
        ...,
        min_length=1,
        max_length=4,
        description="3 concise downside / risk points ('How you could lose money').",
    )
    cross_verification_notes: list[str] = Field(
        default_factory=list,
        description="1-3 notes cross-checking news hype against deterministic financial reality.",
    )
    risk_radar: list[RiskEvent] = Field(
        default_factory=list,
        description="Up to 5 categorized 90-day risk/catalyst events citing exact URLs from RAW_NEWS_ITEMS.",
    )


# ==============================================================================
# Helpers: SSE Callback & Deterministic Strategy Evaluator (Step A)
# ==============================================================================


async def _emit(config: RunnableConfig | None, event: str, payload: dict[str, Any]) -> None:
    if not config:
        return
    cb = (config.get("configurable") or {}).get("event_callback")
    if cb is None:
        return
    try:
        res = cb(event, payload)
        if inspect.isawaitable(res):
            await res
    except Exception as exc:  # pragma: no cover - defensive
        logger.debug("event_callback failed for %s: %s", event, exc)


def _format_large_currency(val: float | None, currency: str) -> str:
    if val is None:
        return "N/A"
    sign = "-" if val < 0 else ""
    av = abs(val)
    if av >= 1e12:
        return f"{sign}{currency} {av / 1e12:.2f}T"
    if av >= 1e9:
        return f"{sign}{currency} {av / 1e9:.2f}B"
    if av >= 1e6:
        return f"{sign}{currency} {av / 1e6:.1f}M"
    return f"{sign}{currency} {av:,.0f}"


def evaluate_strategy_cards(
    fundamentals: EquityFundamentals | EtfFundamentals,
    strategy: StrategyPlaybook,
    language: Literal["en", "zh"] = "en",
) -> list[CompounderCard]:
    """Step A (Pure Python): Deterministic traffic-light evaluation against StrategyPlaybook."""
    is_zh = language == "zh"

    if isinstance(fundamentals, EtfFundamentals):
        # 1. 3Y Price Position
        pos = fundamentals.price_position_3y_pct
        if pos is None:
            pos_status: TrafficLightStatus = "NA"
            pos_val = "N/A"
        elif pos <= 40.0:
            pos_status = "GREEN"
            pos_val = f"{pos:.1f}%"
        elif pos <= 75.0:
            pos_status = "YELLOW"
            pos_val = f"{pos:.1f}%"
        else:
            pos_status = "RED"
            pos_val = f"{pos:.1f}%"

        # 2. Fee Efficiency (Expense Ratio)
        er = fundamentals.expense_ratio_pct
        if er is None:
            er_status: TrafficLightStatus = "NA"
            er_val = "N/A"
        elif er <= 0.15:
            er_status = "GREEN"
            er_val = f"{er:.2f}%"
        elif er <= 0.40:
            er_status = "YELLOW"
            er_val = f"{er:.2f}%"
        else:
            er_status = "RED"
            er_val = f"{er:.2f}%"

        # 3. 3Y Compound Return & Max Drawdown
        cagr = fundamentals.cagr_3y_pct
        mdd = fundamentals.max_drawdown_3y_pct
        if cagr is None and mdd is None:
            ret_status: TrafficLightStatus = "NA"
            ret_val = "N/A"
        else:
            c_str = f"{cagr:+.1f}%" if cagr is not None else "N/A"
            d_str = f"-{mdd:.1f}%" if mdd is not None else "N/A"
            ret_val = f"{c_str} / {d_str}"
            if cagr is not None and cagr >= 8.0 and (mdd is None or mdd <= 25.0):
                ret_status = "GREEN"
            elif cagr is not None and cagr >= 0.0:
                ret_status = "YELLOW"
            else:
                ret_status = "RED"

        # 4. Dividend & Diversification
        div = fundamentals.dividend_yield_pct
        top10 = fundamentals.top_10_weight_pct
        if div is None and top10 is None:
            div_status: TrafficLightStatus = "NA"
            div_val = "N/A"
        else:
            div_part = f"{div:.2f}%" if div is not None else "N/A"
            top_part = f"Top10 {top10:.1f}%" if top10 is not None else "Holdings N/A"
            div_val = f"{div_part} · {top_part}"
            if top10 is not None:
                if top10 <= 35.0:
                    div_status = "GREEN"
                elif top10 <= 55.0:
                    div_status = "YELLOW"
                else:
                    div_status = "RED"
            else:
                div_status = "YELLOW"

        return [
            CompounderCard(
                key="price_position_3y",
                title="3年价格分位" if is_zh else "3Y Price Position",
                value_display=pos_val,
                status=pos_status,
                analogy="位置越低，追高风险越小。" if is_zh else "Lower percentile means further from 3-year peaks.",
            ),
            CompounderCard(
                key="fee_efficiency",
                title="费率效率" if is_zh else "Fee Efficiency",
                value_display=er_val,
                status=er_status,
                analogy="费率越低，长期复利损耗越小。" if is_zh else "Lower annual fee keeps more compounding in your pocket.",
            ),
            CompounderCard(
                key="compound_return_drawdown",
                title="3年年化与最大回撤" if is_zh else "3Y CAGR & Max Drawdown",
                value_display=ret_val,
                status=ret_status,
                analogy="衡量过去3年的真实复利回报与最深跌幅。" if is_zh else "Shows 3-year annualized growth alongside worst historical drop.",
            ),
            CompounderCard(
                key="dividend_diversification",
                title="股息与持仓分散度" if is_zh else "Dividend & Diversification",
                value_display=div_val,
                status=div_status,
                analogy="前十大持仓占比越适中，单只股票波动影响越小。" if is_zh else "Balanced top-10 concentration reduces single-stock shock.",
            ),
        ]

    # EQUITY Mode
    rules = strategy.quant_rules

    # 1. Profitability (ROE)
    roe = fundamentals.roe_pct
    if roe is None:
        roe_status: TrafficLightStatus = "NA"
        roe_val = "N/A"
    elif roe >= rules.min_roe_pct:
        roe_status = "GREEN"
        roe_val = f"{roe:.1f}%"
    elif roe > 0 and roe >= rules.min_roe_pct * 0.6:
        roe_status = "YELLOW"
        roe_val = f"{roe:.1f}%"
    else:
        roe_status = "RED"
        roe_val = f"{roe:.1f}%"

    # 2. Real Cash (FCF)
    fcf = fundamentals.free_cash_flow
    fcf_y = fundamentals.fcf_yield_pct
    if fcf is None:
        fcf_status: TrafficLightStatus = "NA"
        fcf_val = "N/A"
    else:
        fcf_str = _format_large_currency(fcf, fundamentals.currency)
        fcf_val = f"{fcf_str} ({fcf_y:.2f}%)" if fcf_y is not None else fcf_str
        if fcf > 0:
            fcf_status = "GREEN"
        elif rules.require_positive_fcf:
            fcf_status = "RED"
        else:
            fcf_status = "YELLOW"

    # 3. Growth Momentum (Revenue YoY)
    rev_g = fundamentals.revenue_growth_yoy_pct
    if rev_g is None:
        rev_status: TrafficLightStatus = "NA"
        rev_val = "N/A"
    elif rev_g >= rules.min_revenue_growth_pct:
        rev_status = "GREEN"
        rev_val = f"{rev_g:+.1f}%"
    elif rev_g >= 0.0:
        rev_status = "YELLOW"
        rev_val = f"{rev_g:+.1f}%"
    else:
        rev_status = "RED"
        rev_val = f"{rev_g:+.1f}%"

    # 4. Financial Fortress (Debt-to-Equity & Cash-to-Debt)
    dte = fundamentals.debt_to_equity
    c2d = fundamentals.cash_to_debt
    if dte is None and c2d is None:
        debt_status: TrafficLightStatus = "NA"
        debt_val = "N/A"
    else:
        dte_part = f"D/E {dte:.2f}" if dte is not None else "D/E N/A"
        c2d_part = f"Cash/Debt {c2d:.2f}x" if c2d is not None else ""
        debt_val = f"{dte_part} · {c2d_part}".strip(" ·")
        if dte is not None:
            if dte <= rules.max_debt_to_equity * 0.7:
                debt_status = "GREEN"
            elif dte <= rules.max_debt_to_equity:
                debt_status = "YELLOW"
            else:
                debt_status = "RED"
        elif c2d is not None:
            debt_status = "GREEN" if c2d >= 1.0 else "YELLOW"
        else:
            debt_status = "NA"

    return [
        CompounderCard(
            key="profitability_roe",
            title="赚钱效率 (ROE)" if is_zh else "Profitability (ROE)",
            value_display=roe_val,
            status=roe_status,
            analogy="衡量公司用股东本钱赚钱的效率。" if is_zh else "Measures how efficiently the company turns shareholder equity into profit.",
        ),
        CompounderCard(
            key="real_cash_fcf",
            title="真实自由现金流 (FCF)" if is_zh else "Real Cash (FCF)",
            value_display=fcf_val,
            status=fcf_status,
            analogy="扣除开支后真正落袋为安的现金。" if is_zh else "Real cash left over after maintaining and growing the business.",
        ),
        CompounderCard(
            key="growth_momentum",
            title="营收成长动能" if is_zh else "Growth Momentum",
            value_display=rev_val,
            status=rev_status,
            analogy="公司生意盘子同比扩张的速度。" if is_zh else "Year-over-year pace of top-line business expansion.",
        ),
        CompounderCard(
            key="financial_fortress",
            title="财务护城河 (负债/现金)" if is_zh else "Financial Fortress (Debt/Cash)",
            value_display=debt_val,
            status=debt_status,
            analogy="衡量抗风险能力与现金缓冲垫厚度。" if is_zh else "Shows balance-sheet resilience and cash cushion against downturns.",
        ),
    ]


# ==============================================================================
# LangGraph Nodes Factory (Supports Dependency Injection for Tests)
# ==============================================================================


class GraphNodes:
    """Encapsulates the 5 LangGraph nodes with injectable router and MCP tool functions."""

    def __init__(
        self,
        router: LLMRouter,
        *,
        profile_fn: Callable[[str], AssetProfile] = fetch_asset_profile,
        equity_fn: Callable[[str, float], EquityFundamentals] = fetch_equity_fundamentals,
        etf_fn: Callable[[str], EtfFundamentals] = fetch_etf_fundamentals,
        history_fn: Callable[[str, str], list[PricePoint]] = fetch_price_history,
        news_fn: Callable[[str, list[str] | None, int], list[NewsItem]] = fetch_recent_news_items,
    ) -> None:
        self.router = router
        self.profile_fn = profile_fn
        self.equity_fn = equity_fn
        self.etf_fn = etf_fn
        self.history_fn = history_fn
        self.news_fn = news_fn

    async def planner_node(self, state: AgentState, config: RunnableConfig) -> dict[str, Any]:
        ticker = state["ticker"]
        strategy = state["strategy"]
        await _emit(config, "node_start", {"node": "planner", "message": f"Validating {ticker} and planning research queries..."})

        # 1. Fetch AssetProfile via market-data-mcp
        t0 = time.perf_counter()
        await _emit(config, "tool_call", {"mcp_server": "market-data-mcp", "tool_name": "get_asset_profile", "args": {"ticker": ticker}})
        profile = await asyncio.to_thread(self.profile_fn, ticker)
        mcp_latency = int((time.perf_counter() - t0) * 1000)
        await _emit(
            config,
            "tool_result",
            {
                "mcp_server": "market-data-mcp",
                "summary": f"{profile.normalized_ticker} ({profile.name}) detected as {profile.asset_type}",
                "latency_ms": mcp_latency,
            },
        )

        # 2. Generate 3 targeted industry/risk search queries via LLM (with deterministic fallback)
        default_queries = [
            f"{profile.normalized_ticker} {profile.name} earnings guidance outlook",
            f"{profile.normalized_ticker} regulatory lawsuit antitrust risk",
            f"{profile.normalized_ticker} competition market share analyst downgrade",
        ]
        if strategy.custom_focus.strip():
            default_queries[2] = f"{profile.normalized_ticker} {strategy.custom_focus.strip()}"

        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        system_prompt = (
            "You are the Research Planner for ValueGuard, an Anti-FOMO long-term equity research agent.\n"
            f"Today's date is {today_str}. Do NOT include outdated years like 2023 or 2024 in queries.\n"
            "Generate exactly 3 concise English web/news search queries (each <= 10 words) to uncover "
            "recent 90-day catalysts, earnings guidance changes, regulatory/competitive risks, and any user custom_focus."
        )
        user_prompt = json.dumps(
            {
                "ticker": profile.normalized_ticker,
                "name": profile.name,
                "asset_type": profile.asset_type,
                "sector": profile.sector,
                "industry": profile.industry,
                "qualitative_checks": strategy.qualitative_checks,
                "custom_focus": strategy.custom_focus,
            },
            ensure_ascii=False,
        )

        trace_events: list[TraceEvent] = [
            TraceEvent(
                node="planner",
                action="market-data-mcp.get_asset_profile",
                summary=f"Resolved {profile.normalized_ticker} ({profile.asset_type}, {profile.currency})",
                latency_ms=mcp_latency,
            )
        ]

        queries = default_queries
        try:
            res = await self.router.generate_structured(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                response_model=PlannerOutput,
                temperature=0.2,
            )
            cleaned = [q.strip() for q in res.data.search_queries if q.strip()][:3]
            if cleaned:
                queries = cleaned
            trace_events.append(
                TraceEvent(
                    node="planner",
                    action="llm.plan_queries",
                    summary=f"Generated {len(queries)} targeted risk/catalyst search queries",
                    latency_ms=res.usage.latency_ms,
                    model_used=res.usage.model_used,
                    prompt_tokens=res.usage.prompt_tokens,
                    completion_tokens=res.usage.completion_tokens,
                )
            )
        except LLMRouterError as exc:
            logger.warning("Planner LLM fallback to deterministic queries: %s", exc)
            trace_events.append(
                TraceEvent(
                    node="planner",
                    action="planner.fallback_queries",
                    summary="Used deterministic search queries after LLM router fallback.",
                    latency_ms=0,
                )
            )

        return {
            "profile": profile,
            "search_queries": queries,
            "retry_count": 0,
            "trace": trace_events,
        }

    async def quant_agent_node(self, state: AgentState, config: RunnableConfig) -> dict[str, Any]:
        profile = state["profile"]
        strategy = state["strategy"]
        norm = profile.normalized_ticker

        await _emit(config, "node_start", {"node": "quant_agent", "message": f"Fetching deterministic {profile.asset_type} fundamentals & 3Y history for {norm}..."})

        t0 = time.perf_counter()
        if profile.asset_type == "ETF":
            tool_name = "get_etf_fundamentals"
            await _emit(config, "tool_call", {"mcp_server": "market-data-mcp", "tool_name": tool_name, "args": {"ticker": norm}})
            fundamentals_task = asyncio.to_thread(self.etf_fn, norm)
        else:
            tool_name = "get_equity_fundamentals"
            max_fair_pe = strategy.quant_rules.max_fair_pe
            await _emit(
                config,
                "tool_call",
                {"mcp_server": "market-data-mcp", "tool_name": tool_name, "args": {"ticker": norm, "max_fair_pe": max_fair_pe}},
            )
            fundamentals_task = asyncio.to_thread(self.equity_fn, norm, max_fair_pe)

        history_task = asyncio.to_thread(self.history_fn, norm, "3y")
        fundamentals, price_history = await asyncio.gather(fundamentals_task, history_task)
        if fundamentals.current_price is None and not price_history:
            raise ValueError(
                f"Ticker '{norm}' was not found or has no market data. "
                "Please verify the symbol (e.g. NVDA, 0700.HK, 3195.HK, VOO)."
            )
        latency_ms = int((time.perf_counter() - t0) * 1000)

        summary = (
            f"Thermometer {fundamentals.valuation_thermometer.score}/100 "
            f"({fundamentals.valuation_thermometer.zone}); {len(price_history)} weekly price points"
        )
        await _emit(
            config,
            "tool_result",
            {"mcp_server": "market-data-mcp", "summary": summary, "latency_ms": latency_ms},
        )

        return {
            "fundamentals": fundamentals,
            "price_history": price_history,
            "trace": [
                TraceEvent(
                    node="quant_agent",
                    action=f"market-data-mcp.{tool_name}",
                    summary=summary,
                    latency_ms=latency_ms,
                )
            ],
        }

    async def news_agent_node(self, state: AgentState, config: RunnableConfig) -> dict[str, Any]:
        profile = state["profile"]
        queries = state.get("search_queries") or []
        norm = profile.normalized_ticker

        await _emit(config, "node_start", {"node": "news_agent", "message": f"Scanning 90-day news & catalysts for {norm}..."})
        await _emit(
            config,
            "tool_call",
            {"mcp_server": "news-intel-mcp", "tool_name": "fetch_recent_news", "args": {"ticker": norm, "queries": queries, "days": 90}},
        )

        t0 = time.perf_counter()
        news_items = await asyncio.to_thread(self.news_fn, norm, queries, 90)
        latency_ms = int((time.perf_counter() - t0) * 1000)

        summary = f"Collected {len(news_items)} deduplicated 90-day news items"
        await _emit(
            config,
            "tool_result",
            {"mcp_server": "news-intel-mcp", "summary": summary, "latency_ms": latency_ms},
        )

        return {
            "news_items": news_items,
            "trace": [
                TraceEvent(
                    node="news_agent",
                    action="news-intel-mcp.fetch_recent_news",
                    summary=summary,
                    latency_ms=latency_ms,
                )
            ],
        }

    async def hitl_review_node(
        self, state: AgentState, config: RunnableConfig
    ) -> dict[str, Any]:
        """Optional Human-in-the-Loop (HITL) checkpoint after quant & news fan-in.

        When interactive_mode is False (default), passes through in 0ms.
        When interactive_mode is True, pauses via LangGraph interrupt() so the user
        can choose the analytical focus before LLM debate & synthesis.
        """
        if not state.get("interactive_mode", False):
            return {}

        profile = state["profile"]
        fundamentals = state["fundamentals"]
        news_items = state.get("news_items") or []
        language = state.get("language", "en")
        th = fundamentals.valuation_thermometer
        composite = th.composite_score if th.composite_score is not None else round(100.0 - th.score, 1)

        options = (
            [
                {
                    "key": "valuation_margin",
                    "label": "估值安全边际与买卖点",
                    "description": "重点评估当前价格是否便宜、是否属于价值陷阱，以及分批建仓区间。",
                },
                {
                    "key": "growth_moat",
                    "label": "增长持续性与核心护城河",
                    "description": "重点拆解商业模式、盈利质量、现金流与未来 3 年复利逻辑。",
                },
                {
                    "key": "risk_catalyst",
                    "label": "近期新闻催化与核心避坑点",
                    "description": "重点核查近 90 天财报/监管/竞争风险，判断市场叙事是否过热。",
                },
            ]
            if language == "zh"
            else [
                {
                    "key": "valuation_margin",
                    "label": "Valuation Safety Margin & Entry Timing",
                    "description": "Focus on whether the current price offers true margin of safety vs. value-trap risk.",
                },
                {
                    "key": "growth_moat",
                    "label": "Growth Durability & Competitive Moat",
                    "description": "Deep dive into earnings quality, cash flow compounding, and 3Y moat resilience.",
                },
                {
                    "key": "risk_catalyst",
                    "label": "Recent News Catalysts & Red Flags",
                    "description": "Stress-test 90-day catalysts, regulatory/macro risks, and narrative hype.",
                },
            ]
        )

        review_payload = {
            "ticker": profile.normalized_ticker,
            "name": profile.name,
            "asset_type": profile.asset_type,
            "current_price": fundamentals.current_price,
            "currency": fundamentals.currency,
            "composite_score": composite,
            "valuation_zone": th.zone,
            "news_count": len(news_items),
            "top_headlines": [n.title for n in news_items[:3]],
            "options": options,
        }

        await _emit(
            config,
            "node_start",
            {
                "node": "hitl_review",
                "message": (
                    "初筛完成，等待老板确认深度研判重点..."
                    if language == "zh"
                    else "Initial scan complete — awaiting your focus selection..."
                ),
            },
        )

        decision = interrupt(review_payload)

        focus_key = ""
        custom_note = ""
        if isinstance(decision, dict):
            focus_key = str(decision.get("focus_key") or "").strip()
            custom_note = str(decision.get("custom_note") or "").strip()
        elif isinstance(decision, str):
            custom_note = decision.strip()

        matched = next((o for o in options if o["key"] == focus_key), None)
        focus_parts: list[str] = []
        if matched:
            focus_parts.append(f"{matched['label']}: {matched['description']}")
        if custom_note:
            focus_parts.append(custom_note)
        human_focus = " | ".join(focus_parts).strip()

        strategy = state["strategy"]
        if human_focus:
            merged_focus = (
                f"{strategy.custom_focus} | {human_focus}".strip(" |")
                if strategy.custom_focus
                else human_focus
            )
            strategy = strategy.model_copy(update={"custom_focus": merged_focus})

        return {
            "strategy": strategy,
            "human_focus": human_focus,
            "trace": [
                TraceEvent(
                    node="hitl_review",
                    action="human.confirmed_focus",
                    summary=f"Boss confirmed focus: {human_focus or 'default balanced view'}",
                    latency_ms=0,
                )
            ],
        }

    async def strategy_and_debate_node(
        self, state: AgentState, config: RunnableConfig
    ) -> dict[str, Any]:
        profile = state["profile"]
        fundamentals = state["fundamentals"]
        news_items = state.get("news_items") or []
        strategy = state["strategy"]
        language = state.get("language", "en")
        retry_count = state.get("retry_count", 0)
        prev_guardrail = state.get("guardrail_result")

        step_label = (
            f"Self-correcting draft report (retry {retry_count}/2)..."
            if retry_count > 0
            else "Synthesizing beginner verdict, Bull vs. Bear debate & risk radar..."
        )
        await _emit(config, "node_start", {"node": "strategy_and_debate", "message": step_label})

        # Step A (Pure Python): Deterministic Traffic Lights
        base_cards = evaluate_strategy_cards(fundamentals, strategy, language=language)

        # Step B (LLM): Synthesize narrative strictly grounded in MCP data
        lang_instruction = (
            "Write ALL natural-language strings in clear, jargon-free Simplified Chinese (简体中文). "
            "Keep JSON keys and enum literals (category, severity) strictly in English as specified by the schema."
            if language == "zh"
            else "Write ALL natural-language strings in clear, jargon-free English for everyday retail investors."
        )

        system_prompt = (
            "You are InvestGenius's Senior Long-Term Investment Educator & Research Synthesizer.\n"
            f"{lang_instruction}\n\n"
            "STRICT NUMERICAL & CITATION GROUNDING RULES (ENFORCED BY AUTOMATED PYTHON GUARDRAIL):\n"
            "1. EVERY number you mention (prices, percentages, PE/PS multiples, ROE, FCF, thermometer score, "
            "expense ratio, CAGR, drawdown, debt ratios) MUST match a number present in RAW_FUNDAMENTALS or STRATEGY_RULES.\n"
            "2. NEVER invent, estimate, or extrapolate financial figures that are null or absent. If a metric is null, say 'N/A' or 'unavailable'.\n"
            "3. In risk_radar, EVERY event's `url` MUST be copied verbatim from RAW_NEWS_ITEMS. If RAW_NEWS_ITEMS is empty, return an empty risk_radar list.\n"
            "4. Include 3 Bull Case points ('Why hold long-term') and 3 Bear Case points ('How you could lose money').\n"
            "5. In cross_verification_notes, explicitly check whether recent news hype contradicts the deterministic financials (or confirms them), "
            "and highlight any official SEC EDGAR filings (10-K, 10-Q, 8-K, SC 13D/G, Form 4 insider transactions) present in RAW_NEWS_ITEMS.\n"
            "6. In card_analogies, provide a 1-line everyday analogy for each key in CARD_KEYS.\n"
            "7. SCORE NAMING (CRITICAL): NEVER say '综合研判分 XX 分（越低越好）' or quote the raw `score` field as a composite score! "
            "ALWAYS use `composite_score` (综合研判分, 0-100, HIGHER = BETTER), `quality_score` (公司质量分, HIGHER = BETTER), and `valuation_safety_score` (估值安全分, HIGHER = CHEAPER/SAFER). "
            "If you mention the raw thermometer `score`, explicitly call it '估值热度' (越低越便宜). "
            "If `value_trap_warning` is present or `price_position_3y_pct` < 25%, explicitly explain WHY the stock dropped (temporary mispricing vs. deteriorating growth / value trap)."
        )

        compact_news = [
            {
                "title": n.title,
                "source": n.source,
                "published_at": n.published_at,
                "url": n.url,
                "snippet": n.snippet[:280],
            }
            for n in news_items
        ]

        user_payload: dict[str, Any] = {
            "ASSET_PROFILE": profile.model_dump(),
            "STRATEGY_RULES": strategy.model_dump(),
            "DETERMINISTIC_TRAFFIC_LIGHTS": [c.model_dump() for c in base_cards],
            "CARD_KEYS": [c.key for c in base_cards],
            "RAW_FUNDAMENTALS": fundamentals.model_dump(),
            "RAW_NEWS_ITEMS": compact_news,
        }

        # Enrich debate with uploaded filings/research notes via Hybrid RAG (when DB is active)
        if is_db_configured():
            try:
                rag_query = (
                    f"{profile.normalized_ticker} {profile.name} revenue margin cash flow guidance risks "
                    f"{strategy.custom_focus or ''}"
                ).strip()
                filing_hits = await hybrid_search(
                    query=rag_query,
                    ticker=profile.normalized_ticker,
                    top_k=3,
                )
                if filing_hits:
                    user_payload["UPLOADED_FILING_EXCERPTS"] = format_rag_context(
                        filing_hits, max_chars=2800
                    )
            except Exception:
                pass

        if retry_count > 0 and prev_guardrail is not None and not prev_guardrail.passed:
            user_payload["SELF_CORRECTION_FEEDBACK"] = {
                "instruction": (
                    "Your previous draft FAILED the deterministic Python Guardrail. "
                    "Fix EVERY mismatch and invalid URL listed below. Remove or replace any ungrounded number "
                    "with the exact value from RAW_FUNDAMENTALS."
                ),
                "mismatches": [m.model_dump() for m in prev_guardrail.mismatches],
                "invalid_urls": prev_guardrail.invalid_urls,
            }

        res = await self.router.generate_structured(
            system_prompt=system_prompt,
            user_prompt=json.dumps(user_payload, ensure_ascii=False),
            response_model=StrategyDebateOutput,
            temperature=0.15 if retry_count > 0 else 0.25,
        )

        return {
            "base_cards": base_cards,
            "draft_narrative": res.data.model_dump(),
            "trace": [
                TraceEvent(
                    node="strategy_and_debate",
                    action="llm.synthesize_debate" if retry_count == 0 else f"llm.self_correct_retry_{retry_count}",
                    summary=f"Generated verdict, {len(res.data.bull_case)} bull / {len(res.data.bear_case)} bear points, {len(res.data.risk_radar)} risk events",
                    latency_ms=res.usage.latency_ms,
                    model_used=res.usage.model_used,
                    prompt_tokens=res.usage.prompt_tokens,
                    completion_tokens=res.usage.completion_tokens,
                )
            ],
        }

    async def critic_guardrail_node(
        self, state: AgentState, config: RunnableConfig
    ) -> dict[str, Any]:
        await _emit(config, "node_start", {"node": "critic_guardrail", "message": "Running deterministic Python numerical & citation verification..."})

        t0 = time.perf_counter()
        current_retry = state.get("retry_count", 0)
        result = verify_draft_report(
            draft_narrative=state.get("draft_narrative") or {},
            fundamentals=state["fundamentals"],
            news_items=state.get("news_items") or [],
            strategy=state.get("strategy"),
            retry_count=current_retry,
        )
        latency_ms = int((time.perf_counter() - t0) * 1000)

        next_retry = current_retry if result.passed else current_retry + 1

        await _emit(
            config,
            "guardrail_check",
            {
                "passed": result.passed,
                "checked_numbers": result.checked_numbers_count,
                "matched_numbers": result.matched_numbers_count,
                "mismatches": [m.model_dump() for m in result.mismatches],
                "invalid_urls": result.invalid_urls,
                "retry_count": current_retry,
            },
        )

        status_msg = (
            f"PASSED: {result.matched_numbers_count}/{result.checked_numbers_count} numbers verified, 0 invalid URLs"
            if result.passed
            else f"FAILED (attempt {current_retry}): {len(result.mismatches)} numeric mismatch(es), {len(result.invalid_urls)} invalid URL(s)"
        )

        return {
            "guardrail_result": result,
            "retry_count": next_retry,
            "trace": [
                TraceEvent(
                    node="critic_guardrail",
                    action="python.verify_grounding",
                    summary=status_msg,
                    latency_ms=latency_ms,
                )
            ],
        }

    async def composer_node(self, state: AgentState, config: RunnableConfig) -> dict[str, Any]:
        await _emit(config, "node_start", {"node": "composer", "message": "Composing final ValueGuard report..."})

        profile = state["profile"]
        fundamentals = state["fundamentals"]
        strategy = state["strategy"]
        language = state.get("language", "en")
        draft = state.get("draft_narrative") or {}
        base_cards = state.get("base_cards") or evaluate_strategy_cards(fundamentals, strategy, language=language)
        guardrail = state.get("guardrail_result") or GuardrailResult(passed=True)
        news_items = state.get("news_items") or []
        price_history = state.get("price_history") or []
        trace = list(state.get("trace") or [])

        # Merge LLM analogies onto deterministic traffic-light cards
        analogies: dict[str, str] = draft.get("card_analogies") or {}
        merged_cards: list[CompounderCard] = []
        for card in base_cards:
            custom_analogy = analogies.get(card.key)
            merged_cards.append(
                card.model_copy(update={"analogy": custom_analogy.strip()})
                if custom_analogy and str(custom_analogy).strip()
                else card
            )

        # Filter out any invalid URLs from risk_radar as an extra safety net if retries exhausted
        valid_urls = {n.url.strip() for n in news_items if n.url}
        safe_risks: list[RiskEvent] = []
        for ev in draft.get("risk_radar") or []:
            parsed_ev = ev if isinstance(ev, RiskEvent) else RiskEvent.model_validate(ev)
            if parsed_ev.url.strip() in valid_urls:
                safe_risks.append(parsed_ev)

        bull_case = [
            pt if isinstance(pt, DebatePoint) else DebatePoint.model_validate(pt)
            for pt in (draft.get("bull_case") or [])
        ]
        bear_case = [
            pt if isinstance(pt, DebatePoint) else DebatePoint.model_validate(pt)
            for pt in (draft.get("bear_case") or [])
        ]

        currency_audit = (
            fundamentals.currency_audit
            if isinstance(fundamentals, EquityFundamentals)
            else None
        )

        report = AnalysisReport(
            ticker=profile.normalized_ticker,
            name=profile.name,
            asset_type=profile.asset_type,
            language=language,
            strategy_id=strategy.strategy_id,
            generated_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            current_price=fundamentals.current_price,
            currency=fundamentals.currency,
            valuation_thermometer=fundamentals.valuation_thermometer,
            verdict_summary=str(draft.get("verdict_summary") or ""),
            compounder_cards=merged_cards,
            price_history=price_history,
            bull_case=bull_case,
            bear_case=bear_case,
            cross_verification_notes=[str(n) for n in (draft.get("cross_verification_notes") or [])],
            risk_radar=safe_risks,
            currency_audit=currency_audit,
            fundamentals=fundamentals,
            news_items=news_items,
            guardrail=guardrail,
            trace=trace,
            disclaimer="For informational and research purposes only. Not financial advice.",
        )

        return {"report": report}
