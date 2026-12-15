FROM python:3.11-slim

WORKDIR /app

# Layer 2a: Python dependencies (slow — cached unless requirements.txt changes)
COPY requirements.txt .
# Install CPU-only PyTorch first — prevents pip from pulling the 2 GB CUDA build.
# build-essential is removed in the same layer so it doesn't bloat the final image.
RUN apt-get update && apt-get install -y --no-install-recommends build-essential curl \
    && pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt \
    && apt-get purge -y --auto-remove build-essential \
    && rm -rf /var/lib/apt/lists/*

# Layer 2b: Pre-download embedding model so the first query is instant.
# Without this, sentence-transformers downloads ~90 MB at first use — a 30s cold-start.
RUN python -c "from sentence_transformers import SentenceTransformer; \
               SentenceTransformer('all-MiniLM-L6-v2')"

# Layer 3: Application code + data (fast to rebuild after a code change)
COPY app.py .
COPY wealthdesk/ wealthdesk/
COPY mcp_server.py .
COPY data/ data/
RUN python data/seed.py && python data/ingest.py

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=10s --start-period=20s --retries=3 \
    CMD curl -f http://localhost:8501/_stcore/health || exit 1

CMD ["streamlit", "run", "app.py", \
     "--server.port=8501", \
     "--server.address=0.0.0.0", \
     "--server.headless=true", \
     "--browser.gatherUsageStats=false"]
