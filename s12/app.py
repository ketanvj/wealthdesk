"""
s12/app.py
----------
WealthDesk Streamlit Chat UI

Wraps the Session 12 multi-agent graph in a browser-based chat interface.
Conversation history is preserved within the Streamlit session.

Run:
    streamlit run s12/app.py
"""

import sys
import uuid
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).parent / "solution"))
from wealthdesk.agent import build_graph

from langgraph.checkpoint.memory import MemorySaver


@st.cache_resource
def _get_graph():
    return build_graph(checkpointer=MemorySaver())


graph = _get_graph()

st.set_page_config(
    page_title="WealthDesk | BNB",
    page_icon="🏦",
    layout="centered",
)

st.title("WealthDesk")
st.caption("Your AI Banking Assistant | Bharat National Bank")

# Initialise session state
if "thread_id" not in st.session_state:
    st.session_state.thread_id = str(uuid.uuid4())
if "messages" not in st.session_state:
    st.session_state.messages = []

# Display chat history
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.write(msg["content"])
        if msg["role"] == "assistant" and msg.get("caption"):
            st.caption(msg["caption"])

# Chat input
if prompt := st.chat_input("Ask about BNB loans, FDs, or branch locations..."):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.write(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            result = graph.invoke(
                {
                    "customer_message":  prompt,
                    "response":          "",
                    "specialist":        "",
                    "retrieved_docs":    [],
                    "compliance_status": "",
                },
                config={"configurable": {"thread_id": st.session_state.thread_id}},
            )

        response     = result["response"]
        query_type   = result.get("query_type", "")
        specialist   = result.get("specialist", "")
        compliance   = result.get("compliance_status", "")
        docs         = result.get("retrieved_docs", [])

        st.write(response)

        caption_parts = []
        if query_type:
            caption_parts.append(f"Query: {query_type}")
        if specialist:
            caption_parts.append(f"Agent: {specialist}")
        if compliance:
            caption_parts.append(f"Compliance: {compliance}")
        if docs:
            caption_parts.append(f"RAG: {len(docs)} chunk(s)")
        caption = " · ".join(caption_parts)

        if caption:
            st.caption(caption)

    st.session_state.messages.append({
        "role":    "assistant",
        "content": response,
        "caption": caption,
    })

# Sidebar: session controls
with st.sidebar:
    st.header("Session")
    st.code(st.session_state.thread_id[:8] + "...", language=None)

    if st.button("New conversation"):
        st.session_state.thread_id = str(uuid.uuid4())
        st.session_state.messages  = []
        st.rerun()

    st.divider()
    st.markdown("**WealthDesk** is an AI assistant for Bharat National Bank.")
    st.markdown("Ask about:\n- Loan rates\n- FD rates\n- Branch locations\n- Banking policies")
