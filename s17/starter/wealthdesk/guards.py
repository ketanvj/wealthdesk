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
    # TODO 8: Iterate over _output_compiled. If any pattern matches text,
    # print a warning and return SAFE_FALLBACK. Otherwise return text unchanged.
    # Hint: use rx.search(text) to check each compiled pattern.
    raise NotImplementedError("TODO 8: _sanitise_output not implemented")
