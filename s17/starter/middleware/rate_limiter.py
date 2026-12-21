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
    """
    # TODO 3: Return "thread:<thread_id>" if request.state has thread_id set,
    # otherwise fall back to get_remote_address(request).
    # Hint: use getattr(request.state, "thread_id", None)
    raise NotImplementedError("TODO 3: thread_key not implemented")


async def rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """Return a structured 429 with Retry-After header instead of slowapi's plain text."""
    # TODO 4: Return a JSONResponse with:
    #   status_code=429
    #   content={"error": "rate_limit_exceeded", "detail": "...", "retry_after": <int>}
    #   headers={"Retry-After": str(retry_after)}
    # Hint: use getattr(exc, "retry_after", 60) to get the retry_after value.
    raise NotImplementedError("TODO 4: rate_limit_handler not implemented")
