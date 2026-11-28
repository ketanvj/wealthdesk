"""
s10b/tests/test_s10b.py
------------------------
Tests for Session 10B: Query Splitter — Compound Queries.

Run with:
    pytest s10b/tests/ -v

All tests mock the LLM, vectorstore, and MCP tools — no real Groq or ChromaDB calls.

Test groups:
  TestState              -- WealthDeskSplitterState has intents + sub_responses fields
  TestClassifyCompound   -- detects COMPOUND, single intents, handles LLM errors
  TestDecompose          -- parses two-line output; falls back on malformed response
  TestRouting            -- route_supervisor_compound maps all 5 categories correctly
  TestSplitQuery         -- invokes both specialists; collects sub_responses
  TestSynthesize         -- merges via LLM; handles 0/1 sub_response edge cases
  TestGraph              -- build_graph compiles; has all nodes; COMPOUND path works
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

SOLUTION_DIR = Path(__file__).parent.parent / "solution"
for _k in list(sys.modules):
    if _k == "wealthdesk" or _k.startswith("wealthdesk."):
        sys.modules.pop(_k)
sys.path.insert(0, str(SOLUTION_DIR))

from wealthdesk.state import WealthDeskSplitterState  # noqa: E402
import wealthdesk.nodes as _nodes                     # noqa: E402
from wealthdesk.nodes import (                        # noqa: E402
    classify_compound,
    _decompose,
    route_supervisor_compound,
    split_query,
    synthesize,
    escalate,
    decline,
)
from wealthdesk.agent import build_graph              # noqa: E402


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _state(**kwargs) -> WealthDeskSplitterState:
    base = {
        "customer_message": "test",
        "response":         "",
        "history":          [],
        "query_type":       "",
        "retrieved_docs":   [],
        "specialist":       "",
        "intents":          [],
        "sub_responses":    [],
    }
    base.update(kwargs)
    return base


# ---------------------------------------------------------------------------
# TestState
# ---------------------------------------------------------------------------

class TestState:
    def test_state_has_intents_field(self):
        s = _state(intents=["RATES", "POLICY"])
        assert s["intents"] == ["RATES", "POLICY"]

    def test_state_has_sub_responses_field(self):
        s = _state(sub_responses=[{"specialist": "rates_agent", "response": "8.5%"}])
        assert len(s["sub_responses"]) == 1

    def test_intents_accepts_empty_list(self):
        s = _state(intents=[])
        assert s["intents"] == []

    def test_sub_responses_accepts_empty_list(self):
        s = _state(sub_responses=[])
        assert s["sub_responses"] == []

    def test_state_has_all_base_fields(self):
        s = _state()
        for field in ("customer_message", "response", "history",
                      "query_type", "retrieved_docs", "specialist",
                      "intents", "sub_responses"):
            assert field in s


# ---------------------------------------------------------------------------
# TestClassifyCompound
# ---------------------------------------------------------------------------

class TestClassifyCompound:
    def test_compound_query_returns_compound(self):
        with patch.object(_nodes, "classifier_llm") as mock:
            mock.invoke.return_value = MagicMock(content="RATES,POLICY")
            result = classify_compound(_state(customer_message="rates and docs?"))
        assert result["query_type"] == "COMPOUND"
        assert set(result["intents"]) == {"RATES", "POLICY"}

    def test_single_rates_query(self):
        with patch.object(_nodes, "classifier_llm") as mock:
            mock.invoke.return_value = MagicMock(content="RATES")
            result = classify_compound(_state(customer_message="What is the home loan rate?"))
        assert result["query_type"] == "RATES"
        assert result["intents"] == ["RATES"]

    def test_single_policy_query(self):
        with patch.object(_nodes, "classifier_llm") as mock:
            mock.invoke.return_value = MagicMock(content="POLICY")
            result = classify_compound(_state(customer_message="What documents do I need?"))
        assert result["query_type"] == "POLICY"
        assert result["intents"] == ["POLICY"]

    def test_complex_query(self):
        with patch.object(_nodes, "classifier_llm") as mock:
            mock.invoke.return_value = MagicMock(content="COMPLEX")
            result = classify_compound(_state(customer_message="Should I take a loan?"))
        assert result["query_type"] == "COMPLEX"

    def test_out_of_scope_query(self):
        with patch.object(_nodes, "classifier_llm") as mock:
            mock.invoke.return_value = MagicMock(content="OUT_OF_SCOPE")
            result = classify_compound(_state(customer_message="Who won the World Cup?"))
        assert result["query_type"] == "OUT_OF_SCOPE"

    def test_invalid_response_defaults_to_rates(self):
        with patch.object(_nodes, "classifier_llm") as mock:
            mock.invoke.return_value = MagicMock(content="BANANA")
            result = classify_compound(_state(customer_message="test"))
        assert result["query_type"] == "RATES"

    def test_llm_error_defaults_to_rates(self):
        with patch.object(_nodes, "classifier_llm") as mock:
            mock.invoke.side_effect = Exception("API error")
            result = classify_compound(_state(customer_message="test"))
        assert result["query_type"] == "RATES"

    def test_compound_requires_two_valid_intents(self):
        with patch.object(_nodes, "classifier_llm") as mock:
            mock.invoke.return_value = MagicMock(content="RATES,BANANA")
            result = classify_compound(_state(customer_message="test"))
        # Only RATES is valid — single intent, not COMPOUND
        assert result["query_type"] == "RATES"
        assert result["intents"] == ["RATES"]


# ---------------------------------------------------------------------------
# TestDecompose
# ---------------------------------------------------------------------------

class TestDecompose:
    def test_parses_rates_and_policy_lines(self):
        with patch.object(_nodes, "classifier_llm") as mock:
            mock.invoke.return_value = MagicMock(
                content="RATES: What are the home loan rates?\nPOLICY: What documents are needed?"
            )
            result = _decompose("compound question", ["RATES", "POLICY"])
        assert "RATES" in result
        assert "POLICY" in result
        assert "home loan rates" in result["RATES"]
        assert "documents" in result["POLICY"]

    def test_falls_back_to_original_on_parse_error(self):
        with patch.object(_nodes, "classifier_llm") as mock:
            mock.invoke.return_value = MagicMock(content="malformed response with no colons")
            result = _decompose("original question", ["RATES", "POLICY"])
        # Fallback: each intent gets the original question
        assert result["RATES"] == "original question"
        assert result["POLICY"] == "original question"

    def test_falls_back_on_llm_error(self):
        with patch.object(_nodes, "classifier_llm") as mock:
            mock.invoke.side_effect = Exception("API error")
            result = _decompose("original question", ["RATES", "POLICY"])
        assert result["RATES"] == "original question"
        assert result["POLICY"] == "original question"

    def test_missing_intent_filled_with_original(self):
        # LLM returns only RATES line, no POLICY line
        with patch.object(_nodes, "classifier_llm") as mock:
            mock.invoke.return_value = MagicMock(content="RATES: What are the rates?")
            result = _decompose("compound question", ["RATES", "POLICY"])
        assert "rates" in result["RATES"].lower()
        assert result["POLICY"] == "compound question"  # fallback for missing intent


# ---------------------------------------------------------------------------
# TestRouting
# ---------------------------------------------------------------------------

class TestRouting:
    def test_compound_routes_to_split_query(self):
        assert route_supervisor_compound(_state(query_type="COMPOUND")) == "split_query"

    def test_policy_routes_to_documents_agent(self):
        assert route_supervisor_compound(_state(query_type="POLICY")) == "call_documents_agent"

    def test_rates_routes_to_rates_agent(self):
        assert route_supervisor_compound(_state(query_type="RATES")) == "call_rates_agent"

    def test_complex_routes_to_escalate(self):
        assert route_supervisor_compound(_state(query_type="COMPLEX")) == "escalate"

    def test_oos_routes_to_decline(self):
        assert route_supervisor_compound(_state(query_type="OUT_OF_SCOPE")) == "decline"

    def test_unknown_defaults_to_rates_agent(self):
        assert route_supervisor_compound(_state(query_type="UNKNOWN")) == "call_rates_agent"


# ---------------------------------------------------------------------------
# TestSplitQuery
# ---------------------------------------------------------------------------

class TestSplitQuery:
    def _compound_state(self, message="rates and docs?"):
        return _state(
            customer_message=message,
            query_type="COMPOUND",
            intents=["RATES", "POLICY"],
        )

    def test_split_query_returns_two_sub_responses(self):
        with patch.object(_nodes, "classifier_llm") as mock_clf, \
             patch.object(_nodes, "_rates_agent") as mock_rates, \
             patch.object(_nodes, "_documents_agent") as mock_docs, \
             patch.object(_nodes, "_init_vectorstore"):
            mock_clf.invoke.return_value = MagicMock(
                content="RATES: What are the rates?\nPOLICY: What docs are needed?"
            )
            mock_rates.invoke.return_value = {
                "response": "Rate answer.", "history": []
            }
            mock_docs.invoke.return_value = {
                "response": "Policy answer.", "history": [], "retrieved_docs": []
            }
            result = split_query(self._compound_state())
        assert len(result["sub_responses"]) == 2

    def test_split_query_sets_specialist_to_compound(self):
        with patch.object(_nodes, "classifier_llm") as mock_clf, \
             patch.object(_nodes, "_rates_agent") as mock_rates, \
             patch.object(_nodes, "_documents_agent") as mock_docs, \
             patch.object(_nodes, "_init_vectorstore"):
            mock_clf.invoke.return_value = MagicMock(
                content="RATES: rates?\nPOLICY: docs?"
            )
            mock_rates.invoke.return_value  = {"response": "Rate.", "history": []}
            mock_docs.invoke.return_value   = {"response": "Docs.", "history": [], "retrieved_docs": []}
            result = split_query(self._compound_state())
        assert result["specialist"] == "compound"

    def test_split_query_collects_retrieved_docs_from_policy(self):
        mock_doc = "[bnb_policy.md]\nchunk text"
        with patch.object(_nodes, "classifier_llm") as mock_clf, \
             patch.object(_nodes, "_rates_agent") as mock_rates, \
             patch.object(_nodes, "_documents_agent") as mock_docs, \
             patch.object(_nodes, "_init_vectorstore"):
            mock_clf.invoke.return_value   = MagicMock(content="RATES: rates?\nPOLICY: docs?")
            mock_rates.invoke.return_value = {"response": "Rate.", "history": []}
            mock_docs.invoke.return_value  = {
                "response": "Docs.", "history": [], "retrieved_docs": [mock_doc]
            }
            result = split_query(self._compound_state())
        assert len(result["retrieved_docs"]) == 1

    def test_sub_responses_contain_specialist_labels(self):
        with patch.object(_nodes, "classifier_llm") as mock_clf, \
             patch.object(_nodes, "_rates_agent") as mock_rates, \
             patch.object(_nodes, "_documents_agent") as mock_docs, \
             patch.object(_nodes, "_init_vectorstore"):
            mock_clf.invoke.return_value   = MagicMock(content="RATES: rates?\nPOLICY: docs?")
            mock_rates.invoke.return_value = {"response": "Rate.", "history": []}
            mock_docs.invoke.return_value  = {"response": "Docs.", "history": [], "retrieved_docs": []}
            result = split_query(self._compound_state())
        specialists = {sr["specialist"] for sr in result["sub_responses"]}
        assert "rates_agent" in specialists
        assert "documents_agent" in specialists


# ---------------------------------------------------------------------------
# TestSynthesize
# ---------------------------------------------------------------------------

class TestSynthesize:
    def test_synthesize_calls_llm_for_two_responses(self):
        s = _state(
            customer_message="rates and docs?",
            sub_responses=[
                {"specialist": "rates_agent",     "response": "Rate answer."},
                {"specialist": "documents_agent", "response": "Policy answer."},
            ],
        )
        with patch.object(_nodes, "llm") as mock_llm:
            mock_llm.invoke.return_value = MagicMock(content="Combined answer.")
            result = synthesize(s)
        mock_llm.invoke.assert_called_once()
        assert result["response"] == "Combined answer."

    def test_synthesize_passthrough_for_single_response(self):
        s = _state(
            customer_message="test",
            sub_responses=[{"specialist": "rates_agent", "response": "Only this."}],
        )
        with patch.object(_nodes, "llm") as mock_llm:
            result = synthesize(s)
        mock_llm.invoke.assert_not_called()
        assert result["response"] == "Only this."

    def test_synthesize_escalates_for_empty_sub_responses(self):
        from wealthdesk.config import ESCALATE_RESPONSE
        s      = _state(customer_message="test", sub_responses=[])
        result = synthesize(s)
        assert result["response"] == ESCALATE_RESPONSE

    def test_synthesize_updates_history(self):
        s = _state(
            customer_message="rates and docs?",
            history=[],
            sub_responses=[
                {"specialist": "rates_agent",     "response": "Rate."},
                {"specialist": "documents_agent", "response": "Policy."},
            ],
        )
        with patch.object(_nodes, "llm") as mock_llm:
            mock_llm.invoke.return_value = MagicMock(content="Combined.")
            result = synthesize(s)
        assert len(result["history"]) == 2
        assert result["history"][-1]["role"] == "assistant"

    def test_synthesize_fallback_on_llm_error(self):
        s = _state(
            customer_message="test",
            sub_responses=[
                {"specialist": "rates_agent",     "response": "Rate."},
                {"specialist": "documents_agent", "response": "Policy."},
            ],
        )
        with patch.object(_nodes, "llm") as mock_llm:
            mock_llm.invoke.side_effect = Exception("LLM error")
            result = synthesize(s)
        # Fallback: join the two responses directly rather than crash
        assert "Rate." in result["response"]
        assert "Policy." in result["response"]


# ---------------------------------------------------------------------------
# TestGraph
# ---------------------------------------------------------------------------

class TestGraph:
    def test_build_graph_compiles(self):
        from langgraph.checkpoint.memory import MemorySaver
        graph = build_graph(checkpointer=MemorySaver())
        assert graph is not None

    def test_graph_has_classify_node(self):
        graph = build_graph()
        assert "classify" in graph.get_graph().nodes

    def test_graph_has_split_query_node(self):
        graph = build_graph()
        assert "split_query" in graph.get_graph().nodes

    def test_graph_has_synthesize_node(self):
        graph = build_graph()
        assert "synthesize" in graph.get_graph().nodes

    def test_graph_has_escalate_and_decline(self):
        graph = build_graph()
        nodes = graph.get_graph().nodes
        assert "escalate" in nodes
        assert "decline" in nodes

    def test_compound_path_routes_through_split_and_synthesize(self):
        from langgraph.checkpoint.memory import MemorySaver
        with patch.object(_nodes, "classifier_llm") as mock_clf, \
             patch.object(_nodes, "_rates_agent") as mock_rates, \
             patch.object(_nodes, "_documents_agent") as mock_docs, \
             patch.object(_nodes, "llm") as mock_llm, \
             patch.object(_nodes, "_init_vectorstore"):
            mock_clf.invoke.return_value   = MagicMock(content="RATES,POLICY")
            mock_rates.invoke.return_value = {"response": "Rate answer.", "history": []}
            mock_docs.invoke.return_value  = {
                "response": "Policy answer.", "history": [], "retrieved_docs": []
            }
            mock_llm.invoke.return_value   = MagicMock(content="Combined answer.")
            # _decompose also uses classifier_llm
            mock_clf.invoke.side_effect = [
                MagicMock(content="RATES,POLICY"),                   # classify call
                MagicMock(content="RATES: rates?\nPOLICY: docs?"),   # _decompose call
            ]
            graph  = build_graph(checkpointer=MemorySaver())
            result = graph.invoke(
                {
                    "customer_message": "rates and docs?",
                    "response":         "",
                    "specialist":       "",
                    "retrieved_docs":   [],
                    "intents":          [],
                    "sub_responses":    [],
                },
                config={"configurable": {"thread_id": "test-compound"}},
            )
        assert result["specialist"] == "compound"
        assert result["response"] == "Combined answer."

    def test_complex_query_escalates(self):
        from langgraph.checkpoint.memory import MemorySaver
        with patch.object(_nodes, "classifier_llm") as mock_clf:
            mock_clf.invoke.return_value = MagicMock(content="COMPLEX")
            graph  = build_graph(checkpointer=MemorySaver())
            result = graph.invoke(
                {
                    "customer_message": "Should I take a loan?",
                    "response":         "",
                    "specialist":       "",
                    "retrieved_docs":   [],
                    "intents":          [],
                    "sub_responses":    [],
                },
                config={"configurable": {"thread_id": "test-complex"}},
            )
        assert result["specialist"] == "escalated"
        assert "Relationship Manager" in result["response"]

    def test_oos_query_declines(self):
        from langgraph.checkpoint.memory import MemorySaver
        with patch.object(_nodes, "classifier_llm") as mock_clf:
            mock_clf.invoke.return_value = MagicMock(content="OUT_OF_SCOPE")
            graph  = build_graph(checkpointer=MemorySaver())
            result = graph.invoke(
                {
                    "customer_message": "Who won the World Cup?",
                    "response":         "",
                    "specialist":       "",
                    "retrieved_docs":   [],
                    "intents":          [],
                    "sub_responses":    [],
                },
                config={"configurable": {"thread_id": "test-oos"}},
            )
        assert result["specialist"] == "declined"

    def test_build_graph_without_checkpointer_is_studio_safe(self):
        graph = build_graph()
        assert graph is not None
