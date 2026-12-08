"""
S12b unit tests — SqliteSaver persistent checkpointer
======================================================
S12b's only code change is replacing MemorySaver with SqliteSaver in app.py.
These tests verify the structural properties of that change:
  1. build_graph() compiles without a checkpointer (Studio-safe, no-op)
  2. build_graph() compiles with SqliteSaver
  3. SqliteSaver creates a checkpoint database file on disk
  4. app.py solution imports SqliteSaver (not just MemorySaver)

No LLM or MCP calls are made.

Run:
    cd s12b/solution   (or s12b/starter once TODO is complete)
    pytest ../tests/test_s12b.py -v
"""
import ast
import sqlite3
import sys
import tempfile
from pathlib import Path

import pytest

_here = Path(__file__).parent
for _candidate in [_here.parent / "solution", _here.parent / "starter"]:
    if _candidate.exists():
        sys.path.insert(0, str(_candidate))
        _session_dir = _candidate.parent
        break

from langgraph.checkpoint.sqlite import SqliteSaver
from wealthdesk.agent import build_graph


# ---------------------------------------------------------------------------
# Test 1 — build_graph() without checkpointer (Studio-safe)
# ---------------------------------------------------------------------------

def test_build_graph_no_checkpointer():
    graph = build_graph()
    assert graph is not None


# ---------------------------------------------------------------------------
# Test 2 — build_graph() with SqliteSaver compiles cleanly
# ---------------------------------------------------------------------------

def test_build_graph_with_sqlite_saver():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    conn  = sqlite3.connect(db_path, check_same_thread=False)
    graph = build_graph(checkpointer=SqliteSaver(conn))
    assert graph is not None
    conn.close()


# ---------------------------------------------------------------------------
# Test 3 — SqliteSaver creates checkpoint tables in the database file
# ---------------------------------------------------------------------------

def test_sqlite_saver_creates_tables():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    conn  = sqlite3.connect(db_path, check_same_thread=False)
    saver = SqliteSaver(conn)
    saver.setup()   # SqliteSaver creates tables lazily; setup() triggers DDL
    build_graph(checkpointer=saver)

    tables = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    conn.close()
    assert "checkpoints" in tables, \
        f"SqliteSaver did not create 'checkpoints' table. Tables found: {tables}"


# ---------------------------------------------------------------------------
# Test 4 — solution app.py uses SqliteSaver (not only MemorySaver)
# ---------------------------------------------------------------------------

def test_app_py_uses_sqlite_saver():
    """Parse app.py and confirm SqliteSaver is imported and referenced."""
    app_path = _session_dir / "solution" / "app.py"
    if not app_path.exists():
        pytest.skip("solution/app.py not found")

    source = app_path.read_text()
    tree   = ast.parse(source)

    # Check SqliteSaver appears anywhere in the AST as a Name node
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    assert "SqliteSaver" in names, \
        "SqliteSaver not found in solution/app.py — TODO may not be complete"


# ---------------------------------------------------------------------------
# Test 5 — starter app.py still has the TODO (incomplete = MemorySaver only)
# ---------------------------------------------------------------------------

def test_starter_app_has_todo():
    """Starter app.py must have the TODO comment so participants know what to do."""
    app_path = _session_dir / "starter" / "app.py"
    if not app_path.exists():
        pytest.skip("starter/app.py not found")
    source = app_path.read_text()
    assert "TODO" in source, "Starter app.py is missing the TODO comment"
