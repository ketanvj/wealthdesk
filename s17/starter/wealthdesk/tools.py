"""
S17 tools — identical to S16 (SSE MCP transport), now reads from Pydantic settings.
"""
import asyncio
import concurrent.futures

from langchain.mcp import MCPAdapter
from langchain_groq import ChatGroq

from .config import settings

llm = ChatGroq(
    api_key=settings.groq_api_key,
    model=settings.model_name,
    temperature=settings.temperature,
    max_tokens=settings.max_tokens,
)

classifier_llm = ChatGroq(
    api_key=settings.groq_api_key,
    model=settings.classifier_model,
    temperature=0.0,
    max_tokens=settings.classifier_max_tokens,
)

# ---------------------------------------------------------------------------
# SSE MCP config — connects to the persistent MCP server over HTTP
# ---------------------------------------------------------------------------

_mcp_config = {
    "mcpServers": {
        "wealthdesk": {
            "url": settings.mcp_server_url,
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
    """Synchronous wrapper for eval scripts."""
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
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, _invoke_via_mcp(tool_name, tool_args)).result()
    except Exception as e:
        return f"Tool error ({tool_name}): {e}"
