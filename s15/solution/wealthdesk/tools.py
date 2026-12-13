"""
S15 tools: SSE MCP transport replaces stdio subprocess.

What changed from S14:
  Before (S14 — stdio):
    MCPAdapter spawns a subprocess each time:
    {"command": sys.executable, "args": [str(MCP_SERVER_PATH)]}

  After (S15 — SSE):
    MCPAdapter connects to a persistent HTTP server:
    {"url": MCP_SERVER_URL}  (e.g. "http://localhost:8001/sse")

  init_mcp_tools() is now an async function called once at FastAPI startup
  from the lifespan hook — not at module load time.

IMPORTANT: start mcp_server.py before uvicorn, or init_mcp_tools() will fail.
"""
import asyncio
import concurrent.futures

import nest_asyncio
nest_asyncio.apply()  # allow asyncio.run() inside a running event loop (Streamlit)

from langchain.mcp import MCPAdapter
from langchain_groq import ChatGroq

from .config import (
    CLASSIFIER_MAX_TOKENS,
    CLASSIFIER_MODEL,
    GROQ_API_KEY,
    MAX_TOKENS,
    MCP_SERVER_URL,
    MODEL_NAME,
    TEMPERATURE,
)

llm = ChatGroq(
    api_key=GROQ_API_KEY,
    model=MODEL_NAME,
    temperature=TEMPERATURE,
    max_tokens=MAX_TOKENS,
)

classifier_llm = ChatGroq(
    api_key=GROQ_API_KEY,
    model=CLASSIFIER_MODEL,
    temperature=0.0,
    max_tokens=CLASSIFIER_MAX_TOKENS,
)

# ---------------------------------------------------------------------------
# SSE MCP config — connects to the persistent MCP server over HTTP
# ---------------------------------------------------------------------------

_mcp_config = {
    "mcpServers": {
        "wealthdesk": {
            "url": MCP_SERVER_URL,
        }
    }
}

mcp_tools: list      = []
_tool_registry: dict = {}
llm_with_tools       = llm


async def init_mcp_tools() -> None:
    """Called once at FastAPI startup from the lifespan hook."""
    global mcp_tools, _tool_registry, llm_with_tools
    try:
        async with MCPAdapter(_mcp_config) as adapter:
            tools = await adapter.list_tools()
        mcp_tools      = tools
        _tool_registry = {t.name: t for t in mcp_tools}
        llm_with_tools = llm.bind_tools(mcp_tools) if mcp_tools else llm
        print(f"[WealthDesk] MCP tools loaded via SSE: {[t.name for t in mcp_tools]}")
    except Exception as e:
        print(f"[WealthDesk] WARNING: MCP server unavailable ({e}). Rate/branch tools disabled.")


def init_mcp_tools_sync() -> None:
    """Synchronous wrapper for Streamlit — nest_asyncio lets this nest inside Streamlit's loop."""
    asyncio.run(init_mcp_tools())


def _extract_text(result) -> str:
    if isinstance(result, list):
        return "\n".join(
            block.get("text", "") for block in result if isinstance(block, dict)
        )
    return str(result)


async def _invoke_via_mcp(tool_name: str, tool_args: dict) -> str:
    async with MCPAdapter(_mcp_config) as adapter:
        tools    = await adapter.list_tools()
        registry = {t.name: t for t in tools}
        result   = await registry[tool_name].ainvoke(tool_args)
        return _extract_text(result)


def _run_tool(tool_name: str, tool_args: dict) -> str:
    """Synchronous wrapper — safe inside FastAPI's running event loop."""
    if tool_name not in _tool_registry:
        return f"Unknown tool: {tool_name}"
    try:
        # Run in a thread so asyncio.run() gets its own event loop,
        # avoiding the "loop already running" error inside FastAPI.
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, _invoke_via_mcp(tool_name, tool_args)).result()
    except Exception as e:
        return f"Tool error ({tool_name}): {e}"
