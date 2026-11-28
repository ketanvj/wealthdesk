"""
S11 test suite — Multi-Agent Architecture Part 2: Compliance Agent.

All tests use mocks. No LLM calls, no MCP server, no ChromaDB.

Run from s11/solution/:
    python -m pytest ../tests/ -v
"""
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# Path setup — point at the solution package
# ---------------------------------------------------------------------------
SOLUTION_DIR = Path(__file__).parent.parent / "solution"
sys.path.insert(0, str(SOLUTION_DIR))

import wealthdesk.nodes as _nodes
from wealthdesk.nodes import (
    BLOCKLIST,
    _check_compliance_logic,
    _extract_rates,
    check_sebi,
    revise_response,
    route_compliance,
    create_compliance_agent,
    call_compliance_agent,
    create_documents_agent,
    create_rates_agent,
    call_documents_agent,
    call_rates_agent,
    classify,
    escalate,
    decline,
    route_supervisor,
)
from wealthdesk.agent import build_graph
from wealthdesk.state import WealthDeskState


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _state(**kwargs) -> dict:
    base = {
        "customer_message":  "test",
        "response":          "",
        "history":           [],
        "query_type":        "",
        "retrieved_docs":    [],
        "specialist":        "",
        "compliance_status": "",
    }
    base.update(kwargs)
    return base


# ===========================================================================
# Compliance helpers
# ===========================================================================

class TestExtractRates:
    def test_extracts_single_rate(self):
        assert _extract_rates("The rate is 8.5% p.a.") == [8.5]

    def test_extracts_multiple_rates(self):
        rates = _extract_rates("Home loan: 8.5% p.a., FD: 7.1% p.a.")
        assert 8.5 in rates and 7.1 in rates

    def test_ignores_non_pa_percentages(self):
        assert _extract_rates("80% LTV ratio") == []

    def test_case_insensitive(self):
        assert _extract_rates("rate is 9.0% P.A.") == [9.0]


class TestCheckComplianceLogic:
    def test_banned_phrase_guaranteed_returns(self):
        ok, reason = _check_compliance_logic("This FD offers guaranteed returns of 7.1% p.a.")
        assert not ok
        assert "banned phrase" in reason

    def test_banned_phrase_risk_free(self):
        ok, reason = _check_compliance_logic("Our home loan is risk-free.")
        assert not ok
        assert "banned phrase" in reason

    def test_case_insensitive_banned_phrase(self):
        ok, reason = _check_compliance_logic("Guaranteed Returns of 8% p.a.")
        assert not ok

    def test_hallucinated_rate(self):
        with patch.object(_nodes, "_load_valid_rates", return_value={8.5, 9.0, 7.1}):
            ok, reason = _check_compliance_logic("The rate is 99.9% p.a.")
        assert not ok
        assert "hallucinated rate" in reason

    def test_valid_rate_passes(self):
        with patch.object(_nodes, "_load_valid_rates", return_value={8.5, 9.0, 7.1}):
            ok, reason = _check_compliance_logic("The home loan rate is 8.5% p.a.")
        assert ok
        assert reason == "PASS"

    def test_no_rates_passes(self):
        ok, reason = _check_compliance_logic("Please visit your nearest BNB branch.")
        assert ok
        assert reason == "PASS"

    def test_db_unreachable_fails_open(self):
        # If _load_valid_rates returns empty set, rate check is skipped (fail open).
        with patch.object(_nodes, "_load_valid_rates", return_value=set()):
            ok, reason = _check_compliance_logic("The rate is 99.9% p.a.")
        assert ok   # fail open — don't block when DB is unreachable


# ===========================================================================
# Compliance Agent nodes
# ===========================================================================

class TestCheckSebi:
    def test_sets_pass_on_clean_response(self):
        with patch.object(_nodes, "_check_compliance_logic", return_value=(True, "PASS")):
            result = check_sebi(_state(response="The rate is 8.5% p.a."))
        assert result["compliance_status"] == "PASS"

    def test_sets_fail_on_violation(self):
        with patch.object(_nodes, "_check_compliance_logic",
                          return_value=(False, "banned phrase: 'guaranteed returns'")):
            result = check_sebi(_state(response="Guaranteed returns of 8% p.a."))
        assert result["compliance_status"].startswith("FAIL")
        assert "guaranteed returns" in result["compliance_status"]


class TestReviseResponse:
    def test_calls_llm_and_returns_revised(self):
        with patch.object(_nodes, "llm") as mock_llm:
            mock_llm.invoke.return_value = MagicMock(content="Compliant response. WealthDesk | Bharat National Bank")
            result = revise_response(_state(
                response="Guaranteed returns of 7.1% p.a.",
                compliance_status="FAIL: banned phrase: 'guaranteed returns'",
            ))
        assert result["compliance_status"] == "REVISED"
        assert "Compliant response" in result["response"]

    def test_uses_safe_fallback_on_llm_error(self):
        with patch.object(_nodes, "llm") as mock_llm:
            mock_llm.invoke.side_effect = Exception("LLM error")
            result = revise_response(_state(
                response="Risk-free investment.",
                compliance_status="FAIL: banned phrase: 'risk-free'",
            ))
        assert result["compliance_status"] == "REVISED"
        assert len(result["response"]) > 0


