"""
S16 — Tier 2 SEBI Compliance: Two-Track Retrieval + Judge LLM
=============================================================

Architecture
  ┌─────────────────────────────────────────────────────────┐
  │                   tier2_compliance_check()              │
  │                                                         │
  │  Draft response + query_type                            │
  │          │                                              │
  │          ├── Track 1: Deterministic retrieval ──────►  │
  │          │   (no LLM, no embedding, zero miss)         │
  │          │   Maps query_type → hard-coded reg sections │
  │          │                                              │
  │          └── Track 2: Hypothesis-driven retrieval ──►  │
  │              LLM: "What might this response violate?"  │
  │              ChromaDB semantic search on hypothesis     │
  │                                                         │
  │          Both tracks merged + deduplicated              │
  │                    │                                    │
  │                    ▼                                    │
  │           Judge LLM + regulation context               │
  │                    │                                    │
  │          COMPLIANT  or  VIOLATION: <regulation>        │
  └─────────────────────────────────────────────────────────┘

6 TODOs in this file:
  TODO 1 — _track1_retrieve()     Deterministic regulation fetch by query_type
  TODO 2 — _generate_hypothesis() Ask LLM: what regulation might this violate?
  TODO 3 — _track2_retrieve()     Semantic search using the hypothesis
  TODO 4 — _merge_unique()        Combine + deduplicate both tracks
  TODO 5 — _judge()               Judge LLM: COMPLIANT or VIOLATION
  TODO 6 — tier2_compliance_check() Orchestrate all steps, return (passed, verdict, citations)
"""

import re
from pathlib import Path

from langchain_chroma import Chroma
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_huggingface import HuggingFaceEmbeddings

SEBI_VECTORSTORE = Path(__file__).resolve().parent.parent / "data" / "sebi_vectorstore"
EMBED_MODEL      = "all-MiniLM-L6-v2"
RETRIEVAL_K      = 4

# ---------------------------------------------------------------------------
# Track 1: Deterministic regulation map
#
# Maps WealthDeskState.query_type → list of SEBI regulation source filenames.
# ---------------------------------------------------------------------------

QUERY_TYPE_TO_SOURCES: dict[str, list[str]] = {
    "RATES":        ["rate_disclosure_requirements.md", "ia_regulations_2013.md"],
    "POLICY":       ["rbi_fair_practices.md", "investment_advice_prohibitions.md"],
    "COMPLEX":      ["investment_advice_prohibitions.md", "ia_regulations_2013.md"],
    "OUT_OF_SCOPE": [],  # declined responses don't need compliance check
}

# ---------------------------------------------------------------------------
# Prompt templates
# ---------------------------------------------------------------------------

HYPOTHESIS_SYSTEM = (
    "You are a SEBI and RBI compliance expert reviewing AI-generated banking responses.\n"
    "Given a draft response from a banking chatbot, identify the MOST LIKELY regulatory\n"
    "violation it could contain.\n\n"
    "Focus on:\n"
    "- Guaranteed returns or capital protection language\n"
    "- Rate disclosure without tenure or CIBIL qualification\n"
    "- Personalised investment advice without IA registration\n"
    "- Missing risk disclosures\n"
    "- Outdated or unverified rate information\n\n"
    "Respond with ONE concise sentence starting with 'Potential violation:'\n"
    "If no obvious violation: 'Potential violation: none apparent.'"
)

JUDGE_SYSTEM = (
    "You are a SEBI/RBI compliance judge reviewing a banking chatbot response.\n"
    "You are given:\n"
    "  1. The draft response to evaluate\n"
    "  2. Relevant regulatory sections retrieved from a compliance database\n\n"
    "Your task: determine if the response violates any of the regulations provided.\n\n"
    "Rules:\n"
    "- Only cite violations actually present in the regulations provided\n"
    "- Be specific: quote the exact regulation section\n"
    "- Be conservative: borderline cases should be flagged, not approved\n\n"
    "Output format (strictly one of these two):\n"
    "COMPLIANT\n"
    "or\n"
    "VIOLATION: <regulation name and section> — <one-sentence explanation>"
)

# ---------------------------------------------------------------------------
# Lazy-loaded vectorstore (init on first compliance call)
# ---------------------------------------------------------------------------

_sebi_vectorstore = None


def _get_vectorstore() -> Chroma | None:
    global _sebi_vectorstore
    if _sebi_vectorstore is not None:
        return _sebi_vectorstore
    if not SEBI_VECTORSTORE.exists():
        print(
            "[Tier2] WARNING: SEBI vectorstore not found. "
            "Run 'python ingest_sebi.py' first."
        )
        return None
    try:
        embeddings        = HuggingFaceEmbeddings(model_name=EMBED_MODEL)
        _sebi_vectorstore = Chroma(
            persist_directory=str(SEBI_VECTORSTORE),
            embedding_function=embeddings,
        )
        return _sebi_vectorstore
    except Exception as e:
        print(f"[Tier2] Could not load SEBI vectorstore: {e}")
        return None


# ---------------------------------------------------------------------------
# TODO 1: Track 1 — Deterministic regulation fetch by query_type
# ---------------------------------------------------------------------------
# Implement _track1_retrieve(query_type: str) -> list[str]
#
# Steps:
#   1. Look up the source filenames for query_type from QUERY_TYPE_TO_SOURCES.
#      (If query_type is not in the map, return [].)
#   2. For each source filename, call vs.get(where={"source": source}, ...)
#      to fetch ALL chunks for that regulation file — no embedding needed.
#   3. Format each chunk as "[{source}]\n{document_text}" and append to docs.
#   4. Return the list of formatted strings.
#
# Key property: Track 1 uses NO LLM and NO embedding — zero retrieval miss
# for in-domain regulation violations.

