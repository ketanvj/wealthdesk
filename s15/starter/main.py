"""
WealthDesk — Session 15: FastAPI Backend (starter)
===================================================

Architecture:
  Browser (index.html) → POST /chat → FastAPI :8000 → LangGraph agent → MCP :8001

Start order (CRITICAL):
  1. python mcp_server.py          # Terminal 1 — must start FIRST
  2. uvicorn main:app --reload     # Terminal 2
  3. open http://localhost:8000    # Browser

6 TODOs in this session (4 here, 1 in mcp_server.py, 1 in wealthdesk/tools.py).
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.memory import MemorySaver
from pydantic import BaseModel

from wealthdesk.agent import build_graph
from wealthdesk.tools import init_mcp_tools

# ---------------------------------------------------------------------------
# Module-level graph holder — set during lifespan startup
# ---------------------------------------------------------------------------

_graph = None


# ---------------------------------------------------------------------------
# TODO 1: Implement the lifespan context manager.
#
# The lifespan function owns the agent lifecycle:
#   1. await init_mcp_tools()           — connect to the SSE MCP server
#   2. global _graph
#      _graph = build_graph(checkpointer=MemorySaver())  — build graph once
#   3. print("[WealthDesk API] Graph ready.")
#   4. yield                            — startup complete; handle requests
#   5. print("[WealthDesk API] Shutting down.")   — teardown
#
# Signature: async def lifespan(app: FastAPI):
# Decorator:  @asynccontextmanager
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    raise NotImplementedError("TODO 1: Implement the lifespan context manager")
    yield  # noqa: unreachable — remove once TODO 1 is implemented


app = FastAPI(title="WealthDesk API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# TODO 2: Define ChatRequest and ChatResponse Pydantic models.
#
# ChatRequest fields:
#   message:   str
#   thread_id: str = "default"
#
# ChatResponse fields:
#   response:          str
#   specialist:        str
#   blocked_reason:    str
#   compliance_status: str
# ---------------------------------------------------------------------------
class ChatRequest(BaseModel):
    message: str
    thread_id: str = "default"
    # TODO 2: Add ChatResponse class below this one


class ChatResponse(BaseModel):
    response: str = ""
    specialist: str = ""
    blocked_reason: str = ""
    compliance_status: str = ""
    # TODO 2: Replace empty stub fields with the real fields above


# ---------------------------------------------------------------------------
# TODO 3: Implement the POST /chat endpoint.
#
# Raise HTTPException(400) if message is empty.
# Call _graph.invoke() with the full initial state dict and thread_id config.
# Return a ChatResponse with the result fields.
# ---------------------------------------------------------------------------
@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    raise NotImplementedError("TODO 3: Implement the /chat endpoint")


# ---------------------------------------------------------------------------
# TODO 4: Implement the GET /health endpoint.
#
# Return: {"status": "ok", "graph": "ready" if _graph else "not initialized"}
# ---------------------------------------------------------------------------
@app.get("/health")
def health():
    raise NotImplementedError("TODO 4: Implement the /health endpoint")


# ---------------------------------------------------------------------------
# Static frontend — MUST be mounted last (FastAPI matches routes in order;
# if StaticFiles is first it shadows /chat and /health).
# ---------------------------------------------------------------------------
app.mount("/", StaticFiles(directory="frontend", html=True), name="static")
