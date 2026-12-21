"""
S16 — Ingest SEBI regulation documents into a dedicated ChromaDB vectorstore.

Run this ONCE before starting the agent:
  cd s17/solution
  python ingest_sebi.py

What it does
  1. Reads all .md files from data/sebi_regulations/
  2. Splits into chunks (800 chars, 100 overlap — slightly larger than product docs
     so regulation sections stay together)
  3. Embeds with all-MiniLM-L6-v2 (same model as the product vectorstore)
  4. Persists to data/sebi_vectorstore/

The SEBI vectorstore is separate from the product vectorstore (data/vectorstore/).
Track 1 compliance uses a hard-coded regulation map — no vectorstore needed.
Track 2 compliance uses THIS vectorstore for semantic search.
"""

from pathlib import Path

from langchain_chroma import Chroma
from langchain_community.document_loaders import TextLoader
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

SEBI_REGS_DIR     = Path(__file__).resolve().parent / "data" / "sebi_regulations"
SEBI_VECTORSTORE  = Path(__file__).resolve().parent / "data" / "sebi_vectorstore"
EMBED_MODEL       = "all-MiniLM-L6-v2"

CHUNK_SIZE    = 800
CHUNK_OVERLAP = 100


def ingest():
    reg_files = sorted(SEBI_REGS_DIR.glob("*.md"))
    if not reg_files:
        print(f"[Ingest] No .md files found in {SEBI_REGS_DIR}")
        return

    print(f"[Ingest] Loading {len(reg_files)} regulation file(s)...")
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
    )

    all_docs = []
    for path in reg_files:
        loader = TextLoader(str(path), encoding="utf-8")
        raw    = loader.load()
        chunks = splitter.split_documents(raw)
        for chunk in chunks:
            chunk.metadata["source"] = path.name
        all_docs.extend(chunks)
        print(f"  {path.name}: {len(chunks)} chunks")

    print(f"[Ingest] Total chunks: {len(all_docs)}")
    print("[Ingest] Embedding... (first run may take ~30 seconds)")

    embeddings = HuggingFaceEmbeddings(model_name=EMBED_MODEL)
    db = Chroma.from_documents(
        documents=all_docs,
        embedding=embeddings,
        persist_directory=str(SEBI_VECTORSTORE),
    )

    print(f"[Ingest] Vectorstore saved to {SEBI_VECTORSTORE}")
    print(f"[Ingest] Total documents in store: {db._collection.count()}")


if __name__ == "__main__":
    ingest()
