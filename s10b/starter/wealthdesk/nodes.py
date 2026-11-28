"""
wealthdesk/nodes.py  —  S10B starter
--------------------------------------
The S10 foundation is already implemented below (you wrote this in S10).
Your task: implement the four S10B additions marked TODO 2–5.
"""
from langchain_chroma import Chroma
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_huggingface import HuggingFaceEmbeddings
from langgraph.graph import END, StateGraph

from .config import (
    CLASSIFY_COMPOUND_SYSTEM,
    DECLINE_RESPONSE,
    DECOMPOSE_SYSTEM,
    DOCS_SYSTEM_PROMPT,
    EMBED_MODEL,
    ESCALATE_RESPONSE,
    RETRIEVAL_K,
    RETRIEVAL_SCORE_THRESHOLD,
    SYNTHESIS_SYSTEM,
    SYSTEM_PROMPT,
    VECTORSTORE_DIR,
)
from .state import WealthDeskState, WealthDeskSplitterState
from .tools import _run_tool, classifier_llm, llm, llm_with_tools

# ---------------------------------------------------------------------------
# S10 foundation — already implemented, do not modify
# ---------------------------------------------------------------------------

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
        response_text = llm.invoke(messages).content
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


def create_documents_agent():
    builder = StateGraph(WealthDeskState)
    builder.add_node("retrieve_docs", _doc_retrieve)
    builder.add_node("respond",       _doc_respond)
    builder.set_entry_point("retrieve_docs")
    builder.add_edge("retrieve_docs", "respond")
    builder.add_edge("respond",       END)
    return builder.compile()


def create_rates_agent():
    builder = StateGraph(WealthDeskState)
    builder.add_node("respond", _rates_respond)
    builder.set_entry_point("respond")
    builder.add_edge("respond", END)
    return builder.compile()


_documents_agent = create_documents_agent()
_rates_agent     = create_rates_agent()


def call_documents_agent(state: WealthDeskSplitterState) -> dict:
    print("[WealthDesk] Supervisor → Documents Agent")
    result = _documents_agent.invoke({
        "customer_message": state["customer_message"],
        "history":          state.get("history", []),
        "response":         "",
        "query_type":       state.get("query_type", "POLICY"),
        "retrieved_docs":   [],
        "specialist":       "",
    })
    return {
        "response":       result["response"],
        "retrieved_docs": result.get("retrieved_docs", []),
        "history":        result.get("history", state.get("history", [])),
        "specialist":     "documents_agent",
    }


def call_rates_agent(state: WealthDeskSplitterState) -> dict:
    print("[WealthDesk] Supervisor → Rates Agent")
    result = _rates_agent.invoke({
        "customer_message": state["customer_message"],
        "history":          state.get("history", []),
        "response":         "",
        "query_type":       state.get("query_type", "RATES"),
        "retrieved_docs":   [],
        "specialist":       "",
    })
    return {
        "response":   result["response"],
        "history":    result.get("history", state.get("history", [])),
        "specialist": "rates_agent",
    }


def escalate(state: WealthDeskSplitterState) -> dict:
    new_history = state.get("history", []) + [
        {"role": "user",      "content": state["customer_message"]},
        {"role": "assistant", "content": ESCALATE_RESPONSE},
    ]
    return {"response": ESCALATE_RESPONSE, "history": new_history, "specialist": "escalated"}


def decline(state: WealthDeskSplitterState) -> dict:
    new_history = state.get("history", []) + [
        {"role": "user",      "content": state["customer_message"]},
        {"role": "assistant", "content": DECLINE_RESPONSE},
    ]
    return {"response": DECLINE_RESPONSE, "history": new_history, "specialist": "declined"}


