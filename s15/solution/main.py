"""
WealthDesk -- Session 15: FastAPI Backend (US-16)
==================================================

What this file does
  Wraps the WealthDesk LangGraph agent in a FastAPI HTTP API so any frontend
  (web app, mobile app, or another service) can call it over REST.

Architecture
  ┌─────────────────┐    REST/JSON     ┌─────────────────┐    SSE/MCP    ┌──────────────┐
  │  Browser / app  │ ──────────────►  │  FastAPI :8000  │ ─────────────►│  MCP :8001   │
  │  (index.html)   │ ◄──────────────  │  (this file)    │ ◄─────────────│  mcp_server  │
  └─────────────────┘                  └─────────────────┘               └──────────────┘

Start order
  1. python mcp_server.py          # starts MCP SSE server on :8001
  2. uvicorn main:app --reload     # starts FastAPI on :8000
  3. open http://localhost:8000    # frontend served automatically

Endpoints
  POST /chat          — send a message, get a response
  GET  /health        — liveness check
  GET  /              — serves frontend/index.html
"""

import os
import sys
from contextlib import asynccontextmanager

from dotenv import load_dotenv
load_dotenv()

if not os.getenv("GROQ_API_KEY"):
    print("ERROR: GROQ_API_KEY not found. Copy .env.example to .env and fill in your key.", file=sys.stderr)
    sys.exit(1)

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.memory import MemorySaver
from pydantic import BaseModel

from wealthdesk.agent import build_graph
from wealthdesk.tools import init_mcp_tools

# ---------------------------------------------------------------------------
# App lifecycle — build graph once at startup
# ---------------------------------------------------------------------------

_graph = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _graph
    await init_mcp_tools()
    _graph = build_graph(checkpointer=MemorySaver())
    print("[WealthDesk API] Graph ready.")
    yield
    print("[WealthDesk API] Shutting down.")


app = FastAPI(title="WealthDesk API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],       # tighten to your domain in production
    allow_credentials=False,   # cannot be True when allow_origins=["*"] — browser rejects it
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Request / Response schemas
# ---------------------------------------------------------------------------


class ChatRequest(BaseModel):
    message:   str
    thread_id: str = "default"


class ChatResponse(BaseModel):
    response:          str
    specialist:        str
    blocked_reason:    str
    compliance_status: str


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    if _graph is None:
        raise HTTPException(status_code=503, detail="Agent not ready. Try again in a moment.")
    if not req.message.strip():
        raise HTTPException(status_code=400, detail="message cannot be empty")

    result = _graph.invoke(
        {
            "customer_message":  req.message,
            "response":          "",
            "history":           [],
            "query_type":        "",
            "retrieved_docs":    [],
            "specialist":        "",
            "compliance_status": "",
            "blocked_reason":    "",
        },
        config={"configurable": {"thread_id": req.thread_id}},
    )
    return ChatResponse(
        response=result.get("response", ""),
        specialist=result.get("specialist", ""),
        blocked_reason=result.get("blocked_reason", ""),
        compliance_status=result.get("compliance_status", ""),
    )


@app.get("/health")
def health():
    return {"status": "ok", "graph": "ready" if _graph else "not initialized"}


# ---------------------------------------------------------------------------
# Serve the web frontend from ./frontend/
# ---------------------------------------------------------------------------

app.mount("/", StaticFiles(directory="frontend", html=True), name="static")
