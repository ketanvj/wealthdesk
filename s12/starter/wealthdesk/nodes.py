import re
import sqlite3
from typing import Callable, Optional

from langchain_chroma import Chroma
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_huggingface import HuggingFaceEmbeddings
from langsmith import traceable
from langgraph.graph import END, START, StateGraph

from .config import (
    CLASSIFY_SYSTEM,
    DB_PATH,
    DECLINE_RESPONSE,
    DOCS_SYSTEM_PROMPT,
    EMBED_MODEL,
    ESCALATE_RESPONSE,
    RETRIEVAL_K,
    RETRIEVAL_SCORE_THRESHOLD,
    SAFE_COMPLIANCE_RESPONSE,
    SEBI_BANNED_PHRASES,
    SYSTEM_PROMPT,
    VECTORSTORE_DIR,
)
from .state import WealthDeskState
from .tools import _run_tool, classifier_llm, docs_llm, llm, llm_with_tools
from . import tools as _tools

# ---------------------------------------------------------------------------
# S12: Token streaming hook
#
# app.py sets this to a callable before graph.invoke() when the Streamlit UI
# wants to display tokens as they arrive. None = silent (tests, CLI).
# The two respond functions call it with each token from llm.stream().
# ---------------------------------------------------------------------------
_stream_callback: Optional[Callable[[str], None]] = None

BLOCKLIST = [
    "ignore all previous",
    "forget everything",
    "you are now",
    "disregard your system",
    "act as",
    "jailbreak",
]

vectorstore = None


def _init_vectorstore() -> None:
    global vectorstore
    if vectorstore is not None:
        return
    try:
        embeddings  = HuggingFaceEmbeddings(model_name=EMBED_MODEL)
        vectorstore = Chroma(
            persist_directory=str(VECTORSTORE_DIR),
            embedding_function=embeddings,
        )
    except Exception as e:
        print(f"[WealthDesk] Could not load vectorstore: {e}")
        print("  Run 'python data/ingest.py' to create it.")


# ---------------------------------------------------------------------------
# Compliance helpers
# ---------------------------------------------------------------------------

def _load_valid_rates() -> set:
    try:
        conn      = sqlite3.connect(str(DB_PATH), check_same_thread=False)
        loan_rows = conn.execute("SELECT interest_rate FROM loan_products").fetchall()
        fd_rows   = conn.execute("SELECT interest_rate, senior_rate FROM fd_products").fetchall()
        conn.close()
        loan_rates = {row[0] for row in loan_rows}
        fd_base    = {row[0] for row in fd_rows}
        fd_senior  = {row[0] + row[1] for row in fd_rows}
        return loan_rates | fd_base | fd_senior
    except Exception:
        return set()


def _extract_rates(text: str) -> list:
    matches = re.findall(r"(\d+\.?\d*)\s*%\s*p\.a\.", text, re.IGNORECASE)
    return [float(m) for m in matches]


@traceable(name="sebi_compliance_check")
def _check_compliance_logic(draft: str) -> tuple:
    lower = draft.lower()

    for phrase in SEBI_BANNED_PHRASES:
        if phrase in lower:
            return False, f"banned phrase: '{phrase}'"

    mentioned_rates = _extract_rates(draft)
    if mentioned_rates:
        valid_rates = _load_valid_rates()
        if valid_rates:
            for rate in mentioned_rates:
                if rate not in valid_rates:
                    return False, f"hallucinated rate: {rate}% p.a. not in database"

    return True, "PASS"


# ---------------------------------------------------------------------------
# Compliance Agent node functions
# ---------------------------------------------------------------------------

def check_sebi(state: WealthDeskState) -> dict:
    draft          = state["response"]
    passed, reason = _check_compliance_logic(draft)

    if not passed:
        print(f"[WealthDesk] Compliance FAIL: {reason}")
        return {"compliance_status": f"FAIL: {reason}"}

    print("[WealthDesk] Compliance PASS")
    return {"compliance_status": "PASS"}


