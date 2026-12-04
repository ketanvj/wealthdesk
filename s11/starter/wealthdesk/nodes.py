"""
wealthdesk/nodes.py  (starter)
-------------------------------
Session 11: Multi-Agent Architecture Part 2 — Compliance Agent.

Add a Compliance Agent sub-graph that runs after every specialist response.
It checks for SEBI-banned phrases and hallucinated rates, and rewrites the
response if any violation is found.

5 TODOs in this file + 1 TODO in agent.py = 6 total for this session:

  TODO 1 — _check_compliance_logic()   core SEBI check (banned phrases + rate validation)
  TODO 2 — check_sebi()                compliance node: runs the check, sets compliance_status
  TODO 3 — revise_response()           compliance node: LLM rewrites the failing response
  TODO 4 — create_compliance_agent()   build the compliance sub-graph
  TODO 5 — call_compliance_agent()     supervisor node: delegates to compliance agent

  (TODO 6 is in agent.py — wire compliance into the supervisor graph)

IMPORTANT: TODO 4 must be done before TODO 5 is testable.
_compliance_agent = create_compliance_agent() runs at module import time.
If create_compliance_agent() raises NotImplementedError, the entire module
fails to import — which blocks TODO 5 and agent.py.

Quick self-test after each milestone:
  # After TODO 1 + 2:
  python -c "
  import sys; sys.path.insert(0, '.')
  from wealthdesk.nodes import _check_compliance_logic
  ok, msg = _check_compliance_logic('This FD has guaranteed returns of 7.1% p.a.')
  print('FAIL expected:', not ok, msg)
  ok, msg = _check_compliance_logic('The home loan rate is 8.5% p.a.')
  print('PASS expected:', ok, msg)"

  # After all 6 TODOs:
  python -m wealthdesk.agent   # from s11/starter/
"""
import re
import sqlite3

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

vectorstore = None

BLOCKLIST = [
    "ignore all previous",
    "forget everything",
    "you are now",
    "disregard your system",
    "act as",
    "jailbreak",
]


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
# Compliance helpers (PROVIDED — read these, do not modify)
# ---------------------------------------------------------------------------

def _load_valid_rates() -> set:
    # Reads SQLite directly (not via MCP) because compliance needs every valid
    # rate as a set of floats for comparison — the MCP server returns a string.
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
        return set()   # fail open — don't block responses if DB is unreachable


def _extract_rates(text: str) -> list:
    # Extracts percentages that are explicitly labelled "p.a." (rate claims only).
    # "80% LTV" or "50% off" won't match — the p.a. suffix is the discriminator.
    matches = re.findall(r"(\d+\.?\d*)\s*%\s*p\.a\.", text, re.IGNORECASE)
    return [float(m) for m in matches]


# ---------------------------------------------------------------------------
# TODO 1 of 5 — implement _check_compliance_logic(draft)
# ---------------------------------------------------------------------------
# Core compliance check. Returns (passed: bool, reason: str).
#
# Two checks in order:
#
#   Check A — Banned phrases:
#     For each phrase in SEBI_BANNED_PHRASES, check if it appears in the
#     lowercased draft. Return (False, f"banned phrase: '{phrase}'") on the
#     first match.
#     WHY lowercase: "Guaranteed Returns" and "guaranteed returns" are equally
#     illegal. The LLM often capitalises the first word of a sentence.
#
#   Check B — Hallucinated rates:
#     Call _extract_rates(draft) to get a list of floats.
#     If the response mentions any rates:
#       Call _load_valid_rates() to get the set of DB-sourced rates.
#       If the DB returned rates (non-empty set):
#         For each mentioned rate, if it is NOT in valid_rates:
#           return (False, f"hallucinated rate: {rate}% p.a. not in database")
#
#   If both checks pass: return (True, "PASS")
#
#   Add the @traceable(name="sebi_compliance_check") decorator so LangSmith
#   traces show this function as a named span.
# ---------------------------------------------------------------------------

@traceable(name="sebi_compliance_check")
def _check_compliance_logic(draft: str) -> tuple:
    """Return (True, 'PASS') or (False, reason) for a draft response."""
    # TODO 1: implement banned-phrase check + hallucinated-rate check
    raise NotImplementedError("TODO 1: implement _check_compliance_logic()")


