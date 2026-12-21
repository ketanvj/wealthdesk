"""
Output sanitisation — no LLM or MCP dependency.
Importable in tests without a running MCP server.
"""
import re

from .config import OUTPUT_INJECTION_PATTERNS

SAFE_FALLBACK = (
    "I encountered an issue generating a safe response. "
    "Please rephrase your query or contact BNB support at 1800-XXX-XXXX. "
    "WealthDesk | Bharat National Bank"
)

_output_compiled = [re.compile(p, re.IGNORECASE) for p in OUTPUT_INJECTION_PATTERNS]


def _sanitise_output(text: str) -> str:
    for rx in _output_compiled:
        if rx.search(text):
            print(f"[WealthDesk] Output sanitisation: flagged pattern '{rx.pattern}'")
            return SAFE_FALLBACK
    return text