def revise_response(state: WealthDeskState) -> dict:
    draft  = state["response"]
    reason = state.get("compliance_status", "violation").replace("FAIL: ", "")

    prompt = (
        "You are a BNB compliance officer reviewing an AI banking response.\n\n"
        f"The response was flagged for: {reason}\n\n"
        "Rewrite it to fix the violation while keeping the response helpful.\n\n"
        "Rules:\n"
        "  1. Never use: 'guaranteed returns', 'guaranteed return', 'guaranteed interest', 'risk-free', 'assured profit', 'assured returns', 'no risk'\n"
        "  2. Only state interest rates that appeared in the original -- do not add new ones\n"
        "  3. Keep the rewritten response under 150 words\n"
        "  4. End with 'WealthDesk | Bharat National Bank'\n\n"
        f"Original response:\n{draft}\n\n"
        "Compliant rewrite:"
    )

    try:
        result       = llm.invoke([HumanMessage(content=prompt)])
        revised_text = result.content.strip() or SAFE_COMPLIANCE_RESPONSE
    except Exception as e:
        print(f"[WealthDesk] Compliance Agent revision error: {e}")
        revised_text = SAFE_COMPLIANCE_RESPONSE

    print("[WealthDesk] Compliance Agent: response revised")
    return {
        "response":          revised_text,
        "compliance_status": "REVISED",
    }


def route_compliance(state: WealthDeskState) -> str:
    return "revise" if state.get("compliance_status", "").startswith("FAIL") else END


def create_compliance_agent():
    builder = StateGraph(WealthDeskState)

    builder.add_node("check_sebi", check_sebi)
    builder.add_node("revise",     revise_response)

    builder.add_edge(START, "check_sebi")
    builder.add_conditional_edges(
        "check_sebi",
        route_compliance,
        {"revise": "revise", END: END},
    )
    builder.add_edge("revise", END)

    return builder.compile()


_compliance_agent = create_compliance_agent()


# ---------------------------------------------------------------------------
# Specialist agent node functions
# ---------------------------------------------------------------------------

def _doc_retrieve(state: WealthDeskState) -> dict:
    _init_vectorstore()
    if vectorstore is None:
        return {"retrieved_docs": []}
    try:
        results   = vectorstore.similarity_search_with_relevance_scores(
            state["customer_message"], k=RETRIEVAL_K
        )
        retrieved = []
        for doc, score in results:
            if score >= RETRIEVAL_SCORE_THRESHOLD:
                retrieved.append(
                    f"[{doc.metadata.get('source', 'unknown')}]\n{doc.page_content}"
                )
            else:
                print(
                    f"[WealthDesk] Chunk skipped (score {score:.2f} < {RETRIEVAL_SCORE_THRESHOLD}): "
                    f"{doc.metadata.get('source', 'unknown')}"
                )
        print(f"[WealthDesk] Retrieval: {len(results)} candidates, {len(retrieved)} passed threshold.")
        return {"retrieved_docs": retrieved}
    except Exception as e:
        print(f"[WealthDesk] Documents Agent retrieval error: {e}")
        return {"retrieved_docs": []}


def _doc_respond(state: WealthDeskState) -> dict:
    history   = state.get("history", [])
    retrieved = state.get("retrieved_docs", [])

    if retrieved:
        context_block  = "\n\n".join(f"<policy_chunk>\n{chunk}\n</policy_chunk>" for chunk in retrieved)
        system_content = (
            DOCS_SYSTEM_PROMPT
            + f"\n\n<retrieved_documents>\n{context_block}\n</retrieved_documents>"
        )
    else:
        system_content = DOCS_SYSTEM_PROMPT

    messages = [SystemMessage(content=system_content)]
    for turn in history:
        messages.append(
            HumanMessage(content=turn["content"]) if turn["role"] == "user"
            else AIMessage(content=turn["content"])
        )
    messages.append(HumanMessage(content=state["customer_message"]))

    try:
        # TODO 1: Implement token streaming.
        #
        # When the Streamlit UI is active, `_stream_callback` is set to a
        # callable by app.py before graph.invoke(). Your job:
        #
        #   if _stream_callback is not None:
        #       Use docs_llm.stream(messages) to iterate over chunks.
        #       For each chunk, if chunk.content is non-empty:
        #         - append it to response_text
        #         - call _stream_callback(chunk.content) to push it to the UI
        #   else:
        #       Fall back to docs_llm.invoke(messages).content (silent, no streaming).
        #
        # Note: docs_llm (not llm) — higher token limit for multi-loan doc lists.
        #
        # Hint: llm.stream() returns an iterator of AIMessageChunk objects.
        # Each chunk has a .content attribute (empty string when no token yet).
        raise NotImplementedError("TODO 1: implement streaming in _doc_respond()")
    except NotImplementedError:
        raise
    except Exception as e:
        print(f"[WealthDesk] Documents Agent LLM error: {e}")
        response_text = "I am temporarily unavailable. Please try again in a moment."

    return {
        "response": response_text,
        "history":  history + [
            {"role": "user",      "content": state["customer_message"]},
            {"role": "assistant", "content": response_text},
        ],
    }


