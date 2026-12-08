"""
app.py
------
Streamlit chat UI for WealthDesk — Bharat National Bank's AI wealth assistant.

Session 12b: Persistent Conversation Memory — SqliteSaver.

Your task: replace MemorySaver with SqliteSaver in _init_session() so that
graph state survives a Streamlit server restart.

Run:
    streamlit run app.py   (from inside s12b/starter/)
"""
import os
import sys
import time
from pathlib import Path
from uuid import uuid4

import streamlit as st
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).parent))
load_dotenv()

from wealthdesk.agent import build_graph                     # noqa: E402
from wealthdesk.config import SAFE_COMPLIANCE_RESPONSE       # noqa: E402
import wealthdesk.nodes as _nodes                            # noqa: E402


# ---------------------------------------------------------------------------
# Token streaming (unchanged from S12)
# ---------------------------------------------------------------------------

class _StreamingState:
    def __init__(self, placeholder, token_delay: float = 0.0) -> None:
        self._placeholder = placeholder
        self._text = ""
        self._delay = token_delay

    def __call__(self, token: str) -> None:
        self._text += token
        self._placeholder.markdown(self._text + "▌")
        if self._delay > 0:
            time.sleep(self._delay)

    @property
    def text(self) -> str:
        return self._text


# ---------------------------------------------------------------------------
# Helper functions (pure, testable — no Streamlit calls)
# ---------------------------------------------------------------------------

def build_input_state(message: str) -> dict:
    return {
        "customer_message":  message,
        "response":          "",
        "specialist":        "",
        "retrieved_docs":    [],
        "compliance_status": "",
    }


def get_thread_config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


def compliance_badge(status: str) -> str:
    if status == "PASS":
        return "✅ Compliant"
    if status == "REVISED":
        return "⚠️ Revised"
    if status.startswith("FAIL"):
        return "❌ Violation"
    return ""


def needs_human_review(result: dict) -> bool:
    return result.get("compliance_status", "") == "REVISED"


def format_route_label(result: dict) -> str:
    sp    = result.get("specialist", "—")
    cs    = result.get("compliance_status", "")
    badge = compliance_badge(cs)
    label = f"Route: {sp}"
    if badge:
        label += f" | {badge}"
    return label


# ---------------------------------------------------------------------------
# Streamlit UI
# ---------------------------------------------------------------------------

def _init_session() -> None:
    if "graph" not in st.session_state:
        # -----------------------------------------------------------------------
        # TODO 1: Replace MemorySaver with SqliteSaver
        #
        # Current (S12): graph state lives in RAM — lost on server restart.
        # Your task:     write graph state to disk so it survives a restart.
        #
        # Steps:
        #   1. Import sqlite3 and SqliteSaver:
        #        import sqlite3
        #        from langgraph.checkpoint.sqlite import SqliteSaver
        #        from wealthdesk.config import CHECKPOINT_DB
        #
        #   2. Open a connection and create the checkpointer:
        #        conn = sqlite3.connect(str(CHECKPOINT_DB), check_same_thread=False)
        #        checkpointer = SqliteSaver(conn)
        #
        #   3. Pass it to build_graph():
        #        st.session_state.graph = build_graph(checkpointer=checkpointer)
        #
        # Keep thread_id = str(uuid4()) — each new conversation still gets a
        # fresh thread. The persistence benefit shows up after a server restart
        # when you re-enter the same thread_id.
        # -----------------------------------------------------------------------
        from langgraph.checkpoint.memory import MemorySaver
        st.session_state.graph = build_graph(checkpointer=MemorySaver())  # TODO: replace with SqliteSaver

        st.session_state.thread_id = str(uuid4())
        st.session_state.messages  = []
        st.session_state.routes    = []


