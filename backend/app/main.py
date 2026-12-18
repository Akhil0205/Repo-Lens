"""FastAPI app: REST endpoints + a streaming (Server-Sent Events) answer endpoint.

Run with:  uvicorn app.main:app --reload   (from the backend/ folder)
API docs:  http://localhost:8000/docs
"""

import json
import time
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import db
from .config import get_settings
from .ingest import index_repo, repo_name_from_source
from .llm import stream_answer
from .retrieval import MODES, search

REPO_COLUMNS = "id, name, source, status, error, file_count, chunk_count, created_at"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_pool()
    yield


app = FastAPI(title="RepoLens", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().cors_origins.split(",")],
    allow_methods=["*"],
    allow_headers=["*"],
)


class RepoIn(BaseModel):
    source: str = Field(..., description="GitHub URL or local folder path", min_length=1)
    name: str | None = None


class SearchIn(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    mode: str = "hybrid_rerank"
    top_k: int = Field(8, ge=1, le=30)


class Message(BaseModel):
    role: str
    content: str


class AskIn(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    history: list[Message] = []


def _repo_row_to_dict(row) -> dict:
    keys = [k.strip() for k in REPO_COLUMNS.split(",")]
    d = dict(zip(keys, row))
    d["created_at"] = d["created_at"].isoformat() if d["created_at"] else None
    return d


def _get_repo(repo_id: int) -> dict:
    with db.get_conn() as conn:
        row = conn.execute(f"SELECT {REPO_COLUMNS} FROM repos WHERE id = %s", (repo_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Repo not found")
    return _repo_row_to_dict(row)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/repos")
def list_repos():
    with db.get_conn() as conn:
        rows = conn.execute(f"SELECT {REPO_COLUMNS} FROM repos ORDER BY created_at DESC").fetchall()
    return [_repo_row_to_dict(r) for r in rows]


@app.post("/api/repos", status_code=201)
def add_repo(body: RepoIn, background: BackgroundTasks):
    source = body.source.strip()
    name = (body.name or repo_name_from_source(source)).strip()
    with db.get_conn() as conn:
        row = conn.execute(
            f"INSERT INTO repos (name, source) VALUES (%s, %s) RETURNING {REPO_COLUMNS}",
            (name, source),
        ).fetchone()
    repo = _repo_row_to_dict(row)
    background.add_task(index_repo, repo["id"])
    return repo


@app.get("/api/repos/{repo_id}")
def get_repo(repo_id: int):
    return _get_repo(repo_id)


@app.post("/api/repos/{repo_id}/reindex")
def reindex(repo_id: int, background: BackgroundTasks):
    repo = _get_repo(repo_id)
    if repo["status"] == "indexing":
        raise HTTPException(409, "Already indexing")
    background.add_task(index_repo, repo_id)
    return {"ok": True}


@app.delete("/api/repos/{repo_id}", status_code=204)
def delete_repo(repo_id: int):
    _get_repo(repo_id)
    with db.get_conn() as conn:
        conn.execute("DELETE FROM repos WHERE id = %s", (repo_id,))


def _require_ready(repo_id: int) -> None:
    if _get_repo(repo_id)["status"] != "ready":
        raise HTTPException(409, "Repo is not indexed yet")


@app.post("/api/repos/{repo_id}/search")
def search_repo(repo_id: int, body: SearchIn):
    """Debug endpoint: see exactly what retrieval returns, with every score."""
    _require_ready(repo_id)
    if body.mode not in MODES:
        raise HTTPException(422, f"mode must be one of {MODES}")
    started = time.perf_counter()
    results = search(repo_id, body.query, body.mode, body.top_k)
    return {
        "took_ms": round((time.perf_counter() - started) * 1000),
        "results": [r.to_dict() for r in results],
    }


def _sse(event: str, data) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@app.post("/api/repos/{repo_id}/ask")
def ask(repo_id: int, body: AskIn):
    _require_ready(repo_id)

    def events():
        started = time.perf_counter()
        try:
            results = search(repo_id, body.question)
            retrieval_ms = round((time.perf_counter() - started) * 1000)
            yield _sse("sources", {
                "retrieval_ms": retrieval_ms,
                "sources": [r.to_dict() for r in results],
            })
            history = [m.model_dump() for m in body.history]
            for token in stream_answer(body.question, results, history):
                yield _sse("token", token)
            yield _sse("done", {"total_ms": round((time.perf_counter() - started) * 1000)})
        except Exception as exc:
            yield _sse("error", {"message": str(exc)})

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
