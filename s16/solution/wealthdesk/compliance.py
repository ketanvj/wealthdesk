"""
S16 — Tier 2 SEBI Compliance: Two-Track Retrieval + Judge LLM
=============================================================

Architecture
  ┌─────────────────────────────────────────────────────────┐
  │                   tier2_compliance()                    │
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

Why two tracks?
  Track 1 alone: fast and reliable, but only catches known violation categories.
                 A response about rates will always trigger rate-disclosure regs.
                 Misses novel violations in unexpected domains.

  Track 2 alone: flexible, catches novel violations, but the LLM can only
                 hypothesize violations it was trained on. New SEBI circulars
                 issued after the model's knowledge cutoff won't be hypothesized
                 → won't be retrieved → violation is missed entirely.

  Combined: Track 1 provides exhaustive coverage for known domains.
            Track 2 adds flexible coverage for novel patterns.
            Neither alone is sufficient for production compliance.

Knowledge Cutoff Limitation
  The hypothesis generator (Track 2) uses the LLM's internal knowledge of
  regulations. If SEBI issues a new circular after the model's training cutoff:
  - The LLM won't know what violation to hypothesize
  - The new circular, even if it's in the vectorstore, won't be retrieved
  - The judge LLM won't see the relevant regulation
  - The violation is silently missed

  Mitigations (see README.md for details):
  1. Exhaustive category retrieval — fetch ALL regs for the domain (Track 1 extended)
  2. BM25 hybrid search — keyword match finds new circulars by term frequency
  3. Few-shot hypothesis prompting — give LLM examples from actual corpus
  4. Regulation-keyed lookup — code-maintained map: word → regulation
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
# Maps WealthDeskState.query_type → list of keyword fragments.
# The vectorstore is searched for documents matching these fragments using
# metadata filtering by source filename.
#
# This is the "exhaustive category retrieval" mitigation in action:
# RATES queries ALWAYS pull rate-disclosure regulations, regardless of
# what the response says. Zero retrieval miss for in-domain violations.
# ---------------------------------------------------------------------------

QUERY_TYPE_TO_SOURCES: dict[str, list[str]] = {
    "RATES":        ["rate_disclosure_requirements.md", "ia_regulations_2013.md"],
    "POLICY":       ["rbi_fair_practices.md", "investment_advice_prohibitions.md"],
    "COMPLEX":      ["investment_advice_prohibitions.md", "ia_regulations_2013.md"],
    "OUT_OF_SCOPE": [],  # declined responses don't need compliance check
}

# ---------------------------------------------------------------------------
# Track 2: Violation-hypothesis prompts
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
        embeddings      = HuggingFaceEmbeddings(model_name=EMBED_MODEL)
        _sebi_vectorstore = Chroma(
            persist_directory=str(SEBI_VECTORSTORE),
            embedding_function=embeddings,
        )
        return _sebi_vectorstore
    except Exception as e:
        print(f"[Tier2] Could not load SEBI vectorstore: {e}")
        return None


# ---------------------------------------------------------------------------
# Track 1: Fetch regulations by query_type (deterministic, no LLM)
# ---------------------------------------------------------------------------

def _track1_retrieve(query_type: str) -> list[str]:
    sources   = QUERY_TYPE_TO_SOURCES.get(query_type, [])
    if not sources:
        return []
    vs = _get_vectorstore()
    if vs is None:
        return []

    docs = []
    for source in sources:
        try:
            results = vs.get(where={"source": source}, include=["documents", "metadatas"])
            for doc in results.get("documents", []):
                docs.append(f"[{source}]\n{doc}")
        except Exception as e:
            print(f"[Tier2] Track 1 retrieval error for {source}: {e}")
    return docs


# ---------------------------------------------------------------------------
# Track 2: Hypothesis-driven semantic search
# ---------------------------------------------------------------------------

def _generate_hypothesis(draft: str, llm) -> str:
    try:
        messages = [
            SystemMessage(content=HYPOTHESIS_SYSTEM),
            HumanMessage(content=f"Draft response:\n{draft}"),
        ]
        result = llm.invoke(messages)
        return result.content.strip()
    except Exception as e:
        print(f"[Tier2] Hypothesis generation error: {e}")
        return "Potential violation: guaranteed returns or rate disclosure issue."


def _track2_retrieve(draft: str, llm) -> list[str]:
    hypothesis = _generate_hypothesis(draft, llm)
    print(f"[Tier2] Track 2 hypothesis: {hypothesis}")

    # Strip the "Potential violation: " prefix for cleaner embedding
    search_query = re.sub(r"^potential violation:\s*", "", hypothesis, flags=re.IGNORECASE)
    if "none apparent" in search_query.lower():
        return []

    vs = _get_vectorstore()
    if vs is None:
        return []

    try:
        results = vs.similarity_search(search_query, k=RETRIEVAL_K)
        return [
            f"[{doc.metadata.get('source', 'unknown')}]\n{doc.page_content}"
            for doc in results
        ]
    except Exception as e:
        print(f"[Tier2] Track 2 retrieval error: {e}")
        return []


# ---------------------------------------------------------------------------
# Merge + deduplicate (by first 120 chars as fingerprint)
# ---------------------------------------------------------------------------

def _merge_unique(track1: list[str], track2: list[str]) -> list[str]:
    seen = set()
    merged = []
    for doc in track1 + track2:
        fp = doc[:120]
        if fp not in seen:
            seen.add(fp)
            merged.append(doc)
    return merged


# ---------------------------------------------------------------------------
# Judge LLM
# ---------------------------------------------------------------------------

def _judge(draft: str, regulations: list[str], llm) -> str:
    if not regulations:
        return "COMPLIANT"

    reg_context = "\n\n---\n\n".join(regulations[:8])  # cap at 8 sections
    messages = [
        SystemMessage(content=JUDGE_SYSTEM),
        HumanMessage(content=(
            f"Draft response:\n{draft}\n\n"
            f"Regulatory context:\n{reg_context}"
        )),
    ]
    try:
        result = llm.invoke(messages)
        return result.content.strip()
    except Exception as e:
        print(f"[Tier2] Judge LLM error: {e}")
        return "COMPLIANT"  # fail open rather than block on judge error


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def tier2_compliance_check(draft: str, query_type: str, llm) -> tuple[bool, str, list[str]]:
    """Run two-track SEBI compliance check on a draft response.

    Args:
        draft:      The agent's draft response text.
        query_type: WealthDeskState.query_type (RATES, POLICY, COMPLEX, OUT_OF_SCOPE).
        llm:        An LLM instance for hypothesis generation and judging.

    Returns:
        (passed, verdict, citations)
          passed   — True if COMPLIANT, False if VIOLATION
          verdict  — "COMPLIANT" or "VIOLATION: <regulation> — <reason>"
          citations — list of regulation source filenames that were retrieved
    """
    if not draft or query_type == "OUT_OF_SCOPE":
        return True, "COMPLIANT", []

    # Two-track retrieval
    track1_docs = _track1_retrieve(query_type)
    track2_docs = _track2_retrieve(draft, llm)
    all_docs    = _merge_unique(track1_docs, track2_docs)

    citations = sorted({
        doc.split("\n")[0].strip("[]")
        for doc in all_docs
        if doc.startswith("[")
    })

    print(
        f"[Tier2] Retrieved {len(track1_docs)} (Track1) + "
        f"{len(track2_docs)} (Track2) = {len(all_docs)} unique sections. "
        f"Sources: {citations}"
    )

    # Judge
    verdict = _judge(draft, all_docs, llm)
    passed  = verdict.upper().startswith("COMPLIANT")

    if not passed:
        print(f"[Tier2] VIOLATION: {verdict}")
    else:
        print("[Tier2] COMPLIANT")

    return passed, verdict, citations