def _sidebar() -> None:
    with st.sidebar:
        st.header("🏦 WealthDesk")
        st.caption("BNB Customer Assistant")
        st.divider()

        if st.button("🔄 New Conversation", use_container_width=True):
            for key in ["graph", "thread_id", "messages", "routes", "pending_hitl"]:
                st.session_state.pop(key, None)
            st.rerun()

        if "thread_id" in st.session_state:
            st.caption(f"Session: {st.session_state.thread_id[:8]}…")

        st.divider()
        st.subheader("Agents")
        st.markdown(
            "- **Supervisor** — classifies query\n"
            "- **Documents Agent** — policy & document queries\n"
            "- **Rates Agent** — rates & branch queries\n"
            "- **Compliance Agent** — SEBI rules check\n"
            "- **Human-in-the-Loop** — reviews revisions"
        )

        st.divider()
        st.subheader("Demo settings")
        st.session_state["token_delay"] = st.slider(
            "Token delay (ms)",
            min_value=0, max_value=100, value=st.session_state.get("token_delay", 0),
            step=5,
        )

        st.divider()
        st.subheader("Instructor tools")
        if st.button("⚠️ Force HITL Demo", use_container_width=True):
            st.session_state.messages.append({
                "role": "user",
                "content": "Does BNB FD offer guaranteed returns?",
            })
            st.session_state.pending_hitl = {
                "response": (
                    "BNB Fixed Deposits lock in your interest rate at the time of booking, "
                    "so the rate you agreed to is paid at maturity regardless of market changes. "
                    "Current rates range from 5.5% p.a. (3 months) to 7.3% p.a. (5 years), "
                    "with an additional 0.5% for senior citizens.\n\n"
                    "WealthDesk | Bharat National Bank"
                ),
                "route_label": "Route: rates_agent | ⚠️ Revised",
            }
            st.rerun()


def _render_history() -> None:
    messages = st.session_state.get("messages", [])
    routes   = st.session_state.get("routes",   [])
    assistant_idx = 0
    for msg in messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
        if msg["role"] == "assistant":
            if assistant_idx < len(routes):
                st.caption(routes[assistant_idx])
            assistant_idx += 1


def _handle_hitl() -> bool:
    if "pending_hitl" not in st.session_state:
        return False

    pending = st.session_state.pending_hitl
    st.warning(
        "⚠️ **Compliance Review Required** — The Compliance Agent revised this response. "
        "Please review and approve before sending to the customer."
    )

    with st.form("hitl_approval"):
        edited = st.text_area(
            "Review and edit the response if needed:",
            value=pending["response"],
            height=220,
        )
        col1, col2 = st.columns(2)
        approved  = col1.form_submit_button("✅ Approve & Send", use_container_width=True)
        discarded = col2.form_submit_button("❌ Discard",         use_container_width=True)

    if approved:
        st.session_state.messages.append({"role": "assistant", "content": edited})
        st.session_state.routes.append(pending["route_label"])
        del st.session_state.pending_hitl
        st.rerun()
    elif discarded:
        st.session_state.messages.append({"role": "assistant", "content": SAFE_COMPLIANCE_RESPONSE})
        st.session_state.routes.append(pending["route_label"])
        del st.session_state.pending_hitl
        st.rerun()

    return True


def main() -> None:
    st.set_page_config(
        page_title="WealthDesk | Bharat National Bank",
        page_icon="🏦",
        layout="wide",
    )
    st.title("🏦 WealthDesk | Bharat National Bank")
    st.caption("AI-powered wealth assistant — Session 12b: Persistent Conversation Memory")

    _init_session()
    _sidebar()
    _render_history()

    hitl_active = _handle_hitl()

    if not hitl_active:
        prompt = st.chat_input("Ask about BNB deposits, home loans, or investment options…")
        if prompt:
            st.session_state.messages.append({"role": "user", "content": prompt})
            with st.chat_message("user"):
                st.markdown(prompt)

            with st.chat_message("assistant"):
                placeholder = st.empty()

            delay_ms = st.session_state.get("token_delay", 0)
            streamer = _StreamingState(placeholder, token_delay=delay_ms / 1000)
            _nodes._stream_callback = streamer
            try:
                result = st.session_state.graph.invoke(
                    build_input_state(prompt),
                    config=get_thread_config(st.session_state.thread_id),
                )
            finally:
                _nodes._stream_callback = None

            route_label = format_route_label(result)

            if needs_human_review(result):
                placeholder.empty()
                st.session_state.pending_hitl = {
                    "response":    result["response"],
                    "route_label": route_label,
                }
                st.rerun()
            elif result.get("compliance_status", "").startswith("FAIL"):
                placeholder.empty()
                st.session_state.messages.append({"role": "assistant", "content": SAFE_COMPLIANCE_RESPONSE})
                st.session_state.routes.append(route_label)
            else:
                placeholder.markdown(result["response"])
                st.caption(route_label)
                st.session_state.messages.append({"role": "assistant", "content": result["response"]})
                st.session_state.routes.append(route_label)


if __name__ == "__main__":
    main()
