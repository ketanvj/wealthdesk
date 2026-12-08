# WealthDesk — In-Class Build

**Agentic AI Engineering, Batch 2 (October 2026)**

WealthDesk is the AI banking assistant for Bharat National Bank (BNB) that you build
session by session across the course. By Session 14 it is a production-ready multi-agent
system with a Streamlit UI, ChromaDB RAG, SQLite tool calls, MCP integration, compliance
filtering, security guardrails, LangSmith observability, and a Docker deployment.

---

## Getting Started

**Step 1 -- Fork this repo** (click Fork at the top right on GitHub). This gives you your own copy where you can save your work.

**Step 2 -- Clone your fork** (replace `YOUR_USERNAME` with your GitHub username):
```
git clone https://github.com/YOUR_USERNAME/wealthdesk.git
cd wealthdesk
```

**Step 3 -- Add the instructor repo as upstream** so you can pull new session files before each class:
```
git remote add upstream https://github.com/ketanvj/wealthdesk.git
```

**Step 4 -- Switch to the Batch 2 branch:**
```
git checkout -b cohort2 --track upstream/cohort2
```

**Before each session**, pull the latest starter files:
```
git pull upstream cohort2
```

**After working in class**, save your code to your fork:
```
git add .
git commit -m "Session X work"
git push
```

---

## What You Need Before Session 1

1. Python 3.11 or later
2. A Groq API key (free tier): https://console.groq.com/keys
3. VS Code with the Python extension

**Setup (run once, before Session 1):**

```
# Step 1 -- Create a virtual environment (required)
# Mac:     python3 -m venv .venv && source .venv/bin/activate
# Windows: python -m venv .venv && .venv\Scripts\activate

# Step 2 -- Install packages
pip install -r requirements.txt

# Step 3 -- Create your .env
# Mac:     cp .env.example .env
# Windows: copy .env.example .env
# Edit .env and add your actual Groq API key
```

**Seed the database and vector store (run once, before Session 1):**

```
python data/seed.py
python data/ingest.py
```

**Verify your setup:**

```
python test_setup.py
```

All checks should show OK. Take a screenshot and post it in the WhatsApp group.

---

## Folder Structure

```
wealthdesk/
  data/
    documents/          5 BNB policy documents (ChromaDB source)
    seed.py             Creates and seeds data/bnb_data.db
    ingest.py           Ingests documents into data/vectorstore/
    bnb_data.db         Generated -- do not commit (in .gitignore)
    vectorstore/        Generated -- do not commit (in .gitignore)

  s01/                  Session 1: Basic Conversational Agent
    starter/            Your starting point -- fill in the TODOs
      wealthdesk/       The agent package (agent.py, nodes.py, config.py, state.py, tools.py)
      langgraph.json    LangGraph Studio config
    solution/           Reference solution (same package layout)
    tests/test_s01.py   Unit tests (run with: pytest s01/tests/ -v)

  s02/ ... s14/         Added as the course progresses

  requirements.txt      All packages for all sessions (install once)
  .env.example          Template for your .env file
  .gitignore            Excludes .env, database, and vector store from git
```

---

## Session Map

| Session | What You Build |
|---|---|
| Pre-S1 | Data layer: SQLite + ChromaDB setup (seed.py, ingest.py) |
| S1 | Terminal chatbot: single-turn Groq LLM + LangGraph |
| S2 | Multi-turn memory with LangGraph checkpointer |
| S3 | Query routing: POLICY / RATES / COMPLEX / OUT_OF_SCOPE |
| S4 | ChromaDB RAG: policy document retrieval + LangSmith tracing |
| S5 | SQLite tool calls: live rate and branch lookup |
| S6 | Baseline evaluation: LLM-as-judge with LangSmith Evaluate |
| S7 | MCP server: expose SQLite tools over the MCP protocol |
| S8 | MCP agent: call tools via MCP in a LangGraph while-loop |
| S9 | Compliance filter (SEBI/DPDP) + LangSmith tracing |
| S10 | Multi-agent: Supervisor → Documents Agent + Rates Agent |
| S11 | Compliance as a standalone subgraph agent |
| S12 | Streamlit chat UI + Human-in-the-Loop (HITL) approval flow |
| S12b | Persistent cross-session memory with SqliteSaver |
| S13 | Security and guardrails: PII detection, prompt injection, LlamaGuard |
| S14 | Cloud deployment: Dockerfile + Docker run + Streamlit Community Cloud |

---

## Running the Tests

```
# From the wealthdesk/ directory -- run one session at a time:
pytest s01/tests/ -v
pytest s02/tests/ -v

# Tests do not require a live Groq API key -- the LLM is mocked.
# You can also run multiple sessions together:
pytest s01/tests/ s02/tests/ s03/tests/ -v
```

---

## Important Rules

- Never commit your `.env` file. It contains your API key.
- Always run scripts from the `wealthdesk/` directory, not from inside a subfolder.
- If you accidentally expose an API key on GitHub, rotate it immediately at the provider's console.
- When in doubt about a rate or policy, the database is the source of truth -- not the documents, not the system prompt.

---

## Getting Help

Post in the WhatsApp group. Include: the error message, which script you were running,
and which operating system you are on.
