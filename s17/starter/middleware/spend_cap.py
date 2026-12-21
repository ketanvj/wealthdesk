"""
S17 — Spend Cap Middleware
==========================

Tracks token usage across all LLM calls and opens a circuit breaker when
the configured budget is exceeded. This prevents runaway LLM costs from
bugs, prompt injection, or abusive usage.

Two budgets run in parallel:
  - Hourly  — catches sudden spikes (a stuck loop, a bad prompt)
  - Daily   — enforces the overall cost envelope

Both reset automatically at the boundary (top of hour / midnight UTC).

How it integrates:
  1. Before /chat calls the graph: SpendCapTracker.check() — returns False
     if either budget is exhausted → return HTTP 503 immediately (no LLM call).
  2. After the graph returns: SpendCapTracker.record(tokens) — updates counters.
  3. GET /budget — exposes current usage for monitoring dashboards.

Token estimation:
  We don't have access to the Groq response's exact token count without
  inspecting the raw HTTP response. A simple heuristic works for budgeting:
    estimated_tokens = len(response_text.split()) * 1.3
  For production, use the usage field from the LLM API response.
"""

import threading
from datetime import datetime, timezone


class SpendCapTracker:
    def __init__(self, hourly_budget: int, daily_budget: int):
        self._lock         = threading.Lock()
        self.hourly_budget = hourly_budget
        self.daily_budget  = daily_budget

        self._hourly_used  = 0
        self._daily_used   = 0
        self._hour_key     = self._current_hour()
        self._day_key      = self._current_day()

    # ── Key helpers ───────────────────────────────────────────────────────────

    @staticmethod
    def _current_hour() -> str:
        now = datetime.now(timezone.utc)
        return f"{now.date()}-{now.hour:02d}"

    @staticmethod
    def _current_day() -> str:
        return str(datetime.now(timezone.utc).date())

    # ── Internal reset (call while holding lock) ──────────────────────────────

    def _reset_if_needed(self) -> None:
        hour = self._current_hour()
        day  = self._current_day()
        if hour != self._hour_key:
            self._hourly_used = 0
            self._hour_key    = hour
        if day != self._day_key:
            self._daily_used = 0
            self._day_key    = day

    # ── Public API ─────────────────────────────────────────────────────────────

    def check(self) -> tuple[bool, str]:
        """Return (allowed, reason). allowed=False opens the circuit."""
        # TODO 5: Acquire self._lock, call _reset_if_needed(), then:
        # - If _hourly_used >= hourly_budget: return (False, "Hourly token budget exhausted ...")
        # - If _daily_used >= daily_budget:   return (False, "Daily token budget exhausted ...")
        # - Otherwise: return (True, "")
        raise NotImplementedError("TODO 5: check() not implemented")

    def record(self, tokens: int) -> None:
        """Record token usage after a successful LLM call."""
        # TODO 6: Acquire self._lock, call _reset_if_needed(), then add tokens
        # to both _hourly_used and _daily_used.
        raise NotImplementedError("TODO 6: record() not implemented")

    def status(self) -> dict:
        """Return current usage for the /budget endpoint."""
        # TODO 7: Acquire self._lock, call _reset_if_needed(), then return a dict:
        # {
        #   "hourly": {"used": ..., "budget": ..., "pct": ...},
        #   "daily":  {"used": ..., "budget": ..., "pct": ...},
        # }
        # pct = round(100 * used / budget, 1)
        raise NotImplementedError("TODO 7: status() not implemented")


def estimate_tokens(text: str) -> int:
    """Rough token estimate without tiktoken. Accurate within ~15% for English text."""
    return max(1, int(len(text.split()) * 1.3))