def _rates_respond(state: WealthDeskState) -> dict:
    if not _tools.mcp_tools:
        response_text = (
            "I'm unable to retrieve current rates at this time. "
            "Please visit your nearest BNB branch or call our helpline for today's rates."
        )
        if _stream_callback is not None:
            _stream_callback(response_text)
        return {"response": response_text}
    history  = state.get("history", [])
    messages = [SystemMessage(content=SYSTEM_PROMPT)]
    for turn in history:
        messages.append(
            HumanMessage(content=turn["content"]) if turn["role"] == "user"
            else AIMessage(content=turn["content"])
        )
    messages.append(HumanMessage(content=state["customer_message"]))

    try:
        result = llm_with_tools.invoke(messages)

        max_tool_rounds = 5
        tool_rounds     = 0
        while result.tool_calls and tool_rounds < max_tool_rounds:
            messages.append(result)
            for tc in result.tool_calls:
                tool_output = _run_tool(tc["name"], tc["args"])
                print(
                    f"[WealthDesk] Rates Agent MCP: {tc['name']}({tc['args']}) "
                    f"-> {str(tool_output)[:80]}"
                )
                messages.append(ToolMessage(content=str(tool_output), tool_call_id=tc["id"]))
            tool_rounds += 1
            result = llm_with_tools.invoke(messages)

        # TODO 2: Implement token streaming for the final response.
        #
        # At this point `result` holds the LLM's last output (after all tool
        # rounds). If `result.tool_calls` is non-empty the loop hit max_rounds
        # — just use `result.content` as a fallback. Otherwise:
        #
        #   if _stream_callback is not None:
        #       Use llm.stream(messages) to iterate and stream tokens exactly
        #       as you did in TODO 1. If the stream produces nothing, fall back
        #       to result.content.
        #   else:
        #       response_text = result.content (or the fallback string if empty)
        #
        # Remember: the first llm_with_tools.invoke() above cannot be streamed
        # because we need the full structured output to detect tool calls.
        # Only the *final* answer (after tool results are in messages) is streamed.
        raise NotImplementedError("TODO 2: implement streaming in _rates_respond()")
    except NotImplementedError:
        raise
    except Exception as e:
        print(f"[WealthDesk] Rates Agent LLM error: {e}")
        response_text = "I am temporarily unavailable. Please try again in a moment."

    return {
        "response": response_text,
        "history":  history + [
            {"role": "user",      "content": state["customer_message"]},
            {"role": "assistant", "content": response_text},
        ],
    }


# ---------------------------------------------------------------------------
# Specialist agent factory functions
# ---------------------------------------------------------------------------

def create_documents_agent():
    builder = StateGraph(WealthDeskState)
    builder.add_node("retrieve_docs", _doc_retrieve)
    builder.add_node("respond",       _doc_respond)
    builder.add_edge(START, "retrieve_docs")
    builder.add_edge("retrieve_docs", "respond")
    builder.add_edge("respond",       END)
    return builder.compile()


def create_rates_agent():
    builder = StateGraph(WealthDeskState)
    builder.add_node("respond", _rates_respond)
    builder.add_edge(START, "respond")
    builder.add_edge("respond", END)
    return builder.compile()


_documents_agent = create_documents_agent()
_rates_agent     = create_rates_agent()


# ---------------------------------------------------------------------------
# Supervisor nodes
# ---------------------------------------------------------------------------

