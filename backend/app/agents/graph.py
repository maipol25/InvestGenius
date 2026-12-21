from __future__ import annotations

import uuid
from typing import Any, Callable, Literal

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from app.agents.nodes import GraphNodes, get_strategy_by_id
from app.agents.state import AgentState
from app.llm.router import LLMRouter, get_llm_router
from app.observability import get_observability
from app.schemas.report import AnalysisReport
from app.schemas.strategy import StrategyPlaybook

# Shared process-level checkpointer for resumable HITL threads (low-memory, zero extra DB connections)
_SHARED_CHECKPOINTER = MemorySaver()


def get_checkpointer() -> MemorySaver:
    return _SHARED_CHECKPOINTER


def _route_after_guardrail(state: AgentState) -> Literal["composer", "strategy_and_debate"]:
    guardrail = state.get("guardrail_result")
    retry_count = state.get("retry_count", 0)
    if guardrail is not None and guardrail.passed:
        return "composer"
    if retry_count <= 2:
        return "strategy_and_debate"
    return "composer"


def build_analysis_graph(
    router: LLMRouter | None = None,
    nodes: GraphNodes | None = None,
    checkpointer: Any = None,
) -> Any:
    """Build and compile the InvestGenius LangGraph parallel state machine:

    START -> planner -> (quant_agent || news_agent) -> hitl_review -> strategy_and_debate
          -> critic_guardrail -> [composer | retry strategy_and_debate] -> END
    """
    graph_nodes = nodes or GraphNodes(router=router or get_llm_router())

    builder = StateGraph(AgentState)
    builder.add_node("planner", graph_nodes.planner_node)
    builder.add_node("quant_agent", graph_nodes.quant_agent_node)
    builder.add_node("news_agent", graph_nodes.news_agent_node)
    builder.add_node("hitl_review", graph_nodes.hitl_review_node)
    builder.add_node("strategy_and_debate", graph_nodes.strategy_and_debate_node)
    builder.add_node("critic_guardrail", graph_nodes.critic_guardrail_node)
    builder.add_node("composer", graph_nodes.composer_node)

    # Topology: Planner -> Parallel Fan-out -> Fan-in -> Optional HITL -> Strategy/Debate -> Critic -> Composer
    builder.add_edge(START, "planner")
    builder.add_edge("planner", "quant_agent")
    builder.add_edge("planner", "news_agent")
    builder.add_edge(["quant_agent", "news_agent"], "hitl_review")
    builder.add_edge("hitl_review", "strategy_and_debate")
    builder.add_edge("strategy_and_debate", "critic_guardrail")
    builder.add_conditional_edges(
        "critic_guardrail",
        _route_after_guardrail,
        {
            "composer": "composer",
            "strategy_and_debate": "strategy_and_debate",
        },
    )
    builder.add_edge("composer", END)

    return builder.compile(checkpointer=checkpointer)


def _extract_interrupt_payload(state_result: dict[str, Any]) -> dict[str, Any] | None:
    interrupts = state_result.get("__interrupt__")
    if not interrupts:
        return None
    first = interrupts[0]
    val = getattr(first, "value", first)
    return val if isinstance(val, dict) else {"prompt": str(val)}


async def start_analysis_session(
    ticker: str,
    *,
    language: Literal["en", "zh"] = "en",
    strategy: StrategyPlaybook | None = None,
    strategy_id: str = "steady_compounder",
    custom_focus: str = "",
    interactive_mode: bool = False,
    thread_id: str | None = None,
    router: LLMRouter | None = None,
    nodes: GraphNodes | None = None,
    checkpointer: Any = None,
    event_callback: Callable[[str, dict[str, Any]], Any] | None = None,
) -> dict[str, Any]:
    """Start a checkpointed LangGraph analysis session; returns either 'interrupted' or 'completed'."""
    active_strategy = strategy or get_strategy_by_id(strategy_id)
    if custom_focus.strip():
        active_strategy = active_strategy.model_copy(update={"custom_focus": custom_focus.strip()})

    tid = thread_id or str(uuid.uuid4())
    cp = checkpointer if checkpointer is not None else get_checkpointer()
    graph = build_analysis_graph(router=router, nodes=nodes, checkpointer=cp)

    initial_state: AgentState = {
        "ticker": ticker,
        "language": language,
        "strategy": active_strategy,
        "interactive_mode": interactive_mode,
        "human_focus": "",
        "retry_count": 0,
        "trace": [],
    }
    configurable: dict[str, Any] = {"thread_id": tid}
    if event_callback is not None:
        configurable["event_callback"] = event_callback
    config: dict[str, Any] = {"configurable": configurable}

    obs = get_observability()
    with obs.trace_analysis(
        ticker=ticker,
        language=language,
        strategy_id=active_strategy.strategy_id,
    ) as trace_handle:
        result = await graph.ainvoke(initial_state, config=config)
        interrupt_payload = _extract_interrupt_payload(result)
        if interrupt_payload is not None:
            trace_handle.update(
                output={"status": "interrupted", "thread_id": tid, "ticker": ticker.upper()},
            )
            return {
                "status": "interrupted",
                "thread_id": tid,
                "interrupt_payload": interrupt_payload,
            }

        report: AnalysisReport = result["report"]
        trace_handle.update(
            output={
                "status": "completed",
                "thread_id": tid,
                "ticker": report.ticker,
                "asset_type": report.asset_type,
                "guardrail_passed": report.guardrail.passed,
                "guardrail_retries": report.guardrail.retry_count,
                "nodes_executed": [t.node for t in report.trace],
            },
            metadata={
                "prompt_tokens": sum(t.prompt_tokens for t in report.trace),
                "completion_tokens": sum(t.completion_tokens for t in report.trace),
            },
        )
        obs.score_current_trace(
            name="guardrail_passed",
            value=1.0 if report.guardrail.passed else 0.0,
            comment=f"retries={report.guardrail.retry_count}",
        )
    return {"status": "completed", "thread_id": tid, "report": report}


async def resume_analysis_session(
    thread_id: str,
    decision: dict[str, Any],
    *,
    router: LLMRouter | None = None,
    nodes: GraphNodes | None = None,
    checkpointer: Any = None,
    event_callback: Callable[[str, dict[str, Any]], Any] | None = None,
) -> AnalysisReport:
    """Resume a paused HITL analysis thread from its saved checkpoint without re-running quant/news."""
    cp = checkpointer if checkpointer is not None else get_checkpointer()
    graph = build_analysis_graph(router=router, nodes=nodes, checkpointer=cp)

    configurable: dict[str, Any] = {"thread_id": thread_id}
    if event_callback is not None:
        configurable["event_callback"] = event_callback
    config: dict[str, Any] = {"configurable": configurable}

    result = await graph.ainvoke(Command(resume=decision), config=config)
    return result["report"]


async def run_analysis(
    ticker: str,
    *,
    language: Literal["en", "zh"] = "en",
    strategy: StrategyPlaybook | None = None,
    strategy_id: str = "steady_compounder",
    custom_focus: str = "",
    router: LLMRouter | None = None,
    nodes: GraphNodes | None = None,
    event_callback: Callable[[str, dict[str, Any]], Any] | None = None,
) -> AnalysisReport:
    """Execute the full InvestGenius LangGraph pipeline (non-interactive) and return AnalysisReport."""
    outcome = await start_analysis_session(
        ticker,
        language=language,
        strategy=strategy,
        strategy_id=strategy_id,
        custom_focus=custom_focus,
        interactive_mode=False,
        router=router,
        nodes=nodes,
        event_callback=event_callback,
    )
    return outcome["report"]
