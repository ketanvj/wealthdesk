"""
WealthDesk S17 — Production Security Hardening
===============================================

What's new vs S16:
  1. Pydantic Settings  — secrets validated at startup; server refuses to start
                          if GROQ_API_KEY is missing or is a placeholder
  2. Rate limiting      — slowapi: 30 req/min per IP, 10 req/min per thread_id
  3. Spend cap          — token budget tracker; circuit breaker returns HTTP 503
                          when hourly or daily budget is exhausted
  4. Output sanitisation — nodes.py sanitises every LLM response before it
                           reaches this file (transparent to the API layer)

Start order (same as S16):
  1. python mcp_server.py          # MCP SSE server on :8001
  2. uvicorn main:app --reload     # FastAPI on :8000
  3. open http://localhost:8000

New endpoints:
  GET /budget    — returns current token usage vs budget (for monitoring)
  GET /health    — now includes rate_limit and spend_cap status
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.memory import MemorySaver
from pydantic import BaseModel
from slowapi.errors import RateLimitExceeded

from middleware.rate_limiter import limiter, rate_limit_handler, thread_key
from middleware.spend_cap import SpendCapTracker, estimate_tokens
from wealthdesk.agent import build_graph
from wealthdesk.config import settings  # validated at import — fails fast if misconfigured
from wealthdesk.tools import init_mcp_tools

# ---------------------------------------------------------------------------
# App lifecycle
# ---------------------------------------------------------------------------

_graph   = None
_spend   = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _graph, _spend
    await init_mcp_tools()
    _graph = build_graph(checkpointer=MemorySaver())
    _spend = SpendCapTracker(
        hourly_budget=settings.hourly_token_budget,
        daily_budget=settings.daily_token_budget,
    )
    print(
        f"[WealthDesk S17] Ready. "
        f"Budget: {settings.hourly_token_budget:,}/hr, "
        f"{settings.daily_token_budget:,}/day"
    )
    yield
    print("[WealthDesk S17] Shutting down.")


app = FastAPI(title="WealthDesk S17 API", version="1.0.0", lifespan=lifespan)

# Rate limiter state
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Schemas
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
@limiter.limit(settings.rate_limit_per_ip)                       # per-IP limit
@limiter.limit(settings.rate_limit_per_thread, key_func=thread_key)  # per-thread limit
def chat(request: Request, req: ChatRequest):
    if not req.message.strip():
        raise HTTPException(status_code=400, detail="message cannot be empty")

    # Expose thread_id to the thread_key() rate-limit key function
    request.state.thread_id = req.thread_id

    # Spend cap circuit breaker — check before making any LLM call
    allowed, reason = _spend.check()
    if not allowed:
        raise HTTPException(
            status_code=503,
            detail=f"Service temporarily unavailable: {reason}",
            headers={"Retry-After": "3600"},
        )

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

    # Record token usage (estimated from combined input+output length)
    tokens = estimate_tokens(req.message) + estimate_tokens(result.get("response", ""))
    _spend.record(tokens)

    return ChatResponse(
        response=result.get("response", ""),
        specialist=result.get("specialist", ""),
        blocked_reason=result.get("blocked_reason", ""),
        compliance_status=result.get("compliance_status", ""),
    )


@app.get("/health")
def health():
    budget_status = _spend.status() if _spend else {}
    return {
        "status":     "ok",
        "graph":      "ready" if _graph else "not initialized",
        "spend_cap":  budget_status,
    }


@app.get("/budget")
def budget():
    """Token usage dashboard — wire this to Grafana or a cron alert."""
    if not _spend:
        raise HTTPException(status_code=503, detail="Budget tracker not initialized")
    status = _spend.status()
    status["warnings"] = []
    if status["hourly"]["pct"] > 80:
        status["warnings"].append(
            f"Hourly budget at {status['hourly']['pct']}% — approaching limit"
        )
    if status["daily"]["pct"] > 80:
        status["warnings"].append(
            f"Daily budget at {status['daily']['pct']}% — approaching limit"
        )
    return status


# ---------------------------------------------------------------------------
# Frontend (must be last — wildcard mount shadows everything above)
# ---------------------------------------------------------------------------

app.mount("/", StaticFiles(directory="frontend", html=True), name="static")
