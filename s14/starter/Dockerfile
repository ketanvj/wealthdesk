# S14 Starter — Docker Deployment
# ================================
# Complete the 5 TODOs below, then verify your work:
#
#   docker build -t wealthdesk .
#   docker run -p 8501:8501 -e GROQ_API_KEY=$GROQ_API_KEY wealthdesk
#   open http://localhost:8501
#
# Ask "What is the home loan rate?" — a streaming response should appear.

# ---------------------------------------------------------------------------
# TODO 1: Choose the base image.
# Use Python 3.11 slim to keep the final image small (~40 MB smaller than full).
# Why slim? No documentation or test files. Same Python, smaller attack surface.
# Replace the ??? below with the correct image name.
# ---------------------------------------------------------------------------
# FROM ???

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential curl \
    && rm -rf /var/lib/apt/lists/*

# ---------------------------------------------------------------------------
# TODO 2: Set the working directory inside the container.
# All subsequent COPY and RUN commands run relative to this path.
# Without WORKDIR, '.' refers to the filesystem root (/).
# Use /app as the working directory.
# ---------------------------------------------------------------------------
# WORKDIR ???

COPY requirements.txt .

# ---------------------------------------------------------------------------
# TODO 3: Install Python dependencies.
# Use pip with the --no-cache-dir flag so downloaded wheel files are NOT stored
# in the image (saves ~100 MB). This layer is cached unless requirements.txt changes.
# ---------------------------------------------------------------------------
# RUN pip install ???

# Pre-download the sentence-transformers embedding model so the first query is instant.
# Without this, the model (~90 MB) downloads at first use — a ~30-second cold start.
RUN python -c "from sentence_transformers import SentenceTransformer; \
               SentenceTransformer('all-MiniLM-L6-v2')"

# ---------------------------------------------------------------------------
# TODO 4: Copy the application files and build the data layer.
# You need to copy: app.py, the wealthdesk/ package, mcp_server.py, and data/.
# After copying, run seed.py and ingest.py to bake the SQLite DB and ChromaDB
# vectorstore into the image (so the container needs no external database).
#
# Hint: COPY source destination   (e.g. COPY app.py .)
# Hint: RUN python data/seed.py && python data/ingest.py
# ---------------------------------------------------------------------------
# COPY ???
# RUN ???

# ---------------------------------------------------------------------------
# TODO 5: Expose the port and define the startup command.
#
# EXPOSE documents which port Streamlit listens on (8501). It does NOT open
# the port — that is what -p 8501:8501 does at runtime. EXPOSE is documentation.
#
# CMD must use exec form ["cmd", "arg1", "arg2"] so signals (Ctrl+C, SIGTERM)
# reach Streamlit directly. Shell form (CMD streamlit run ...) routes signals
# through /bin/sh, so the container doesn't stop cleanly.
#
# Critical: add --server.address=0.0.0.0 so Streamlit binds to all interfaces.
# Without it, Streamlit binds to 127.0.0.1 inside the container and
# http://localhost:8501 on the host gets "Connection refused".
# ---------------------------------------------------------------------------
# EXPOSE ???
# HEALTHCHECK --interval=30s --timeout=10s --start-period=20s --retries=3 \
#     CMD curl -f http://localhost:8501/_stcore/health || exit 1
# CMD ["streamlit", "run", "app.py", ???]
