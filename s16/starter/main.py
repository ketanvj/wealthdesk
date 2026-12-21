"""
WealthDesk S17 — FastAPI Backend with Tier 2 SEBI Compliance
============================================================

Same as S16 except:
  - Response includes sebi_citations (regulation sources the judge consulted)
  - Start order requires ingest_sebi.py to have been run first

Start order
  1. python ingest_sebi.py        # one-time: build SEBI regulation vectorstore
  2. python mcp_server.py         # starts MCP SSE server on :8001
  3. uvicorn main:app --reload    # starts FastAPI on :8000
  4. open http://localhost:8000
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.memory import MemorySaver
from pydantic import BaseModel

from wealthdesk.agent import build_graph
from wealthdesk.tools import init_mcp_tools

_graph = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _graph
    await init_mcp_tools()
    _graph = build_graph(checkpointer=MemorySaver())
    print("[WealthDesk S17 API] Graph ready with Tier 2 compliance.")
    yield
    print("[WealthDesk S17 API] Shutting down.")


app = FastAPI(title="WealthDesk S17 API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    message:   str
    thread_id: str = "default"


class ChatResponse(BaseModel):
    response:          str
    specialist:        str
    blocked_reason:    str
    compliance_status: str
    sebi_citations:    list[str]  # S17: regulation sources the judge consulted


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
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
            "sebi_citations":    [],
        },
        config={"configurable": {"thread_id": req.thread_id}},
    )
    return ChatResponse(
        response=result.get("response", ""),
        specialist=result.get("specialist", ""),
        blocked_reason=result.get("blocked_reason", ""),
        compliance_status=result.get("compliance_status", ""),
        sebi_citations=result.get("sebi_citations", []),
    )


@app.get("/health")
def health():
    return {"status": "ok", "graph": "ready" if _graph else "not initialized"}


app.mount("/", StaticFiles(directory="frontend", html=True), name="static")
