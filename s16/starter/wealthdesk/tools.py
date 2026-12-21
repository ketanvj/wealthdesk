"""
S17 tools — identical to S16 (SSE MCP transport).
No changes from S16 — the compliance upgrade is in compliance.py, not here.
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

# SSE MCP client (identical to S16)
_mcp_client = MultiServerMCPClient({
    "wealthdesk": {
        "transport": "sse",
        "url": MCP_SERVER_URL,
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
