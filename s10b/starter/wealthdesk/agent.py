"""
wealthdesk/agent.py  —  S10B starter
--------------------------------------
Builds and runs the WealthDesk Query Splitter graph.

Run with:
    python -m wealthdesk.agent
"""
import os
import sqlite3
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, StateGraph

from .config import CHECKPOINT_DB, MCP_SERVER_PATH
from .nodes import (
    call_documents_agent,
    call_rates_agent,
    classify_compound,
    decline,
    escalate,
    route_supervisor_compound,
    split_query,
    synthesize,
)
from .state import WealthDeskSplitterState


# ---------------------------------------------------------------------------
# TODO 6 of 6 — Build the query splitter graph
# ---------------------------------------------------------------------------
# The graph extends S10's supervisor with a COMPOUND path:
#
#   START → classify
#   classify → route_supervisor_compound →┬→ split_query → synthesize → END
#                                          ├→ call_documents_agent [subgraph] → END
#                                          ├→ call_rates_agent [subgraph]     → END
#                                          ├→ escalate                        → END
#                                          └→ decline                         → END
#
#   Nodes to register:
#     "classify"                        → classify_compound
#     "split_query"                     → split_query
#     "synthesize"                      → synthesize
#     "call_documents_agent [subgraph]" → call_documents_agent
#     "call_rates_agent [subgraph]"     → call_rates_agent
#     "escalate"                        → escalate
#     "decline"                         → decline
#
#   add_conditional_edges path map (keys = what route_supervisor_compound returns):
#     "split_query"          → "split_query"
#     "call_documents_agent" → "call_documents_agent [subgraph]"
#     "call_rates_agent"     → "call_rates_agent [subgraph]"
#     "escalate"             → "escalate"
#     "decline"              → "decline"
#
#   Extra edges vs S10:
#     split_query → synthesize
#     synthesize  → END
# ---------------------------------------------------------------------------
def build_graph(checkpointer=None):
    raise NotImplementedError("TODO 6: implement build_graph()")


graph = build_graph()


def run() -> None:
    conn      = sqlite3.connect(str(CHECKPOINT_DB), check_same_thread=False)
    g         = build_graph(checkpointer=SqliteSaver(conn))
    thread_id = str(uuid4())
    config    = {"configurable": {"thread_id": thread_id}}

    if not MCP_SERVER_PATH.exists():
        print(f"[WealthDesk] WARNING: MCP server not found at {MCP_SERVER_PATH}")
        print("  Complete Session 7 first.")

    tracing_on = os.environ.get("LANGCHAIN_TRACING_V2", "").lower() == "true"
    project    = os.environ.get("LANGCHAIN_PROJECT", "batch1-wealthdesk")

    print("=" * 64)
    print("  WealthDesk | Query Splitter (S10B)")
    print("  Single-domain:  classify → specialist → END")
    print("  Compound query: classify → split_query → synthesize → END")
    print(f"  Tracing: {'LangSmith (' + project + ')' if tracing_on else 'off'}")
    print("  Type 'quit' to exit")
    print("=" * 64)
    print(f"  Session: {thread_id[:8]}...")
    print("=" * 64)

    _empty = {
        "customer_message": "",
        "response":         "",
        "specialist":       "",
        "retrieved_docs":   [],
        "intents":          [],
        "sub_responses":    [],
    }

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

        result     = g.invoke(
            {**_empty, "customer_message": user_input},
            config=config,
        )
        specialist = result.get("specialist", "?")
        intents    = result.get("intents", [])
        docs       = result.get("retrieved_docs", [])

        if specialist == "compound":
            route_str = f"COMPOUND [{' + '.join(intents)}] → split → synthesize"
        else:
            route_str = f"{result.get('query_type', '?')} → {specialist}"

        print(f"\n[Route: {route_str}]", end="")
        if docs:
            sources = {d.split("]\n")[0].lstrip("[") for d in docs if "]\n" in d}
            print(f"  [RAG: {len(docs)} chunk(s) from {', '.join(sorted(sources))}]", end="")
        print()
        print(f"\nWealthDesk: {result['response']}")


if __name__ == "__main__":
    run()
