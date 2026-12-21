"""
S15 tools: SSE MCP client replaces stdio subprocess.

Before (S14):
    _mcp_client = MultiServerMCPClient({
        "wealthdesk": {
            "transport": "stdio",
            "command": sys.executable,
            "args": [str(MCP_SERVER_PATH)],
        }
    })

After (S15):
    _mcp_client = MultiServerMCPClient({
        "wealthdesk": {
            "transport": "sse",
            "url": MCP_SERVER_URL,       # e.g. "http://localhost:8001/sse"
        }
    })

Everything else (LLM setup, _run_tool, tool registry) is unchanged.

IMPORTANT: the MCP server must be running before tools.py is imported.
Start it first: python s15/solution/mcp_server.py

TODO 6: Set up the SSE MCP client.
Replace the stdio config in the MultiServerMCPClient instantiation below
with the SSE config shown in the "After" block above.
"""
import asyncio

from langchain_groq import ChatGroq
from langchain_mcp_adapters.client import MultiServerMCPClient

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
# TODO 6: Replace the stdio transport config below with the SSE transport.
#
# Change:
#   "transport": "stdio",
#   "command": ...,
#   "args": [...],
# To:
#   "transport": "sse",
#   "url": MCP_SERVER_URL,
# ---------------------------------------------------------------------------
import sys
from pathlib import Path as _Path
_MCP_SERVER_PATH = _Path(__file__).parent.parent.parent.parent / "s07" / "solution" / "mcp_server.py"

_mcp_client = MultiServerMCPClient({
    "wealthdesk": {
        "transport": "stdio",   # TODO 6: change to "sse"
        "command": sys.executable,
        "args": [str(_MCP_SERVER_PATH)],
        # TODO 6: replace the two lines above with:
        # "url": MCP_SERVER_URL,
    }
})

mcp_tools: list      = []
_tool_registry: dict = {}
llm_with_tools       = llm


async def init_mcp_tools() -> None:
    global mcp_tools, _tool_registry, llm_with_tools
    mcp_tools      = await _mcp_client.get_tools()
    _tool_registry = {t.name: t for t in mcp_tools}
    llm_with_tools = llm.bind_tools(mcp_tools)


def _extract_text(result) -> str:
    if isinstance(result, list):
        return "\n".join(
            block.get("text", "") for block in result if isinstance(block, dict)
        )
    return str(result)


def _run_tool(tool_name: str, **kwargs) -> str:
    tool = _tool_registry.get(tool_name)
    if tool is None:
        return f"[Error: tool '{tool_name}' not found in MCP server]"
    result = asyncio.run(tool.ainvoke(kwargs))
    return _extract_text(result)