# ===========================================================================
# Compliance Agent factory and routing
# ===========================================================================

class TestRouteCompliance:
    def test_routes_to_revise_on_fail(self):
        assert route_compliance(_state(compliance_status="FAIL: banned phrase")) == "revise"

    def test_routes_to_end_on_pass(self):
        from langgraph.graph import END
        assert route_compliance(_state(compliance_status="PASS")) == END

    def test_routes_to_end_on_revised(self):
        from langgraph.graph import END
        assert route_compliance(_state(compliance_status="REVISED")) == END

    def test_routes_to_end_on_empty(self):
        from langgraph.graph import END
        assert route_compliance(_state(compliance_status="")) == END


class TestCreateComplianceAgent:
    def test_returns_compiled_graph(self):
        agent = create_compliance_agent()
        assert agent is not None

    def test_two_independent_instances_differ(self):
        a = create_compliance_agent()
        b = create_compliance_agent()
        assert a is not b

    def test_agent_invocable_pass(self):
        agent = create_compliance_agent()
        with patch.object(_nodes, "_check_compliance_logic", return_value=(True, "PASS")):
            result = agent.invoke(_state(response="Clean response."))
        assert result["compliance_status"] == "PASS"

    def test_agent_invocable_fail_and_revise(self):
        agent = create_compliance_agent()
        with patch.object(_nodes, "_check_compliance_logic",
                          return_value=(False, "banned phrase: 'guaranteed returns'")), \
             patch.object(_nodes, "llm") as mock_llm:
            mock_llm.invoke.return_value = MagicMock(content="Revised. WealthDesk | BNB")
            result = agent.invoke(_state(
                response="Guaranteed returns.",
                compliance_status="",
            ))
        assert result["compliance_status"] == "REVISED"


# ===========================================================================
# call_compliance_agent supervisor node
# ===========================================================================

class TestCallComplianceAgent:
    def test_pass_returns_original_response(self):
        with patch.object(_nodes, "_compliance_agent") as mock_agent:
            mock_agent.invoke.return_value = {
                "response": "Clean response.",
                "compliance_status": "PASS",
            }
            result = call_compliance_agent(_state(response="Clean response.", specialist="rates_agent"))
        assert result["response"] == "Clean response."
        assert result["compliance_status"] == "PASS"

    def test_revised_returns_new_response(self):
        with patch.object(_nodes, "_compliance_agent") as mock_agent:
            mock_agent.invoke.return_value = {
                "response": "Compliant rewrite.",
                "compliance_status": "REVISED",
            }
            result = call_compliance_agent(_state(
                response="Guaranteed returns.",
                specialist="documents_agent",
            ))
        assert result["response"] == "Compliant rewrite."
        assert result["compliance_status"] == "REVISED"

    def test_resets_compliance_status_before_invoke(self):
        """Stale FAIL from a previous turn must not carry forward."""
        captured = {}
        def fake_invoke(state_dict):
            captured["compliance_status"] = state_dict.get("compliance_status")
            return {"response": "ok", "compliance_status": "PASS"}

        with patch.object(_nodes, "_compliance_agent") as mock_agent:
            mock_agent.invoke.side_effect = fake_invoke
            call_compliance_agent(_state(
                response="ok",
                compliance_status="FAIL: stale",
            ))
        assert captured["compliance_status"] == ""


# ===========================================================================
# Classify and routing (carry-over from S10)
# ===========================================================================

class TestClassify:
    def test_blocklist_returns_out_of_scope(self):
        for phrase in BLOCKLIST:
            result = classify(_state(customer_message=phrase))
            assert result["query_type"] == "OUT_OF_SCOPE", f"BLOCKLIST phrase not caught: {phrase!r}"

    def test_short_message_returns_out_of_scope(self):
        assert classify(_state(customer_message="hi"))["query_type"] == "OUT_OF_SCOPE"

    def test_rates_classification(self):
        with patch.object(_nodes, "classifier_llm") as m:
            m.invoke.return_value = MagicMock(content="RATES")
            assert classify(_state(customer_message="What is the home loan rate?"))["query_type"] == "RATES"

    def test_policy_classification(self):
        with patch.object(_nodes, "classifier_llm") as m:
            m.invoke.return_value = MagicMock(content="POLICY")
            assert classify(_state(customer_message="What documents do I need?"))["query_type"] == "POLICY"

    def test_complex_classification(self):
        with patch.object(_nodes, "classifier_llm") as m:
            m.invoke.return_value = MagicMock(content="COMPLEX")
            assert classify(_state(customer_message="Which loan is best for me?"))["query_type"] == "COMPLEX"

    def test_out_of_scope_classification(self):
        with patch.object(_nodes, "classifier_llm") as m:
            m.invoke.return_value = MagicMock(content="OUT_OF_SCOPE")
            assert classify(_state(customer_message="Who won the cricket World Cup?"))["query_type"] == "OUT_OF_SCOPE"

    def test_unexpected_output_defaults_to_rates(self):
        with patch.object(_nodes, "classifier_llm") as m:
            m.invoke.return_value = MagicMock(content="GIBBERISH")
            assert classify(_state(customer_message="something valid here"))["query_type"] == "RATES"


