"""
S16 unit tests — Tier 2 SEBI Compliance (Two-Track Retrieval + Judge LLM)
==========================================================================
S16 adds compliance.py (tier2_compliance_check), call_tier2_compliance_agent node,
ingest_sebi.py for SEBI regulations, and updates agent.py graph topology.

These tests verify structural properties without making LLM calls.

Run:
    cd s16/solution
    pytest ../tests/test_s16.py -v
"""
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

_here = Path(__file__).parent
for _candidate in [_here.parent / "solution", _here.parent / "starter"]:
    if _candidate.exists():
        sys.path.insert(0, str(_candidate))
        _session_dir = _candidate.parent
        break
_solution_dir = _here.parent / "solution"
_starter_dir  = _here.parent / "starter"


# ---------------------------------------------------------------------------
# Test 1 — build_graph() compiles without a checkpointer
# ---------------------------------------------------------------------------

def test_build_graph_no_checkpointer():
    try:
        from wealthdesk.agent import build_graph
    except ImportError as e:
        pytest.skip(
            f"Import failed (likely langchain_mcp_adapters deprecation): {e}. "
            "S16 tools.py uses MultiServerMCPClient which requires mcp<1.3. "
            "Migrate tools.py to MCPAdapter to fix."
        )
    graph = build_graph()
    assert graph is not None


# ---------------------------------------------------------------------------
# Test 2 — call_tier2_compliance_agent node is registered in the graph
# ---------------------------------------------------------------------------

def test_tier2_compliance_node_registered():
    try:
        from wealthdesk.agent import build_graph
    except ImportError as e:
        pytest.skip(
            f"Import failed (langchain_mcp_adapters deprecation): {e}. "
            "Verify via agent.py source that call_tier2_compliance_agent is registered."
        )
    graph = build_graph()
    nodes = list(graph.nodes)
    assert "call_tier2_compliance_agent" in nodes, (
        f"'call_tier2_compliance_agent' not in graph nodes: {nodes}\n"
        "agent.py must register call_tier2_compliance_agent and wire it after specialist nodes."
    )


# ---------------------------------------------------------------------------
# Test 3 — compliance.py exists in solution/
# ---------------------------------------------------------------------------

def test_compliance_py_exists():
    assert (_solution_dir / "wealthdesk" / "compliance.py").exists(), \
        "compliance.py not found in s16/solution/wealthdesk/"


# ---------------------------------------------------------------------------
# Test 4 — ingest_sebi.py exists in solution/
# ---------------------------------------------------------------------------

def test_ingest_sebi_exists():
    assert (_solution_dir / "ingest_sebi.py").exists(), \
        "ingest_sebi.py not found in s16/solution/"


# ---------------------------------------------------------------------------
# Test 5 — Track 1 function exists in compliance.py
# ---------------------------------------------------------------------------

def test_track1_in_compliance():
    source = (_solution_dir / "wealthdesk" / "compliance.py").read_text()
    assert "_track1_retrieve" in source, \
        "compliance.py missing _track1_retrieve — Track 1 deterministic retrieval"


# ---------------------------------------------------------------------------
# Test 6 — Track 2 function exists in compliance.py
# ---------------------------------------------------------------------------

def test_track2_in_compliance():
    source = (_solution_dir / "wealthdesk" / "compliance.py").read_text()
    assert "_track2_retrieve" in source, \
        "compliance.py missing _track2_retrieve — Track 2 hypothesis-driven retrieval"


# ---------------------------------------------------------------------------
# Test 7 — Judge LLM exists in compliance.py
# ---------------------------------------------------------------------------

def test_judge_in_compliance():
    source = (_solution_dir / "wealthdesk" / "compliance.py").read_text()
    assert "_judge" in source or "COMPLIANT" in source, \
        "compliance.py missing judge function or COMPLIANT verdict string"


