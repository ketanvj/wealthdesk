"""
S16 agent — same topology as S15, but call_compliance_agent is replaced
by call_tier2_compliance_agent (two-track SEBI RAG judge).

TODO 8 — Wire call_tier2_compliance_agent into the graph.
"""
from langgraph.graph import END, START, StateGraph

from .nodes import (
    blocked,
    call_documents_agent,
    call_rates_agent,
    call_tier2_compliance_agent,
    classify,
    decline,
    escalate,
    guard,
    route_guard,
    route_supervisor,
)
from .state import WealthDeskState


def build_graph(checkpointer=None):
    builder = StateGraph(WealthDeskState)

    builder.add_node("guard",                        guard)
    builder.add_node("blocked",                      blocked)
    builder.add_node("classify",                     classify)
    builder.add_node("call_documents_agent",         call_documents_agent)
    builder.add_node("call_rates_agent",             call_rates_agent)
    builder.add_node("escalate",                     escalate)
    builder.add_node("decline",                      decline)

    # ---------------------------------------------------------------------------
    # TODO 8: Wire call_tier2_compliance_agent into the graph
    # ---------------------------------------------------------------------------
    # Steps:
    #   1. Register the node: builder.add_node("call_tier2_compliance_agent", call_tier2_compliance_agent)
    #   2. Set the entry point: builder.add_edge(START, "guard")
    #   3. Add conditional edges from "guard" using route_guard:
    #      {"classify": "classify", "blocked": "blocked"}
    #   4. Add edge: "blocked" → END
    #   5. Add conditional edges from "classify" using route_supervisor:
    #      {"call_documents_agent": "call_documents_agent",
    #       "call_rates_agent":     "call_rates_agent",
    #       "escalate":             "escalate",
    #       "decline":              "decline"}
    #   6. Both specialist nodes feed into Tier 2 compliance:
    #      "call_documents_agent" → "call_tier2_compliance_agent"
    #      "call_rates_agent"     → "call_tier2_compliance_agent"
    #   7. "call_tier2_compliance_agent" → END
    #   8. "escalate" → END
    #   9. "decline"  → END
    #
    # Note: Use builder.add_edge(START, "guard") not builder.set_entry_point() (deprecated).

    raise NotImplementedError(
        "TODO 8: Complete the graph wiring in build_graph().\n"
        "Register call_tier2_compliance_agent, set START → guard, wire all edges."
    )

    return builder.compile(checkpointer=checkpointer)


# Module-level graph for LangGraph Studio (MCP server must be running first)
graph = build_graph()
