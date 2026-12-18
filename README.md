# RepoLens 🔍

**Ask questions about any codebase and get answers that cite the exact files and lines.**

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL_16-pgvector-4169E1?logo=postgresql&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![MCP](https://img.shields.io/badge/MCP-server-black)
![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)

RepoLens is a retrieval-augmented generation (RAG) app for source code. Give it a public GitHub, GitLab or Bitbucket URL (or a local folder) and it indexes the repository into PostgreSQL. You can then ask questions in plain English, such as *"How does authentication work?"* or *"Where is the database connection created?"*. Each answer cites the exact file and line range it is based on, and clicking a citation opens that code.

**What makes it work**

- **Code-aware chunking:** splits files by function, class or declaration instead of fixed-size windows.
- **Hybrid retrieval:** combines PostgreSQL full-text search and pgvector semantic search with Reciprocal Rank Fusion, then reranks the results with a cross-encoder.
- **Grounded, streamed answers:** the answer streams from any OpenAI-compatible LLM, which is told to answer only from the retrieved code.
- **Local models:** embeddings and reranking run locally on CPU, so they are free and need no API key.
- **Evaluation harness:** measures hit@k, recall@k and MRR for each retrieval mode.
- **MCP server:** lets Claude Desktop, Cursor and other MCP clients search your indexed code.

---

## Table of contents

- [Features](#features)
- [How it works](#how-it-works)
- [Tech stack](#tech-stack)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [Usage](#usage)
- [Measuring retrieval quality](#measuring-retrieval-quality)
- [Using it from Claude Desktop / Cursor (MCP)](#using-it-from-claude-desktop--cursor-mcp)
- [API reference](#api-reference)
- [Running the tests](#running-the-tests)
- [Project structure](#project-structure)
- [Deployment](#deployment)
- [Limitations](#limitations)
- [Roadmap](#roadmap)
- [License](#license)

---

## Features

- **Code-aware chunking.** Python is split by function and class using the `ast` module. JavaScript, TypeScript, Java, Kotlin, Go, Rust and other languages are split at top-level declarations. Markdown is split by heading. Chunks never cut a function in half.
- **Hybrid search.** PostgreSQL full-text search (with camelCase and snake_case identifier splitting, so `getUserById` matches "get user by id") plus pgvector semantic search, fused with Reciprocal Rank Fusion.
- **Cross-encoder reranking** of the fused candidates for higher precision.
- **Grounded answers with citations.** Answers cite numbered sources (`[1]`, `[2]`) that open the exact code in a side panel, along with the ranks and scores behind each one.
- **Streaming answers** over Server-Sent Events, with multi-turn chat history.
- **Works with any LLM** that has an OpenAI-compatible API: Groq, Google Gemini, OpenAI, or Ollama running locally. Embeddings and reranking run locally on CPU, so they are free and need no API key.
- **Evaluation harness** comparing `keyword`, `vector`, `hybrid` and `hybrid_rerank` retrieval on hit@k, recall@k, MRR and latency.
- **MCP server** exposing `list_indexed_repos` and `search_code` to Claude Desktop, Cursor and other MCP clients.
- **Indexes public GitHub, GitLab and Bitbucket repositories**, or a folder on your own machine.

## How it works

```mermaid
flowchart LR
    subgraph Indexing
        A[Repo URL or local folder] --> B[git clone]
        B --> C[Walk files<br/>skip vendor/binary/lockfiles]
        C --> D[Code-aware chunking]
        D --> E[Local embeddings<br/>FastEmbed]
        E --> F[(PostgreSQL<br/>pgvector + full-text)]
    end
    subgraph Asking
        Q[Question] --> K[Keyword search]
        Q --> V[Vector search]
        K --> R[RRF fusion]
        V --> R
        R --> X[Cross-encoder rerank]
        X --> L[LLM with numbered sources]
        L --> S[Streamed answer<br/>with citations]
    end
    F -.-> K
    F -.-> V
```

**Indexing.** RepoLens shallow-clones the repository and walks its files. It skips `node_modules`, build output, virtual environments, lockfiles, minified files and binaries. Each file is split into chunks along code boundaries. Every chunk is embedded locally and stored in PostgreSQL with two indexes: an HNSW index for vector search and a GIN index for full-text search.

**Asking.** Your question runs through both keyword search and vector search. The two ranked lists are merged with Reciprocal Rank Fusion, and a cross-encoder reranks the merged candidates. The top chunks are sent to the LLM as numbered sources, and the model is told to answer only from those sources and cite them. The answer streams back token by token.

## Tech stack

| Layer | Tech |
|---|---|
| Backend | Python 3.11+, FastAPI, Uvicorn |
| Database | PostgreSQL 16 + pgvector (HNSW index) + full-text search (GIN index) |
| Embeddings / reranker | FastEmbed (ONNX, CPU): `BAAI/bge-small-en-v1.5`, `Xenova/ms-marco-MiniLM-L-6-v2` |
| LLM | Any OpenAI-compatible chat API |
| Frontend | React 18 + Vite, react-markdown |
| Tooling | pytest, MCP Python SDK, Docker Compose |

## Quick start

### Prerequisites

- **Python 3.11+**
- **Node.js 18+**
- **Docker Desktop** (for PostgreSQL with pgvector)
- **Git**, on your `PATH`
- An API key for any OpenAI-compatible LLM provider, or [Ollama](https://ollama.com) running locally

### 1. Clone the repository

```bash
git clone https://github.com/<your-username>/repolens.git
cd repolens
```

### 2. Start the database

```bash
docker compose up -d
```

This starts PostgreSQL 16 with pgvector on port `5432` (user, password and database are all `repolens`). The schema is created automatically when the backend starts.

### 3. Start the backend

```bash
cd backend
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # Windows: copy .env.example .env
```

Open `backend/.env` and set `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL` (see [Configuration](#configuration)). Then run:

```bash
uvicorn app.main:app --reload
```

The API runs at http://localhost:8000, with interactive docs at http://localhost:8000/docs. The first indexing run downloads the embedding and reranker models (about 100 MB, once).

### 4. Start the frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

## Configuration

All settings are read from `backend/.env`. Only the three `LLM_*` values are required. Everything else has a working default.

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `postgresql://repolens:repolens@localhost:5432/repolens` | PostgreSQL connection string. Matches `docker-compose.yml`. |
| `LLM_BASE_URL` | `https://api.groq.com/openai/v1` | Base URL of any OpenAI-compatible chat API. |
| `LLM_API_KEY` | *(empty)* | API key for that provider. For Ollama, any text works. |
| `LLM_MODEL` | *(empty)* | Model name, as your provider lists it. |
| `EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | FastEmbed embedding model. |
| `EMBEDDING_DIM` | `384` | Must match the embedding model's output size. |
| `RERANK_ENABLED` | `true` | Turn cross-encoder reranking on or off. |
| `RERANK_MODEL` | `Xenova/ms-marco-MiniLM-L-6-v2` | FastEmbed cross-encoder model. |
| `CANDIDATES_PER_RETRIEVER` | `30` | How many results keyword and vector search each return before fusion. |
| `FINAL_TOP_K` | `8` | How many chunks are sent to the LLM. |
| `DATA_DIR` | `./data` | Where cloned repositories are stored. |
| `MAX_FILE_BYTES` | `200000` | Files larger than this are skipped. |
| `MAX_FILES` | `5000` | Maximum files indexed per repository. |
| `ALLOW_LOCAL_PATHS` | `true` | Allow indexing folders on the server's disk. Set to `false` on any public deployment. |
| `CORS_ORIGINS` | `http://localhost:5173` | Allowed frontend origins (comma-separated). |

Example base URLs:

| Provider | `LLM_BASE_URL` |
|---|---|
| Groq | `https://api.groq.com/openai/v1` |
| Google Gemini | `https://generativelanguage.googleapis.com/v1beta/openai/` |
| OpenAI | `https://api.openai.com/v1` |
| Ollama (local) | `http://localhost:11434/v1` |

Check your provider's docs for its current model names.

> If you change `EMBEDDING_MODEL` to one with a different output size, update `EMBEDDING_DIM` and re-index your repositories.

## Usage

1. Paste a public repository URL (for example `https://github.com/user/repo`) or a local folder path into the sidebar and add it.
2. Wait for its status to change from `pending` → `indexing` → `ready`.
3. Ask a question. Click any citation such as `[1]` to open the cited code, with its file path, line range and retrieval scores, in the side panel.

You can ask follow-up questions in the same chat. Use **Re-index** after the repository changes.

To see exactly what retrieval returns for a query, without calling the LLM, use the debug search endpoint:

```bash
curl -X POST http://localhost:8000/api/repos/1/search \
  -H "Content-Type: application/json" \
  -d '{"query": "where is the database connection created", "mode": "hybrid_rerank", "top_k": 5}'
```

## Measuring retrieval quality

RepoLens ships with an eval set of 20 questions about its own code ([`backend/evals/repolens_self.json`](backend/evals/repolens_self.json)), each paired with the files that should be retrieved. To run it:

1. Index this repository (paste its GitHub URL into the UI) and note its id.
2. Run:

```bash
cd backend
python -m evals.run_eval --repo-id 1 --k 5
```

This prints hit@k, recall@k, MRR and average latency for each retrieval mode (`keyword`, `vector`, `hybrid`, `hybrid_rerank`), and saves per-question results to `evals/results.json`.

| Option | Default | Description |
|---|---|---|
| `--repo-id` | *(required)* | Id of the indexed repository to evaluate. |
| `--eval` | `evals/repolens_self.json` | Path to the eval set. |
| `--k` | `5` | Cut-off for hit@k and recall@k. |
| `--out` | `evals/results.json` | Where to write per-question results. |

To evaluate a different repository, write a JSON file of items like the one below and pass it with `--eval`:

```json
[
  { "question": "Where are JWT tokens verified?", "expected_files": ["src/middleware/auth.js"] }
]
```

**Metrics**

- **hit@k**: share of questions where at least one expected file appears in the top k results.
- **recall@k**: share of all expected files that appear in the top k results.
- **MRR**: mean reciprocal rank of the first correct result. Higher means the right file ranks nearer the top.

## Using it from Claude Desktop / Cursor (MCP)

RepoLens includes an [MCP](https://modelcontextprotocol.io) server, so AI assistants can search the repositories you have indexed. The database must be running and the repositories already indexed.

Add this to your MCP client's config (in Claude Desktop that's `claude_desktop_config.json`), using your real paths:

```json
{
  "mcpServers": {
    "repolens": {
      "command": "/full/path/to/repolens/backend/.venv/bin/python",
      "args": ["-m", "app.mcp_server"],
      "env": {
        "PYTHONPATH": "/full/path/to/repolens/backend",
        "DATABASE_URL": "postgresql://repolens:repolens@localhost:5432/repolens"
      }
    }
  }
}
```

On Windows, the Python path is `...\backend\.venv\Scripts\python.exe`.

The assistant gets two tools:

| Tool | Description |
|---|---|
| `list_indexed_repos()` | Lists indexed repositories with their ids and status. |
| `search_code(repo_id, query, top_k=5)` | Runs hybrid search with reranking and returns matching code with file paths and line numbers. |

## API reference

Interactive docs are at http://localhost:8000/docs when the backend is running.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/health` | Health check |
| `GET` | `/api/repos` | List indexed repositories |
| `POST` | `/api/repos` | Add and index a repository. Body: `{ "source": "<url or path>", "name": "optional" }` |
| `GET` | `/api/repos/{id}` | Repository status: `pending`, `indexing`, `ready` or `failed` |
| `POST` | `/api/repos/{id}/reindex` | Re-index (returns `409` if already indexing) |
| `DELETE` | `/api/repos/{id}` | Remove a repository and its chunks |
| `POST` | `/api/repos/{id}/search` | Debug retrieval with every score. Body: `{ "query", "mode", "top_k" }` |
| `POST` | `/api/repos/{id}/ask` | Streamed answer over SSE. Body: `{ "question", "history": [{ "role", "content" }] }` |

**`/search` modes:** `keyword`, `vector`, `hybrid`, `hybrid_rerank` (default). `top_k` is 1–30, default 8.

**`/ask` SSE events:**

| Event | Data |
|---|---|
| `sources` | `{ retrieval_ms, sources: [...] }`, the chunks the answer is grounded in |
| `token` | The next piece of answer text |
| `done` | `{ total_ms }` |
| `error` | `{ message }` |

`/search` and `/ask` return `409` until the repository is `ready`.

## Running the tests

```bash
cd backend
pytest -q
```

The test suite needs no database, API key or model downloads. It covers chunking, identifier splitting, the eval metrics and the retrieval pipeline.

## Project structure

```
repolens/
├── docker-compose.yml     PostgreSQL 16 + pgvector
├── backend/
│   ├── app/
│   │   ├── main.py          FastAPI routes + SSE streaming
│   │   ├── config.py        settings from environment / .env
│   │   ├── ingest.py        clone → walk files → chunk → embed → store
│   │   ├── chunking.py      code-aware chunking (AST for Python, declarations for others)
│   │   ├── text_utils.py    identifier splitting for keyword search
│   │   ├── embeddings.py    local embedding + reranker models
│   │   ├── retrieval.py     keyword, vector, RRF fusion, reranking
│   │   ├── llm.py           prompt with numbered sources, streaming LLM calls
│   │   ├── db.py            connection pool + schema (pgvector HNSW, GIN full-text)
│   │   ├── mcp_server.py    MCP tools for AI assistants
│   │   └── eval_metrics.py  hit@k, recall@k, MRR
│   ├── evals/             eval runner + eval set
│   ├── tests/             pytest suite
│   ├── requirements.txt
│   └── .env.example
└── frontend/
    └── src/
        ├── api.js           backend calls + SSE stream parser
        ├── App.jsx
        └── components/      sidebar, chat, answer with citations, source panel
```

## Deployment

RepoLens can run on any host that supports Python and PostgreSQL with pgvector. One option:

- **Database:** [Neon](https://neon.tech) or [Supabase](https://supabase.com), both of which support pgvector.
- **Backend:** [Render](https://render.com) or any container host. Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
- **Frontend:** [Vercel](https://vercel.com) or [Netlify](https://www.netlify.com). Build with `npm run build` and serve `frontend/dist`.

For a public deployment:

- Set `ALLOW_LOCAL_PATHS=false` so visitors cannot index folders on the server.
- Set `CORS_ORIGINS` to your frontend's URL.
- Keep the small default models. Free instances have little RAM.

## Limitations

- Non-Python languages are chunked with regular expressions, not a full parser.
- Keyword ranking uses PostgreSQL's built-in ranking, which has no IDF weighting.
- Follow-up questions are searched as written. A vague follow-up like "and where is that called?" may retrieve poorly.
- Indexing runs as a FastAPI background task inside the API process, so a restart loses in-progress jobs.
- There is no authentication or rate limiting yet.
- The eval set measures retrieval only, not answer quality.
- Only public repositories can be cloned.

## Roadmap

- [ ] Query rewriting so follow-up questions are searched as standalone questions
- [ ] Rate limiting on `/ask`
- [ ] Incremental re-indexing based on the git commit hash
- [ ] Answer-quality evals (LLM-as-judge faithfulness score)
- [ ] Tree-sitter chunking for JavaScript and TypeScript
- [ ] User accounts so each user has their own repositories
- [ ] Indexing on a job queue (RQ + Redis)
- [ ] Private repositories via a GitHub token

## License

Released under the [MIT License](LICENSE).
