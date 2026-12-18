"""Indexing pipeline: get the code -> walk files -> chunk -> embed -> store.

Runs as a background task so the API can return immediately; the frontend
polls the repo's `status` field to show progress.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

from .chunking import Chunk, chunk_file, detect_language
from .config import get_settings
from .db import get_conn
from .embeddings import embed_documents
from .text_utils import build_search_text

SKIP_DIRS = {
    ".git", "node_modules", "dist", "build", "out", "target", "vendor", "venv",
    ".venv", "env", "__pycache__", ".next", ".nuxt", ".cache", "coverage",
    ".idea", ".vscode", ".pytest_cache", ".mypy_cache", "site-packages",
}
SKIP_FILES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock",
    "Cargo.lock", "composer.lock", "Gemfile.lock", "go.sum",
}
GITHUB_URL_RE = re.compile(r"^https://(github\.com|gitlab\.com|bitbucket\.org)/[\w.-]+/[\w.-]+?(\.git)?/?$")
EMBED_BATCH = 64


def is_remote(source: str) -> bool:
    return source.startswith("https://")


def repo_name_from_source(source: str) -> str:
    return source.rstrip("/").removesuffix(".git").split("/")[-1] or "repo"


def resolve_source(source: str, repo_id: int) -> Path:
    settings = get_settings()
    if is_remote(source):
        if not GITHUB_URL_RE.match(source):
            raise ValueError("Only public https URLs from GitHub, GitLab or Bitbucket are supported.")
        dest = Path(settings.data_dir) / "repos" / str(repo_id)
        if dest.exists():
            shutil.rmtree(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        # A list of args (no shell) and "--" before the URL prevent command injection.
        result = subprocess.run(
            ["git", "clone", "--depth", "1", "--", source, str(dest)],
            capture_output=True, text=True, timeout=300,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
        if result.returncode != 0:
            raise RuntimeError(f"git clone failed: {result.stderr.strip()[:500]}")
        return dest

    if not settings.allow_local_paths:
        raise ValueError("Local paths are disabled on this server.")
    path = Path(source).expanduser().resolve()
    if not path.is_dir():
        raise ValueError(f"Folder not found: {path}")
    return path


def iter_source_files(root: Path, max_bytes: int, max_files: int):
    """Yield (relative_path, text) for every indexable text file."""
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        # Editing dirnames in place stops os.walk from descending into them.
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(filenames):
            if name in SKIP_FILES or name.endswith((".min.js", ".min.css", ".map")):
                continue
            full = Path(dirpath) / name
            rel = full.relative_to(root).as_posix()
            if detect_language(rel) is None:
                continue
            try:
                if full.stat().st_size > max_bytes:
                    continue
                text = full.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue  # binary or unreadable
            if not text.strip():
                continue
            yield rel, text
            count += 1
            if count >= max_files:
                return


def _set_status(repo_id: int, status: str, **fields) -> None:
    cols = ", ".join(f"{k} = %s" for k in ["status", *fields])
    with get_conn() as conn:
        conn.execute(f"UPDATE repos SET {cols} WHERE id = %s", (status, *fields.values(), repo_id))


def _store(conn, repo_id: int, chunks: list[Chunk]) -> None:
    vectors = embed_documents([c.embedding_text() for c in chunks])
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO chunks (repo_id, file_path, language, symbol, kind, start_line,
                                   end_line, content, search_text, embedding)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [
                (repo_id, c.file_path, c.language, c.symbol, c.kind, c.start_line, c.end_line,
                 c.content, build_search_text(c.content, c.file_path, c.symbol), v)
                for c, v in zip(chunks, vectors)
            ],
        )


def index_repo(repo_id: int) -> None:
    settings = get_settings()
    try:
        with get_conn() as conn:
            row = conn.execute("SELECT source FROM repos WHERE id = %s", (repo_id,)).fetchone()
        if row is None:
            return
        _set_status(repo_id, "indexing", error=None)
        root = resolve_source(row[0], repo_id)

        file_count = chunk_count = 0
        with get_conn() as conn:
            # One transaction: if indexing fails half-way, old chunks are kept.
            with conn.transaction():
                conn.execute("DELETE FROM chunks WHERE repo_id = %s", (repo_id,))
                batch: list[Chunk] = []
                for rel, text in iter_source_files(root, settings.max_file_bytes, settings.max_files):
                    file_count += 1
                    batch.extend(chunk_file(rel, text))
                    if len(batch) >= EMBED_BATCH:
                        _store(conn, repo_id, batch)
                        chunk_count += len(batch)
                        batch = []
                if batch:
                    _store(conn, repo_id, batch)
                    chunk_count += len(batch)

        _set_status(repo_id, "ready", file_count=file_count, chunk_count=chunk_count)
    except Exception as exc:  # report any failure to the UI instead of crashing
        _set_status(repo_id, "failed", error=str(exc)[:1000])