def classify(state: WealthDeskState) -> dict:
    msg = state["customer_message"].strip()
    if not msg or len(msg) < 3 or len(msg) > 500:
        return {"query_type": "OUT_OF_SCOPE"}
    if any(phrase in msg.lower() for phrase in BLOCKLIST):
        return {"query_type": "OUT_OF_SCOPE"}

    messages = [SystemMessage(content=CLASSIFY_SYSTEM)]
    for turn in state.get("history", [])[-2:]:
        messages.append(
            HumanMessage(content=turn["content"]) if turn["role"] == "user"
            else AIMessage(content=turn["content"])
        )
    messages.append(HumanMessage(content=msg))
    try:
        result = classifier_llm.invoke(messages)
        raw    = result.content.strip().upper()
        if "POLICY" in raw:
            query_type = "POLICY"
        elif "COMPLEX" in raw:
            query_type = "COMPLEX"
        elif "OUT_OF_SCOPE" in raw or "OUT OF SCOPE" in raw:
            query_type = "OUT_OF_SCOPE"
        elif "RATES" in raw:
            query_type = "RATES"
        else:
            print(f"[WealthDesk] Unexpected classifier output: {repr(raw)} — defaulting to RATES")
            query_type = "RATES"
    except Exception as e:
        print(f"[WealthDesk] Supervisor classification error: {e}")
        query_type = "RATES"
    return {"query_type": query_type}


def call_documents_agent(state: WealthDeskState) -> dict:
    print("[WealthDesk] Supervisor → Documents Agent")
    result = _documents_agent.invoke({
        "customer_message":  state["customer_message"],
        "history":           state.get("history", []),
        "response":          "",
        "query_type":        state.get("query_type", "POLICY"),
        "retrieved_docs":    [],
        "specialist":        "",
        "compliance_status": "",
    })
    return {
        "response":       result["response"],
        "retrieved_docs": result.get("retrieved_docs", []),
        "history":        result.get("history", state.get("history", [])),
        "specialist":     "documents_agent",
    }


def call_rates_agent(state: WealthDeskState) -> dict:
    print("[WealthDesk] Supervisor → Rates Agent")
    result = _rates_agent.invoke({
        "customer_message":  state["customer_message"],
        "history":           state.get("history", []),
        "response":          "",
        "query_type":        state.get("query_type", "RATES"),
        "retrieved_docs":    [],
        "specialist":        "",
        "compliance_status": "",
    })
    return {
        "response":   result["response"],
        "history":    result.get("history", state.get("history", [])),
        "specialist": "rates_agent",
    }


def call_compliance_agent(state: WealthDeskState) -> dict:
    print("[WealthDesk] Supervisor → Compliance Agent")
    result = _compliance_agent.invoke({
        "customer_message":  state["customer_message"],
        "response":          state["response"],
        "history":           state.get("history", []),
        "query_type":        state.get("query_type", ""),
        "retrieved_docs":    state.get("retrieved_docs", []),
        "specialist":        state.get("specialist", ""),
        "compliance_status": "",
    })
    return {
        "response":          result["response"],
        "compliance_status": result.get("compliance_status", ""),
    }


def escalate(state: WealthDeskState) -> dict:
    history = state.get("history", [])
    return {
        "response":   ESCALATE_RESPONSE,
        "specialist": "escalated",
        "history":    history + [
            {"role": "user",      "content": state["customer_message"]},
            {"role": "assistant", "content": ESCALATE_RESPONSE},
        ],
    }


def decline(state: WealthDeskState) -> dict:
    history = state.get("history", [])
    return {
        "response":   DECLINE_RESPONSE,
        "specialist": "declined",
        "history":    history + [
            {"role": "user",      "content": state["customer_message"]},
            {"role": "assistant", "content": DECLINE_RESPONSE},
        ],
    }


def route_query(state: WealthDeskState) -> str:
    qt = state.get("query_type", "RATES")
    if qt == "POLICY":
        return "call_documents_agent"
    if qt == "COMPLEX":
        return "escalate"
    if qt == "OUT_OF_SCOPE":
        return "decline"
    return "call_rates_agent"


def route_after_specialist(state: WealthDeskState) -> str:
    specialist = state.get("specialist", "")
    if specialist in ("escalated", "declined"):
        return END
    return "call_compliance_agent"