# ---------------------------------------------------------------------------
# TODO 2 of 5 — implement check_sebi(state)
# ---------------------------------------------------------------------------
# Compliance Agent node 1 of 2: run _check_compliance_logic on the draft.
#
# Shape:
#   def check_sebi(state: WealthDeskState) -> dict:
#       draft          = state["response"]
#       passed, reason = _check_compliance_logic(draft)
#       if not passed:
#           print(f"[WealthDesk] Compliance FAIL: {reason}")
#           return {"compliance_status": f"FAIL: {reason}"}
#       print("[WealthDesk] Compliance PASS")
#       return {"compliance_status": "PASS"}
#
# WHY return only compliance_status (not response)?
#   On PASS the response is unchanged — returning it here would be redundant.
#   On FAIL the response is not changed yet — that's TODO 3's job.
#   Keeping each node's return dict minimal makes state flow easier to trace.
# ---------------------------------------------------------------------------

def check_sebi(state: WealthDeskState) -> dict:
    """Compliance Agent node 1: check the draft for SEBI violations."""
    # TODO 2: call _check_compliance_logic, return compliance_status
    raise NotImplementedError("TODO 2: implement check_sebi()")


# ---------------------------------------------------------------------------
# TODO 3 of 5 — implement revise_response(state)
# ---------------------------------------------------------------------------
# Compliance Agent node 2 of 2: rewrite the response to fix the violation.
# Only runs when route_compliance() returns "revise" (compliance_status starts
# with "FAIL").
#
# Key parts:
#   reason = state.get("compliance_status", "violation").replace("FAIL: ", "")
#   Build a prompt that:
#     - Sets the LLM's role ("You are a BNB compliance officer...")
#     - Includes the violation reason
#     - Lists rules (no banned phrases, no new rates, word limit, BNB sign-off)
#     - Appends the original draft
#     - Asks for a "Compliant rewrite:"
#   Call llm.invoke([HumanMessage(content=prompt)])
#   Return:
#     {"response": revised_text, "compliance_status": "REVISED"}
#   On LLM error: use SAFE_COMPLIANCE_RESPONSE as fallback.
# ---------------------------------------------------------------------------

def revise_response(state: WealthDeskState) -> dict:
    """Compliance Agent node 2: rewrite a failing response to remove violations."""
    # TODO 3: build prompt, call llm, return revised response + REVISED status
    raise NotImplementedError("TODO 3: implement revise_response()")


# ---------------------------------------------------------------------------
# route_compliance (PROVIDED — no TODO)
# ---------------------------------------------------------------------------

def route_compliance(state: WealthDeskState) -> str:
    """Route to 'revise' if compliance failed; otherwise exit the sub-graph."""
    return "revise" if state.get("compliance_status", "").startswith("FAIL") else END


# ---------------------------------------------------------------------------
# TODO 4 of 5 — implement create_compliance_agent()
# ---------------------------------------------------------------------------
# Build the Compliance Agent as a compiled sub-graph.
# Two nodes: check_sebi → (conditional) → revise OR END
#
# Shape:
#   builder = StateGraph(WealthDeskState)
#   builder.add_node("check_sebi", check_sebi)
#   builder.add_node("revise",     revise_response)
#   builder.add_edge(START, "check_sebi")
#   builder.add_conditional_edges(
#       "check_sebi",
#       route_compliance,
#       {"revise": "revise", END: END},   ← explicit dict required for Studio
#   )
#   builder.add_edge("revise", END)
#   return builder.compile()
#
# WHY {END: END} in add_conditional_edges?
#   Without the explicit path map, LangGraph Studio cannot draw the routing
#   arrows — it needs to know all possible destinations at graph-build time.
#   The key END refers to the string returned by route_compliance(); the value
#   END is the graph's terminal node.
# ---------------------------------------------------------------------------

def create_compliance_agent():
    """Return a compiled Compliance Agent sub-graph (check_sebi → revise/END)."""
    # TODO 4: build StateGraph, add nodes, add conditional edges, compile()
    raise NotImplementedError("TODO 4: implement create_compliance_agent()")


# Module-level instance — built once at import time.
# If TODO 4 raises, this line raises too — fix TODO 4 first.
_compliance_agent = create_compliance_agent()


# ---------------------------------------------------------------------------
# Specialist agent node functions (PROVIDED — identical to S10)
# ---------------------------------------------------------------------------

