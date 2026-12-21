from __future__ import annotations

from typing import Any, Callable, Literal

from langgraph.graph import END, START, StateGraph

from app.agents.nodes import GraphNodes, get_strategy_by_id
from app.agents.state import AgentState
from app.llm.router import LLMRouter, get_llm_router
from app.observability import get_observability
from app.schemas.report import AnalysisReport
from app.schemas.strategy import StrategyPlaybook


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
) -> Any:
    """Build and compile the InvestGenius LangGraph parallel state machine:

    START -> planner -> (quant_agent || news_agent) -> strategy_and_debate
          -> critic_guardrail -> [composer | retry strategy_and_debate] -> END
    """
    graph_nodes = nodes or GraphNodes(router=router or get_llm_router())

    builder = StateGraph(AgentState)
    builder.add_node("planner", graph_nodes.planner_node)
    builder.add_node("quant_agent", graph_nodes.quant_agent_node)
    builder.add_node("news_agent", graph_nodes.news_agent_node)
    builder.add_node("strategy_and_debate", graph_nodes.strategy_and_debate_node)
    builder.add_node("critic_guardrail", graph_nodes.critic_guardrail_node)
    builder.add_node("composer", graph_nodes.composer_node)

    # Topology: Planner -> Parallel Fan-out -> Fan-in -> Strategy/Debate -> Critic -> Composer
    builder.add_edge(START, "planner")
    builder.add_edge("planner", "quant_agent")
    builder.add_edge("planner", "news_agent")
    builder.add_edge(["quant_agent", "news_agent"], "strategy_and_debate")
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

    return builder.compile()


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
    """Execute the full InvestGenius LangGraph pipeline and return the validated AnalysisReport."""
    active_strategy = strategy or get_strategy_by_id(strategy_id)
    if custom_focus.strip():
        active_strategy = active_strategy.model_copy(update={"custom_focus": custom_focus.strip()})

    graph = build_analysis_graph(router=router, nodes=nodes)
    initial_state: AgentState = {
        "ticker": ticker,
        "language": language,
        "strategy": active_strategy,
        "retry_count": 0,
        "trace": [],
    }
    config: dict[str, Any] = {}
    if event_callback is not None:
        config["configurable"] = {"event_callback": event_callback}

    obs = get_observability()
    with obs.trace_analysis(
        ticker=ticker,
        language=language,
        strategy_id=active_strategy.strategy_id,
    ) as trace_handle:
        final_state = await graph.ainvoke(initial_state, config=config)
        report: AnalysisReport = final_state["report"]
        trace_handle.update(
            output={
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
    return report
