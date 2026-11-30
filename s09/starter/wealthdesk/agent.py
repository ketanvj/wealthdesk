import os
import sqlite3
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from .config import CHECKPOINT_DB, MCP_SERVER_PATH
from .nodes import (
    check_compliance,
    classify,
    decline,
    escalate,
    respond,
    retrieve_docs,
    route_query,
)
from .state import WealthDeskState


def build_graph(checkpointer=None):
    builder = StateGraph(WealthDeskState)

    builder.add_node("classify",         classify)
    builder.add_node("retrieve_docs",    retrieve_docs)
    builder.add_node("respond",          respond)
    builder.add_node("check_compliance", check_compliance)
    builder.add_node("escalate",         escalate)
    builder.add_node("decline",          decline)

    builder.add_edge(START, "classify")
    builder.add_conditional_edges("classify", route_query, {
        "retrieve_docs": "retrieve_docs",
        "escalate":      "escalate",
        "decline":       "decline",
    })

    builder.add_edge("retrieve_docs",    "respond")
    builder.add_edge("respond",          "check_compliance")
    builder.add_edge("check_compliance", END)
    builder.add_edge("escalate",         END)
    builder.add_edge("decline",          END)

    return builder.compile(checkpointer=checkpointer)


graph = build_graph()


def run() -> None:
    conn = sqlite3.connect(str(CHECKPOINT_DB), check_same_thread=False)
    g         = build_graph(checkpointer=SqliteSaver(conn))
    thread_id = str(uuid4())
    config    = {"configurable": {"thread_id": thread_id}}

    if not MCP_SERVER_PATH.exists():
        print(f"[WealthDesk] WARNING: MCP server not found at {MCP_SERVER_PATH}")
        print("  Complete Session 7 first.")

    tracing_on = os.environ.get("LANGCHAIN_TRACING_V2", "").lower() == "true"
    project    = os.environ.get("LANGCHAIN_PROJECT", "batch1-wealthdesk")

    print("=" * 60)
    print("  WealthDesk | Bharat National Bank")
    print("  Compliance: SEBI phrase filter + rate verification")
    print(f"  Tracing   : {'LangSmith (' + project + ')' if tracing_on else 'off (set LANGSMITH_API_KEY to enable)'}")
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
            {"customer_message": user_input, "response": "", "compliance_status": ""},
            config=config,
        )
        route      = result.get("query_type", "?")
        compliance = result.get("compliance_status", "")
        docs       = result.get("retrieved_docs", [])

        print(f"\n[Routed: {route}]", end="")
        if docs:
            sources = {d.split("]\n")[0].lstrip("[") for d in docs if "]\n" in d}
            print(f"  [RAG: {len(docs)} chunk(s) from {', '.join(sorted(sources))}]", end="")
        if compliance:
            print(f"  [Compliance: {compliance}]", end="")
        print()
        print(f"\nWealthDesk: {result['response']}")


if __name__ == "__main__":
    run()
