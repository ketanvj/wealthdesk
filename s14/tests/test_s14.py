"""
S14 unit tests — Docker Cloud Deployment
=========================================
S14 adds Docker containerisation and Streamlit Community Cloud deployment.
No new agent logic is introduced — the changes are structural:
  1. GROQ_API_KEY guard in app.py runs before any wealthdesk import
  2. DATA_DIR and MCP_SERVER_PATH use 2-hop paths (not 4-hop repo root paths)
     so the same code works inside Docker (/app/) and in s14/solution/ locally
  3. mcp_server.py is co-located in solution/ (Docker cannot access parent dirs)
  4. data/ folder is local to solution/ (Dockerfile bakes it in at build time)

These tests verify the structural properties without making LLM calls.

Run:
    cd s14/solution   (or s14/starter once TODO is complete)
    pytest ../tests/test_s14.py -v
"""
import ast
import os
import sys
from pathlib import Path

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
# Helpers
# ---------------------------------------------------------------------------

def _parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text())

def _names(tree: ast.Module) -> set[str]:
    return {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}

def _strings(tree: ast.Module) -> list[str]:
    return [
        node.s if isinstance(node, ast.Constant) and isinstance(node.s, str)
        else ""
        for node in ast.walk(tree)
    ]


# ---------------------------------------------------------------------------
# Test 1 — build_graph() compiles without a checkpointer (Studio-safe)
# ---------------------------------------------------------------------------

def test_build_graph_no_checkpointer():
    from wealthdesk.agent import build_graph
    graph = build_graph()
    assert graph is not None


# ---------------------------------------------------------------------------
# Test 2 — DATA_DIR resolves to 2 hops from config.py (not 4)
# ---------------------------------------------------------------------------

def test_data_dir_is_local():
    """DATA_DIR must resolve to <session>/solution/data, not repo root /data."""
    from wealthdesk.config import DATA_DIR
    # Normalize both so symlinks / trailing slashes don't matter
    resolved = DATA_DIR.resolve()
    expected = (_solution_dir / "data").resolve()
    assert resolved == expected, (
        f"DATA_DIR points to {resolved}; expected {expected}. "
        "config.py still uses 4-parent-hop path instead of 2-hop."
    )


# ---------------------------------------------------------------------------
# Test 3 — MCP_SERVER_PATH is co-located (not pointing to s07/solution/)
# ---------------------------------------------------------------------------

def test_mcp_server_path_is_local():
    """MCP_SERVER_PATH must resolve to <session>/solution/mcp_server.py."""
    from wealthdesk.config import MCP_SERVER_PATH
    resolved = MCP_SERVER_PATH.resolve()
    expected = (_solution_dir / "mcp_server.py").resolve()
    assert resolved == expected, (
        f"MCP_SERVER_PATH points to {resolved}; expected {expected}. "
        "config.py still uses repo-root path (broken in Docker)."
    )


# ---------------------------------------------------------------------------
# Test 4 — mcp_server.py exists in solution/
# ---------------------------------------------------------------------------

def test_mcp_server_colocated():
    assert (_solution_dir / "mcp_server.py").exists(), (
        "mcp_server.py not found in s14/solution/. "
        "Docker cannot reach parent directories — it must be co-located."
    )


# ---------------------------------------------------------------------------
# Test 5 — data/ scripts exist in solution/
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("script", ["seed.py", "ingest.py"])
def test_data_scripts_colocated(script):
    assert (_solution_dir / "data" / script).exists(), (
        f"data/{script} not found in s14/solution/. "
        "Dockerfile runs these during docker build — they must be local."
    )


# ---------------------------------------------------------------------------
# Test 6 — documents/ exists in solution/data/
# ---------------------------------------------------------------------------

def test_documents_dir_exists():
    docs = _solution_dir / "data" / "documents"
    assert docs.exists() and docs.is_dir(), \
        "data/documents/ missing — ingest.py needs document files to build vectorstore"
    md_files = list(docs.glob("*.md"))
    assert len(md_files) >= 1, "data/documents/ is empty — no markdown files to ingest"


# ---------------------------------------------------------------------------
# Test 7 — Dockerfile exists in solution/
# ---------------------------------------------------------------------------

def test_dockerfile_exists():
    assert (_solution_dir / "Dockerfile").exists(), \
        "Dockerfile not found in s14/solution/"


# ---------------------------------------------------------------------------
# Test 8 — Dockerfile uses exec form CMD (not shell form)
# ---------------------------------------------------------------------------

def test_dockerfile_cmd_exec_form():
    dockerfile = (_solution_dir / "Dockerfile").read_text()
    # Exec form: CMD ["streamlit", ...]
    # Shell form: CMD streamlit run app.py
    assert 'CMD ["streamlit"' in dockerfile or "CMD [" in dockerfile, (
        "Dockerfile CMD should use exec form `CMD [\"streamlit\", ...]` "
        "so SIGTERM reaches Streamlit directly (not through /bin/sh)."
    )


# ---------------------------------------------------------------------------
# Test 9 — Dockerfile binds to 0.0.0.0
# ---------------------------------------------------------------------------

def test_dockerfile_binds_all_interfaces():
    dockerfile = (_solution_dir / "Dockerfile").read_text()
    assert "0.0.0.0" in dockerfile, (
        "Dockerfile CMD is missing --server.address=0.0.0.0. "
        "Without it, Streamlit binds to 127.0.0.1 inside the container "
        "and http://localhost:8501 gives 'Connection refused' on the host."
    )


# ---------------------------------------------------------------------------
# Test 10 — solution app.py has GROQ_API_KEY guard before wealthdesk import
# ---------------------------------------------------------------------------

def test_app_py_has_groq_guard_before_import():
    """Guard must appear BEFORE 'from wealthdesk.agent import build_graph'."""
    app_path = _solution_dir / "app.py"
    if not app_path.exists():
        pytest.skip("solution/app.py not found")

    source = app_path.read_text()
    lines  = source.splitlines()

    guard_line  = next((i for i, l in enumerate(lines) if "GROQ_API_KEY" in l and "environ" in l), None)
    import_line = next((i for i, l in enumerate(lines) if "from wealthdesk.agent import" in l), None)

    assert guard_line is not None, \
        "GROQ_API_KEY guard not found in app.py"
    assert import_line is not None, \
        "'from wealthdesk.agent import' not found in app.py"
    assert guard_line < import_line, (
        f"Guard is on line {guard_line+1} but wealthdesk import is on line {import_line+1}. "
        "Guard must come BEFORE the import — config.py reads the key at module load time."
    )


# ---------------------------------------------------------------------------
# Test 11 — starter Dockerfile has 5 TODOs
# ---------------------------------------------------------------------------

def test_starter_dockerfile_has_todos():
    dockerfile = _starter_dir / "Dockerfile"
    if not dockerfile.exists():
        pytest.skip("starter/Dockerfile not found")
    content = dockerfile.read_text()
    todo_count = content.count("TODO")
    assert todo_count >= 5, \
        f"Starter Dockerfile has {todo_count} TODOs; expected at least 5"


# ---------------------------------------------------------------------------
# Test 12 — requirements.txt exists and is non-empty
# ---------------------------------------------------------------------------

def test_requirements_txt_exists():
    req = _solution_dir / "requirements.txt"
    assert req.exists(), "requirements.txt not found in s14/solution/"
    lines = [l.strip() for l in req.read_text().splitlines() if l.strip() and not l.startswith("#")]
    assert len(lines) >= 5, \
        f"requirements.txt has only {len(lines)} non-comment lines — may be incomplete"
