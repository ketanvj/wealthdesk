import os
import sqlite3
from uuid import uuid4

from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from .config import CHECKPOINT_DB, MCP_SERVER_PATH
from .nodes import (
    blocked,
    call_compliance_agent,
    call_documents_agent,
    call_rates_agent,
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

    # ---------------------------------------------------------------------------
    # TODO 6 — Wire up the guard node
    #
    # S13 adds a guard node that runs BEFORE the classifier.
    # The graph is now: Guard → [Blocked | Classify] → ...
    #
    # Steps:
    #   1. Register "guard" node:
    #        builder.add_node("guard", guard)
    #   2. Register "blocked" node:
    #        builder.add_node("blocked", blocked)
    #   3. Add the existing nodes below (already done for you).
    #   4. Set guard as the entry point:
    #        builder.add_edge(START, "guard")
    #   5. Add a conditional edge from "guard" using route_guard:
    #        builder.add_conditional_edges("guard", route_guard, {
    #            "classify": "classify",
    #            "blocked":  "blocked",
    #        })
    #   6. Connect "blocked" to END:
    #        builder.add_edge("blocked", END)
    #
    # The rest of the graph (classify → specialists → compliance) is already
    # wired below — do not change it.
    # ---------------------------------------------------------------------------
    # TODO 6 START — add your guard/blocked node registrations and edges here

    # TODO 6 END

    builder.add_node("classify",              classify)
    builder.add_node("call_documents_agent",  call_documents_agent)
    builder.add_node("call_rates_agent",      call_rates_agent)
    builder.add_node("call_compliance_agent", call_compliance_agent)
    builder.add_node("escalate",              escalate)
    builder.add_node("decline",               decline)

    builder.add_conditional_edges("classify", route_supervisor, {
        "call_documents_agent": "call_documents_agent",
        "call_rates_agent":     "call_rates_agent",
        "escalate":             "escalate",
        "decline":              "decline",
    })

    builder.add_edge("call_documents_agent",  "call_compliance_agent")
    builder.add_edge("call_rates_agent",      "call_compliance_agent")
    builder.add_edge("call_compliance_agent", END)

    builder.add_edge("escalate", END)
    builder.add_edge("decline",  END)

    return builder.compile(checkpointer=checkpointer)  # None = no checkpointer, Studio-safe


graph = build_graph()


def run(user_id: str = "cli") -> None:
    conn = sqlite3.connect(str(CHECKPOINT_DB), check_same_thread=False)
    g    = build_graph(checkpointer=SqliteSaver(conn))

    thread_id = f"{user_id}::{uuid4()}"
    config    = {"configurable": {"thread_id": thread_id}}

    if not MCP_SERVER_PATH.exists():
        print(f"[WealthDesk] WARNING: MCP server not found at {MCP_SERVER_PATH}")
        print("  Complete Session 7 first.")

    tracing_on = os.environ.get("LANGCHAIN_TRACING_V2", "").lower() == "true"
    project    = os.environ.get("LANGCHAIN_PROJECT", "batch1-wealthdesk")

    print("=" * 60)
    print("  WealthDesk | Bharat National Bank")
    print("  Architecture: Guard → Supervisor → [Documents|Rates] → Compliance")
    print(f"  Tracing: {'LangSmith (' + project + ')' if tracing_on else 'off'}")
    print("  Type 'quit' to exit")
    print("=" * 60)
    print(f"  Session: {thread_id[:8]}...")
    print("=" * 60)

    while True:
        try:
            user_input = input("\nYou: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\n\nWealthDesk: Session ended. Goodbye!")
            break

        if not user_input:
            continue
        if user_input.lower() in {"quit", "exit", "bye"}:
            print("\nWealthDesk: Thank you for choosing Bharat National Bank. Goodbye!")
            break

        result = g.invoke(
            {
                "customer_message":  user_input,
                "response":          "",
                "specialist":        "",
                "retrieved_docs":    [],
                "compliance_status": "",
                "blocked_reason":    "",
                "llamaguard_score":  -1.0,
            },
            config=config,
        )

        specialist = result.get("specialist", "?")
        blocked_r  = result.get("blocked_reason", "")
        compliance = result.get("compliance_status", "")
        docs       = result.get("retrieved_docs", [])

        if blocked_r:
            print(f"\n[Guard: BLOCKED ({blocked_r})]")
        else:
            print(f"\n[Route: {result.get('query_type','?')} → {specialist}]", end="")
            if docs:
                sources = {d.split("]\n")[0].lstrip("[") for d in docs if "]\n" in d}
                print(f"  [RAG: {len(docs)} chunk(s) from {', '.join(sorted(sources))}]", end="")
            if compliance:
                print(f"  [Compliance: {compliance}]", end="")
            print()
        print(f"\nWealthDesk: {result['response']}")


if __name__ == "__main__":
    run()
