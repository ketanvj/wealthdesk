"""
S17 — Rate Limiting Middleware
==============================

Uses slowapi (a Starlette/FastAPI wrapper around limits).
Two limits are applied to POST /chat:

  1. Per-IP: 30 requests / minute  (protects against scripted abuse)
  2. Per-thread: 10 requests / minute  (limits a single session from
     hammering the LLM, even through a proxy or shared IP)

Why two dimensions?
  Per-IP alone: a shared office NAT or VPN makes 50 users look like one.
  Per-thread alone: a bot can rotate thread_ids trivially.
  Combined: both vectors are covered.

Usage (in main.py):
  from middleware.rate_limiter import limiter, thread_key, rate_limit_handler
  app.state.limiter = limiter
  app.add_exception_handler(RateLimitExceeded, rate_limit_handler)

  @app.post("/chat")
  @limiter.limit("30/minute")                    # per-IP
  @limiter.limit("10/minute", key_func=thread_key)  # per-thread
  def chat(request: Request, req: ChatRequest): ...
"""

from fastapi import Request
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

# Primary limiter — keyed by client IP
limiter = Limiter(key_func=get_remote_address)


def thread_key(request: Request) -> str:
    """Extract thread_id from the JSON body for per-thread rate limiting.

    Falls back to IP if body is not yet parsed (e.g. during middleware phase).
    The body is available after FastAPI parses it in the route handler, so
    this key_func is called after the request body is accessible.
    """
    # request.state is populated by the route handler before limit check
    thread_id = getattr(request.state, "thread_id", None)
    if thread_id:
        return f"thread:{thread_id}"
    return get_remote_address(request)


async def rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """Return a structured 429 with Retry-After header instead of slowapi's plain text."""
    retry_after = getattr(exc, "retry_after", 60)
    return JSONResponse(
        status_code=429,
        content={
            "error":       "rate_limit_exceeded",
            "detail":      f"Too many requests. Retry after {retry_after} seconds.",
            "retry_after": retry_after,
        },
        headers={"Retry-After": str(retry_after)},
    )
