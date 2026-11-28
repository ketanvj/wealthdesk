from typing import TypedDict


class WealthDeskState(TypedDict):
    """Base state — matches S10 exactly. Used by the specialist sub-graphs."""
    customer_message: str
    response:         str
    history:          list[dict]
    query_type:       str
    retrieved_docs:   list[str]
    specialist:       str


# ---------------------------------------------------------------------------
# TODO 1 of 6 — Extend WealthDeskState for compound-query handling
# ---------------------------------------------------------------------------
# S10B needs two extra fields on top of the six above:
#
#   intents:       list[str]
#       Populated by classify_compound when query_type == "COMPOUND".
#       Example: ["RATES", "POLICY"]
#
#   sub_responses: list[dict]
#       One entry per specialist invoked in split_query.
#       Example: [{"specialist": "rates_agent", "response": "..."},
#                 {"specialist": "documents_agent", "response": "..."}]
#
# TypedDict supports inheritance — add both fields to WealthDeskSplitterState:
#
#   class WealthDeskSplitterState(WealthDeskState):
#       intents:       list[str]
#       sub_responses: list[dict]
# ---------------------------------------------------------------------------
class WealthDeskSplitterState(WealthDeskState):
    raise NotImplementedError("TODO 1: add intents and sub_responses fields")
