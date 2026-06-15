"""
RoamBud LangGraph — Main Graph Construction
Wires supervisor + agents into a stateful execution graph.
"""
from langgraph.graph import StateGraph, END

from graph.state import RoamBudState
from agents.supervisor import supervisor_node
from agents.flight_agent import flight_agent_node
from agents.hotel_agent import hotel_agent_node
from agents.activities_agent import activities_agent_node
from agents.budget_agent import budget_agent_node


def _route(state: RoamBudState) -> str:
    """Conditional router: read next_node from state."""
    return state.get("next_node", "END")


def build_graph() -> StateGraph:
    graph = StateGraph(RoamBudState)

    # ── Register nodes ──────────────────────────────────────────────────────
    graph.add_node("supervisor", supervisor_node)
    graph.add_node("flight_agent", flight_agent_node)
    graph.add_node("hotel_agent", hotel_agent_node)
    graph.add_node("activities_agent", activities_agent_node)
    graph.add_node("budget_agent", budget_agent_node)

    # ── Entry point ─────────────────────────────────────────────────────────
    graph.set_entry_point("supervisor")

    # ── Edges ───────────────────────────────────────────────────────────────
    graph.add_conditional_edges(
        "supervisor",
        _route,
        {"flight_agent": "flight_agent", "END": END},
    )
    graph.add_conditional_edges(
        "flight_agent",
        _route,
        {"hotel_agent": "hotel_agent", "END": END},
    )
    graph.add_conditional_edges(
        "hotel_agent",
        _route,
        {"activities_agent": "activities_agent", "END": END},
    )
    graph.add_conditional_edges(
        "activities_agent",
        _route,
        {"budget_agent": "budget_agent", "END": END},
    )
    graph.add_edge("budget_agent", END)

    return graph.compile()


# Singleton compiled graph
roambud_graph = build_graph()
