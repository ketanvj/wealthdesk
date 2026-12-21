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
        with self._lock:
            self._reset_if_needed()
            if self._hourly_used >= self.hourly_budget:
                return False, (
                    f"Hourly token budget exhausted "
                    f"({self._hourly_used:,}/{self.hourly_budget:,}). "
                    f"Resets at the top of the next UTC hour."
                )
            if self._daily_used >= self.daily_budget:
                return False, (
                    f"Daily token budget exhausted "
                    f"({self._daily_used:,}/{self.daily_budget:,}). "
                    f"Resets at midnight UTC."
                )
            return True, ""

    def record(self, tokens: int) -> None:
        """Record token usage after a successful LLM call."""
        with self._lock:
            self._reset_if_needed()
            self._hourly_used += tokens
            self._daily_used  += tokens

    def status(self) -> dict:
        """Return current usage for the /budget endpoint."""
        with self._lock:
            self._reset_if_needed()
            return {
                "hourly": {
                    "used":    self._hourly_used,
                    "budget":  self.hourly_budget,
                    "pct":     round(100 * self._hourly_used / self.hourly_budget, 1),
                },
                "daily": {
                    "used":    self._daily_used,
                    "budget":  self.daily_budget,
                    "pct":     round(100 * self._daily_used / self.daily_budget, 1),
                },
            }


def estimate_tokens(text: str) -> int:
    """Rough token estimate without tiktoken. Accurate within ~15% for English text."""
    return max(1, int(len(text.split()) * 1.3))