# ---------------------------------------------------------------------------
# TODO 2 of 6 — classify_compound()
# ---------------------------------------------------------------------------
# Replaces S10's classify(). Uses CLASSIFY_COMPOUND_SYSTEM from config.py.
#
# Logic:
#   1. Build messages: system prompt + last 2 history turns + customer_message
#   2. Invoke classifier_llm
#   3. Parse the response — it may be "RATES", "POLICY", or "RATES,POLICY"
#   4. Split on "," and filter to valid labels: {"RATES", "POLICY", "COMPLEX", "OUT_OF_SCOPE"}
#   5. If multiple valid labels → query_type = "COMPOUND", intents = [label1, label2]
#   6. If single label → query_type = that label, intents = [that label]
#   7. Fallback to ["RATES"] on any error
#
# Return: {"query_type": str, "intents": list[str]}
# ---------------------------------------------------------------------------
def classify_compound(state: WealthDeskSplitterState) -> dict:
    raise NotImplementedError("TODO 2: implement classify_compound()")


# ---------------------------------------------------------------------------
# TODO 3 of 6 — _decompose()
# ---------------------------------------------------------------------------
# Splits a compound customer question into one focused sub-question per intent.
# Uses DECOMPOSE_SYSTEM from config.py.
#
# Why this matters: without decomposition, the Rates Agent receives the full
# compound question ("rates AND documents?") and tries to call fetch_documents
# (non-existent) → Groq 400 error.
#
# Logic:
#   1. Invoke classifier_llm with DECOMPOSE_SYSTEM + the customer_message
#   2. Parse the response — expect lines like:
#        RATES: What is the home loan rate?
#        POLICY: What documents are required?
#   3. Build a dict: {intent: focused_question}
#   4. For any intent not returned by the LLM, fall back to the original message
#   5. On any exception, return {intent: customer_message} for all intents
#
# Signature: def _decompose(customer_message: str, intents: list[str]) -> dict[str, str]
# ---------------------------------------------------------------------------
def _decompose(customer_message: str, intents: list[str]) -> dict[str, str]:
    raise NotImplementedError("TODO 3: implement _decompose()")


# ---------------------------------------------------------------------------
# TODO 4 of 6 — split_query()
# ---------------------------------------------------------------------------
# Orchestrates the compound path: decompose → invoke each specialist.
#
# Logic:
#   1. Call _decompose(state["customer_message"], state["intents"])
#      → returns {intent: focused_question}
#   2. For each intent in state["intents"]:
#      - If "RATES":  invoke _rates_agent with the focused RATES question
#      - If "POLICY": invoke _documents_agent with the focused POLICY question
#   3. Collect {"specialist": str, "response": str} into sub_responses
#   4. Collect retrieved_docs from the Documents Agent result
#
# Return: {"sub_responses": list, "retrieved_docs": list, "specialist": "compound"}
#
# Hint — how to invoke a specialist sub-graph:
#   result = _rates_agent.invoke({
#       "customer_message": focused_message,
#       "history":          history,
#       "response":         "",
#       "query_type":       "RATES",
#       "retrieved_docs":   [],
#       "specialist":       "",
#   })
# ---------------------------------------------------------------------------
def split_query(state: WealthDeskSplitterState) -> dict:
    raise NotImplementedError("TODO 4: implement split_query()")


# ---------------------------------------------------------------------------
# TODO 5 of 6 — synthesize()
# ---------------------------------------------------------------------------
# Merges two specialist responses into one coherent answer.
# Uses SYNTHESIS_SYSTEM from config.py.
#
# Logic:
#   1. Get sub_responses from state
#   2. If empty → use ESCALATE_RESPONSE as fallback
#   3. If only one response → return it directly (no synthesis needed)
#   4. If two responses → join them as labelled blocks and invoke llm with
#      SYNTHESIS_SYSTEM + the customer_message + both blocks
#   5. Update history with user message + synthesized response
#
# Return: {"response": str, "history": list}
# ---------------------------------------------------------------------------
def synthesize(state: WealthDeskSplitterState) -> dict:
    raise NotImplementedError("TODO 5: implement synthesize()")


def route_supervisor_compound(state: WealthDeskSplitterState) -> str:
    qt = state.get("query_type", "RATES")
    if qt == "COMPOUND":      return "split_query"
    if qt == "POLICY":        return "call_documents_agent"
    if qt == "COMPLEX":       return "escalate"
    if qt == "OUT_OF_SCOPE":  return "decline"
    return "call_rates_agent"
