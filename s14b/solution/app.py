"""
app.py
------
Streamlit chat UI for WealthDesk — Bharat National Bank's AI wealth assistant.

Session 14b: Streamlit Cloud Deployment.

S13 used MCP (subprocess + stdio) for rates/branch tools. That pattern
fails on Streamlit Cloud because Streamlit owns the asyncio event loop
and asyncio.run() raises RuntimeError inside a running loop.

S14b replaces MCP with StructuredTools backed by direct SQLite reads —
same LLM tool-calling interface, no subprocess, no asyncio conflict.

Run:
    streamlit run app.py   (from inside s14b/solution/)
Streamlit Cloud entry point: s14b/solution/app.py
"""
import sys
import time
from pathlib import Path
from uuid import uuid4

import streamlit as st
import streamlit.components.v1 as _components
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).parent))
load_dotenv()

from wealthdesk.agent import build_graph                    # noqa: E402
from wealthdesk.config import SAFE_COMPLIANCE_RESPONSE      # noqa: E402
import wealthdesk.nodes as _nodes                           # noqa: E402


# ---------------------------------------------------------------------------
# Token streaming — bridges llm.stream() in nodes.py to the Streamlit UI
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
# Helper functions (pure, testable -- no Streamlit calls)
# ---------------------------------------------------------------------------

def build_input_state(message: str) -> dict:
    """Return the initial state dict for graph.invoke()."""
    return {
        "customer_message":  message,
        "response":          "",
        "specialist":        "",
        "retrieved_docs":    [],
        "compliance_status": "",
        "blocked_reason":    "",
        "llamaguard_score":  -1.0,
    }


def get_thread_config(thread_id: str) -> dict:
    """Return the LangGraph thread config dict."""
    return {"configurable": {"thread_id": thread_id}}


def compliance_badge(status: str) -> str:
    """Return a short human-readable badge for the compliance status."""
    if status == "PASS":
        return "✅ Compliant"
    if status == "REVISED":
        return "⚠️ Revised"
    if status.startswith("FAIL"):
        return "❌ Violation"
    return ""


def guard_badge(blocked_reason: str, llamaguard_score: float = -1.0) -> str:
    """Return a guard status badge, including LlamaGuard score when available."""
    if blocked_reason == "pii":
        return "🔒 Blocked (PII)"
    if blocked_reason == "llamaguard":
        score_str = f" · score {llamaguard_score:.4f}" if llamaguard_score >= 0 else ""
        return f"🤖 Blocked (jailbreak — Prompt Guard{score_str})"
    if blocked_reason:
        return "🛡️ Blocked (injection — regex)"
    return ""


def needs_human_review(result: dict) -> bool:
    """Return True when the Compliance Agent revised the response."""
    return result.get("compliance_status", "") == "REVISED"


def format_route_label(result: dict) -> str:
    """Return a one-line route summary for display as a caption."""
    blocked_r = result.get("blocked_reason", "")
    if blocked_r:
        score = result.get("llamaguard_score", -1.0)
        return f"Guard: {guard_badge(blocked_r, score)}"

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
        from langgraph.checkpoint.memory import MemorySaver
        st.session_state.graph     = build_graph(checkpointer=MemorySaver())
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
            "- **Guard** — blocks injections & PII *(new in S13)*\n"
            "- **Supervisor** — classifies clean queries\n"
            "- **Documents Agent** — policy & document queries\n"
            "- **Rates Agent** — rates, branch info\n"
            "- **Compliance Agent** — SEBI rules check\n"
            "- **Human-in-the-Loop** — reviews revisions"
        )

        st.divider()
        st.subheader("Demo settings")
        st.session_state["token_delay"] = st.slider(
            "Token delay (ms)",
            min_value=0, max_value=100, value=st.session_state.get("token_delay", 0),
            step=5,
            help="Slow down token streaming so the cursor effect is visible. 0 = full speed.",
        )


def _scroll_to_bottom() -> None:
    _components.html(
        """<script>
            window.parent.document
                .querySelector('[data-testid="stMain"]')
                .scrollTo(0, 999999);
        </script>""",
        height=0,
        scrolling=False,
    )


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
    if messages:
        _scroll_to_bottom()


def _handle_hitl() -> bool:
    """Render compliance-revision approval form if active. Returns True while blocking."""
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
    st.caption("AI-powered wealth assistant — Session 14b: Streamlit Cloud Deployment")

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
            streamer  = _StreamingState(placeholder, token_delay=delay_ms / 1000)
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