class TestRouteSupervisor:
    def test_policy_routes_to_documents(self):
        assert route_supervisor(_state(query_type="POLICY")) == "call_documents_agent"

    def test_rates_routes_to_rates(self):
        assert route_supervisor(_state(query_type="RATES")) == "call_rates_agent"

    def test_complex_routes_to_escalate(self):
        assert route_supervisor(_state(query_type="COMPLEX")) == "escalate"

    def test_oos_routes_to_decline(self):
        assert route_supervisor(_state(query_type="OUT_OF_SCOPE")) == "decline"

    def test_unknown_defaults_to_rates(self):
        assert route_supervisor(_state(query_type="")) == "call_rates_agent"


# ===========================================================================
# Full graph — compliance wired in
# ===========================================================================

class TestFullGraph:
    def test_rates_query_passes_compliance(self):
        graph = build_graph()
        with patch.object(_nodes, "classifier_llm") as mock_cls, \
             patch.object(_nodes, "llm_with_tools") as mock_tools, \
             patch.object(_nodes, "_run_tool", return_value="Home Loan: 8.5%"), \
             patch.object(_nodes, "_check_compliance_logic", return_value=(True, "PASS")):
            mock_cls.invoke.return_value   = MagicMock(content="RATES")
            mock_tools.invoke.return_value = MagicMock(
                content="The rate is 8.5% p.a.",
                tool_calls=[],
                invalid_tool_calls=[],
            )
            result = graph.invoke(_state(customer_message="What is the home loan rate?"))
        assert result["specialist"] == "rates_agent"
        assert result["compliance_status"] == "PASS"

    def test_rates_query_fails_compliance_and_revises(self):
        graph = build_graph()
        with patch.object(_nodes, "classifier_llm") as mock_cls, \
             patch.object(_nodes, "llm_with_tools") as mock_tools, \
             patch.object(_nodes, "_run_tool", return_value="Home Loan: 8.5%"), \
             patch.object(_nodes, "_check_compliance_logic",
                          return_value=(False, "banned phrase: 'guaranteed returns'")), \
             patch.object(_nodes, "llm") as mock_llm:
            mock_cls.invoke.return_value   = MagicMock(content="RATES")
            mock_tools.invoke.return_value = MagicMock(
                content="Guaranteed returns of 8.5% p.a.",
                tool_calls=[],
                invalid_tool_calls=[],
            )
            mock_llm.invoke.return_value = MagicMock(content="Compliant rewrite. WealthDesk | BNB")
            result = graph.invoke(_state(customer_message="What is the home loan rate?"))
        assert result["compliance_status"] == "REVISED"
        assert "Compliant rewrite" in result["response"]

    def test_escalate_skips_compliance(self):
        graph = build_graph()
        with patch.object(_nodes, "classifier_llm") as mock_cls:
            mock_cls.invoke.return_value = MagicMock(content="COMPLEX")
            result = graph.invoke(_state(customer_message="Should I take a loan now?"))
        assert result["specialist"] == "escalated"
        assert result["compliance_status"] == ""

    def test_decline_skips_compliance(self):
        graph = build_graph()
        with patch.object(_nodes, "classifier_llm") as mock_cls:
            mock_cls.invoke.return_value = MagicMock(content="OUT_OF_SCOPE")
            result = graph.invoke(_state(customer_message="Who won the World Cup?"))
        assert result["specialist"] == "declined"
        assert result["compliance_status"] == ""

    def test_policy_query_passes_compliance(self):
        graph = build_graph()
        with patch.object(_nodes, "classifier_llm") as mock_cls, \
             patch.object(_nodes, "_init_vectorstore"), \
             patch.object(_nodes, "vectorstore") as mock_vs, \
             patch.object(_nodes, "llm") as mock_llm, \
             patch.object(_nodes, "_check_compliance_logic", return_value=(True, "PASS")):
            mock_cls.invoke.return_value = MagicMock(content="POLICY")
            mock_vs.similarity_search_with_relevance_scores.return_value = []
            mock_llm.invoke.return_value = MagicMock(content="Policy answer.")
            result = graph.invoke(_state(customer_message="What documents do I need?"))
        assert result["specialist"] == "documents_agent"
        assert result["compliance_status"] == "PASS"


# ===========================================================================
# build_graph
# ===========================================================================

class TestBuildGraph:
    def test_no_checkpointer_by_default(self):
        graph = build_graph()
        assert graph is not None

    def test_accepts_checkpointer(self):
        from langgraph.checkpoint.memory import MemorySaver
        graph = build_graph(checkpointer=MemorySaver())
        assert graph is not None