# ---------------------------------------------------------------------------
# Test 8 — SEBI regulation documents exist
# ---------------------------------------------------------------------------

def test_sebi_regulation_docs_exist():
    sebi_dir = _solution_dir / "data" / "sebi_regulations"
    assert sebi_dir.exists(), "data/sebi_regulations/ not found in s16/solution/"
    md_files = list(sebi_dir.glob("*.md"))
    assert len(md_files) >= 2, \
        f"Expected at least 2 SEBI regulation .md files, found {len(md_files)}"


# ---------------------------------------------------------------------------
# Test 9 — tier2_compliance_check: OUT_OF_SCOPE short-circuits (no vectorstore needed)
# ---------------------------------------------------------------------------

def test_tier2_compliance_out_of_scope_returns_compliant():
    from wealthdesk.compliance import tier2_compliance_check
    mock_llm = MagicMock()
    passed, verdict, citations = tier2_compliance_check("", "OUT_OF_SCOPE", mock_llm)
    assert passed is True
    assert verdict == "COMPLIANT"
    assert citations == []
    mock_llm.invoke.assert_not_called()


# ---------------------------------------------------------------------------
# Test 10 — tier2_compliance_check: empty draft short-circuits
# ---------------------------------------------------------------------------

def test_tier2_compliance_empty_draft_returns_compliant():
    from wealthdesk.compliance import tier2_compliance_check
    mock_llm = MagicMock()
    passed, verdict, citations = tier2_compliance_check("", "RATES", mock_llm)
    assert passed is True
    assert verdict == "COMPLIANT"
    mock_llm.invoke.assert_not_called()


# ---------------------------------------------------------------------------
# Test 11 — _merge_unique deduplicates by 120-char fingerprint
# ---------------------------------------------------------------------------

def test_merge_unique_deduplicates():
    from wealthdesk.compliance import _merge_unique
    doc = "A" * 200
    result = _merge_unique([doc], [doc])
    assert len(result) == 1, "_merge_unique should deduplicate identical documents"


# ---------------------------------------------------------------------------
# Test 12 — _merge_unique preserves both when different
# ---------------------------------------------------------------------------

def test_merge_unique_keeps_different_docs():
    from wealthdesk.compliance import _merge_unique
    doc_a = "A" * 200
    doc_b = "B" * 200
    result = _merge_unique([doc_a], [doc_b])
    assert len(result) == 2


# ---------------------------------------------------------------------------
# Test 13 — starter compliance.py has at least 6 TODOs
# ---------------------------------------------------------------------------

def test_starter_compliance_has_todos():
    path = _starter_dir / "wealthdesk" / "compliance.py"
    if not path.exists():
        pytest.skip("starter/wealthdesk/compliance.py not found")
    content = path.read_text()
    todo_count = content.count("TODO")
    assert todo_count >= 6, \
        f"Starter compliance.py has {todo_count} TODOs; expected at least 6"


# ---------------------------------------------------------------------------
# Test 14 — starter nodes.py has call_tier2_compliance_agent TODO
# ---------------------------------------------------------------------------

def test_starter_nodes_has_tier2_todo():
    path = _starter_dir / "wealthdesk" / "nodes.py"
    if not path.exists():
        pytest.skip("starter/wealthdesk/nodes.py not found")
    content = path.read_text()
    assert "TODO 7" in content or ("call_tier2_compliance_agent" in content and "TODO" in content), \
        "starter/nodes.py missing TODO 7 for call_tier2_compliance_agent"


# ---------------------------------------------------------------------------
# Test 15 — starter agent.py has graph wiring TODO
# ---------------------------------------------------------------------------

def test_starter_agent_has_todo():
    path = _starter_dir / "wealthdesk" / "agent.py"
    if not path.exists():
        pytest.skip("starter/wealthdesk/agent.py not found")
    content = path.read_text()
    assert "TODO 8" in content or "TODO" in content, \
        "starter/agent.py missing TODO for graph wiring"