def _doc_retrieve(state: WealthDeskState) -> dict:
    """Documents Agent node 1 of 2: retrieve relevant policy chunks from ChromaDB."""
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
    """Documents Agent node 2 of 2: generate answer using RAG context."""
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
        result        = docs_llm.invoke(messages)
        response_text = result.content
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
    """Rates Agent node: answer using MCP tool calls for live rate/branch data."""
    if not _tools.mcp_tools:
        return {
            "response": (
                "I'm unable to retrieve current rates at this time. "
                "Please visit your nearest BNB branch or call our helpline for today's rates."
            )
        }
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

        if result.invalid_tool_calls:
            for itc in result.invalid_tool_calls:
                print(f"[WealthDesk] Invalid tool call ignored: {itc.get('name', 'unknown')} — {itc.get('error', 'parse error')}")

        # while (not if) handles multi-round tool calling.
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

        response_text = result.content or "I am temporarily unavailable. Please try again in a moment."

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
# Specialist agent factory functions (PROVIDED — identical to S10)
# ---------------------------------------------------------------------------

def create_documents_agent():
    """Return a compiled Documents Agent sub-graph (retrieve_docs → respond → END)."""
    builder = StateGraph(WealthDeskState)
    builder.add_node("retrieve_docs", _doc_retrieve)
    builder.add_node("respond",       _doc_respond)
    builder.add_edge(START, "retrieve_docs")
    builder.add_edge("retrieve_docs", "respond")
    builder.add_edge("respond",       END)
    return builder.compile()


def create_rates_agent():
    """Return a compiled Rates Agent sub-graph (respond → END)."""
    builder = StateGraph(WealthDeskState)
    builder.add_node("respond", _rates_respond)
    builder.add_edge(START, "respond")
    builder.add_edge("respond", END)
    return builder.compile()


_documents_agent = create_documents_agent()
_rates_agent     = create_rates_agent()


# ---------------------------------------------------------------------------
# Supervisor nodes (PROVIDED — identical to S10 except call_compliance_agent)
# ---------------------------------------------------------------------------

def classify(state: WealthDeskState) -> dict:
    """4-category classifier: RATES | POLICY | COMPLEX | OUT_OF_SCOPE."""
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
    """Supervisor node: delegate POLICY query to Documents Agent sub-graph."""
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
    """Supervisor node: delegate RATES query to Rates Agent sub-graph."""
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


# ---------------------------------------------------------------------------
# TODO 5 of 5 — implement call_compliance_agent(state)
# ---------------------------------------------------------------------------
# Supervisor node: delegate to the Compliance Agent sub-graph.
# Called after every specialist (Documents Agent or Rates Agent) response.
#
# Key rules:
#   1. Pass the CURRENT response from state — that's what compliance checks.
#   2. Reset compliance_status: "" so stale FAIL from a previous turn doesn't
#      carry forward.
#   3. Return the (possibly revised) response + compliance_status.
#      Do NOT update history here — the specialist already did that.
#
# Shape:
#   print("[WealthDesk] Supervisor → Compliance Agent")
#   result = _compliance_agent.invoke({
#       "customer_message":  state["customer_message"],
#       "response":          state["response"],        ← pass the draft
#       "history":           state.get("history", []),
#       "query_type":        state.get("query_type", ""),
#       "retrieved_docs":    state.get("retrieved_docs", []),
#       "specialist":        state.get("specialist", ""),
#       "compliance_status": "",                       ← always reset
#   })
#   return {
#       "response":          result["response"],
#       "compliance_status": result.get("compliance_status", "PASS"),
#   }
# ---------------------------------------------------------------------------

def call_compliance_agent(state: WealthDeskState) -> dict:
    """Supervisor node: run the Compliance Agent sub-graph on the specialist's draft."""
    # TODO 5: invoke _compliance_agent, return response + compliance_status
    raise NotImplementedError("TODO 5: implement call_compliance_agent()")


def escalate(state: WealthDeskState) -> dict:
    new_history = state.get("history", []) + [
        {"role": "user",      "content": state["customer_message"]},
        {"role": "assistant", "content": ESCALATE_RESPONSE},
    ]
    return {"response": ESCALATE_RESPONSE, "history": new_history, "specialist": "escalated"}


def decline(state: WealthDeskState) -> dict:
    new_history = state.get("history", []) + [
        {"role": "user",      "content": state["customer_message"]},
        {"role": "assistant", "content": DECLINE_RESPONSE},
    ]
    return {"response": DECLINE_RESPONSE, "history": new_history, "specialist": "declined"}


def route_supervisor(state: WealthDeskState) -> str:
    qt = state.get("query_type", "RATES")
    if qt == "POLICY":
        return "call_documents_agent"
    if qt == "COMPLEX":
        return "escalate"
    if qt == "OUT_OF_SCOPE":
        return "decline"
    return "call_rates_agent"
