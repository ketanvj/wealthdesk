"""
wealthdesk/tools.py  —  S14b: Streamlit Cloud Edition
------------------------------------------------------
S13 used MCPAdapter to call query_rates and query_branch via a subprocess
(stdio transport). That approach works locally and in Docker but fails on
Streamlit Cloud because:

  1. Streamlit owns the asyncio event loop — asyncio.run() inside a running
     loop raises RuntimeError: This event loop is already running.
  2. Subprocess lifetime is coupled to the event loop, not the app.

S14b replaces the MCP layer with StructuredTools backed by direct SQLite
reads — the same SQL that mcp_server.py ran, now called inline.

The LLM interface is identical: llm_with_tools, _run_tool, the tool-calling
while loop in nodes.py — none of that changes. Only the transport layer does.
"""

import sqlite3

from langchain_core.tools import StructuredTool
from langchain_groq import ChatGroq

from .config import (
    CLASSIFIER_MAX_TOKENS,
    CLASSIFIER_MODEL,
    DB_PATH,
    DOCS_MAX_TOKENS,
    GROQ_API_KEY,
    LLAMAGUARD_MAX_TOKENS,
    LLAMAGUARD_MODEL,
    MAX_TOKENS,
    MODEL_NAME,
    TEMPERATURE,
)

# ---------------------------------------------------------------------------
# LLM clients (unchanged from S13)
# ---------------------------------------------------------------------------

llm = ChatGroq(
    api_key=GROQ_API_KEY,
    model=MODEL_NAME,
    temperature=TEMPERATURE,
    max_tokens=MAX_TOKENS,
)

docs_llm = ChatGroq(
    api_key=GROQ_API_KEY,
    model=MODEL_NAME,
    temperature=TEMPERATURE,
    max_tokens=DOCS_MAX_TOKENS,
)

classifier_llm = ChatGroq(
    api_key=GROQ_API_KEY,
    model=CLASSIFIER_MODEL,
    temperature=0.0,
    max_tokens=CLASSIFIER_MAX_TOKENS,
)

llamaguard_llm = ChatGroq(
    api_key=GROQ_API_KEY,
    model=LLAMAGUARD_MODEL,
    temperature=0.0,
    max_tokens=LLAMAGUARD_MAX_TOKENS,
)

# ---------------------------------------------------------------------------
# Direct SQLite tool functions (replaces MCP subprocess)
# Same SQL as s07/solution/mcp_server.py — no network, no subprocess.
# ---------------------------------------------------------------------------

def query_rates(product_type: str = "all") -> str:
    """Fetch current BNB interest rates from the database.

    Args:
        product_type: Which rates to return.
            "loan" — all loan products (home, personal, car, education, gold)
            "fd"   — all fixed deposit products
            "all"  — both loans and FDs (default)
    """
    conn  = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    lines = []

    if product_type in ("loan", "all"):
        rows = conn.execute(
            "SELECT name, interest_rate, tenure_min_years, tenure_max_years "
            "FROM loan_products ORDER BY interest_rate"
        ).fetchall()
        for name, rate, min_y, max_y in rows:
            lines.append(f"{name}: {rate:.1f}% p.a., tenure {min_y}-{max_y} years")

    if product_type in ("fd", "all"):
        rows = conn.execute(
            "SELECT tenure_label, interest_rate, senior_rate "
            "FROM fd_products ORDER BY tenure_months"
        ).fetchall()
        for label, rate, senior in rows:
            lines.append(
                f"FD {label}: {rate:.1f}% p.a. "
                f"(senior citizens: {rate + senior:.1f}%)"
            )

    conn.close()
    return "\n".join(lines) if lines else "No rate data found."


def query_branch(city: str = "all") -> str:
    """Fetch BNB branch locations from the database.

    Args:
        city: Filter by city name e.g. "Bengaluru", "Mumbai". Use "all" for every branch.
    """
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)

    if city.lower() == "all":
        rows = conn.execute(
            "SELECT name, city, address, ifsc, phone FROM branches ORDER BY city, name"
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT name, city, address, ifsc, phone "
            "FROM branches WHERE city LIKE ? ORDER BY name",
            (f"%{city}%",),
        ).fetchall()

    conn.close()

    if not rows:
        return f"No BNB branches found for city: '{city}'."

    parts = []
    for name, city_, address, ifsc, phone in rows:
        parts.append(
            f"{name} ({city_})\n"
            f"  Address: {address}\n"
            f"  IFSC: {ifsc}  |  Phone: {phone}"
        )
    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# StructuredTool wrappers — same interface the LLM sees as with MCP tools.
# bind_tools() uses the function signature + docstring for the tool schema.
# ---------------------------------------------------------------------------

bnb_tools = [
    StructuredTool.from_function(
        func=query_rates,
        name="query_rates",
        description=(
            "Fetch current BNB interest rates. "
            "product_type: 'loan', 'fd', or 'all' (default)."
        ),
    ),
    StructuredTool.from_function(
        func=query_branch,
        name="query_branch",
        description=(
            "Fetch BNB branch locations. "
            "city: city name e.g. 'Bengaluru', or 'all' for every branch."
        ),
    ),
]

# LLM sees identical tool schemas as in S13 — no change to nodes.py tool loop.
llm_with_tools = llm.bind_tools(bnb_tools)

# Synchronous dispatch — no asyncio, no subprocess, no event loop conflicts.
_tool_registry: dict[str, callable] = {
    "query_rates":  query_rates,
    "query_branch": query_branch,
}


def _run_tool(tool_name: str, tool_args: dict) -> str:
    if tool_name not in _tool_registry:
        return f"Unknown tool: {tool_name}"
    try:
        return _tool_registry[tool_name](**tool_args)
    except Exception as e:
        return f"Tool error ({tool_name}): {e}"