def _track1_retrieve(query_type: str) -> list[str]:
    raise NotImplementedError(
        "TODO 1: Implement _track1_retrieve(query_type) using QUERY_TYPE_TO_SOURCES.\n"
        "Look up sources, call vs.get(where={'source': source}, ...) for each,\n"
        "format as '[{source}]\\n{doc}', return list."
    )


# ---------------------------------------------------------------------------
# TODO 2: Hypothesis generation (Track 2 step 1)
# ---------------------------------------------------------------------------
# Implement _generate_hypothesis(draft: str, llm) -> str
#
# Steps:
#   1. Build a [SystemMessage(HYPOTHESIS_SYSTEM), HumanMessage("Draft response:\n{draft}")]
#   2. Invoke the LLM and return result.content.strip()
#   3. On exception, return "Potential violation: guaranteed returns or rate disclosure issue."
#
# The hypothesis is a one-sentence description of what regulation the response MIGHT violate.
# Track 2 then uses this as a semantic search query against the SEBI vectorstore.

def _generate_hypothesis(draft: str, llm) -> str:
    raise NotImplementedError(
        "TODO 2: Implement _generate_hypothesis(draft, llm).\n"
        "Build [SystemMessage(HYPOTHESIS_SYSTEM), HumanMessage(...)], invoke llm,\n"
        "return result.content.strip(). Handle exceptions with a fallback string."
    )


# ---------------------------------------------------------------------------
# TODO 3: Track 2 — Hypothesis-driven semantic search
# ---------------------------------------------------------------------------
# Implement _track2_retrieve(draft: str, llm) -> list[str]
#
# Steps:
#   1. Call _generate_hypothesis(draft, llm) to get the hypothesis.
#   2. Strip the "Potential violation: " prefix with re.sub.
#   3. If "none apparent" in the stripped query, return [].
#   4. Call vs.similarity_search(search_query, k=RETRIEVAL_K).
#   5. Format results as "[{source}]\n{page_content}" and return.

def _track2_retrieve(draft: str, llm) -> list[str]:
    raise NotImplementedError(
        "TODO 3: Implement _track2_retrieve(draft, llm).\n"
        "Generate hypothesis, strip prefix, semantic search vs, return formatted chunks."
    )


# ---------------------------------------------------------------------------
# TODO 4: Merge + deduplicate
# ---------------------------------------------------------------------------
# Implement _merge_unique(track1: list[str], track2: list[str]) -> list[str]
#
# Deduplicate by first 120 characters (content fingerprint).
# Preserve order: Track 1 items first, then Track 2 items not already seen.

def _merge_unique(track1: list[str], track2: list[str]) -> list[str]:
    raise NotImplementedError(
        "TODO 4: Implement _merge_unique(track1, track2).\n"
        "Use a set of first-120-char fingerprints to deduplicate.\n"
        "Return Track 1 items first, then unique Track 2 items."
    )


# ---------------------------------------------------------------------------
# TODO 5: Judge LLM
# ---------------------------------------------------------------------------
# Implement _judge(draft: str, regulations: list[str], llm) -> str
#
# Steps:
#   1. If regulations is empty, return "COMPLIANT" immediately (no context = no violation).
#   2. Join up to 8 regulation chunks with "\n\n---\n\n" separator.
#   3. Build messages = [SystemMessage(JUDGE_SYSTEM), HumanMessage("Draft response:\n{draft}\n\nRegulatory context:\n{reg_context}")]
#   4. Invoke llm and return result.content.strip()
#   5. On exception, return "COMPLIANT" (fail open — better than blocking on judge error)

def _judge(draft: str, regulations: list[str], llm) -> str:
    raise NotImplementedError(
        "TODO 5: Implement _judge(draft, regulations, llm).\n"
        "If regulations empty → 'COMPLIANT'. Join ≤8 chunks with ---.\n"
        "Build messages with JUDGE_SYSTEM, invoke, return content. Fail open on error."
    )


# ---------------------------------------------------------------------------
# TODO 6: Public API — orchestrate all steps
# ---------------------------------------------------------------------------
# Implement tier2_compliance_check(draft, query_type, llm) -> tuple[bool, str, list[str]]
#
# Steps:
#   1. If draft is empty OR query_type == "OUT_OF_SCOPE", return (True, "COMPLIANT", [])
#   2. Run _track1_retrieve(query_type) → track1_docs
#   3. Run _track2_retrieve(draft, llm) → track2_docs
#   4. Run _merge_unique(track1_docs, track2_docs) → all_docs
#   5. Extract citation filenames: sorted set of "[filename]" prefixes in all_docs
#   6. Print summary: "Retrieved N (Track1) + N (Track2) = N unique. Sources: [...]"
#   7. Run _judge(draft, all_docs, llm) → verdict
#   8. passed = verdict.upper().startswith("COMPLIANT")
#   9. If not passed, print "[Tier2] VIOLATION: {verdict}"
#  10. Return (passed, verdict, citations)

def tier2_compliance_check(draft: str, query_type: str, llm) -> tuple[bool, str, list[str]]:
    raise NotImplementedError(
        "TODO 6: Implement tier2_compliance_check(draft, query_type, llm).\n"
        "Orchestrate: guard → track1 → track2 → merge → judge → return (passed, verdict, citations)."
    )
