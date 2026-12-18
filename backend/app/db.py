"""Database access: a connection pool and the schema.

Why Postgres + pgvector instead of a dedicated vector database?
One database gives us vector search (pgvector), keyword search (built-in
full-text search) and normal relational data (repos table, foreign keys) at
the same time. That's what makes hybrid search a single SQL round-trip.
"""

from contextlib import contextmanager

from pgvector.psycopg import register_vector
from psycopg_pool import ConnectionPool

from .config import get_settings

_pool: ConnectionPool | None = None


def _configure(conn):
    register_vector(conn)


def init_pool() -> None:
    global _pool
    if _pool is None:
        settings = get_settings()
        # Create the extension before the pool registers the vector type.
        import psycopg

        with psycopg.connect(settings.database_url, autocommit=True) as conn:
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        _pool = ConnectionPool(
            settings.database_url, min_size=1, max_size=10, configure=_configure, open=True
        )
        create_schema()


@contextmanager
def get_conn():
    if _pool is None:
        init_pool()
    with _pool.connection() as conn:
        yield conn


def schema_sql(dim: int) -> str:
    return f"""
CREATE TABLE IF NOT EXISTS repos (
    id           SERIAL PRIMARY KEY,
    name         TEXT NOT NULL,
    source       TEXT NOT NULL,              -- GitHub URL or local path
    status       TEXT NOT NULL DEFAULT 'pending',  -- pending | indexing | ready | failed
    error        TEXT,
    file_count   INT DEFAULT 0,
    chunk_count  INT DEFAULT 0,
    created_at   TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS chunks (
    id           BIGSERIAL PRIMARY KEY,
    repo_id      INT NOT NULL REFERENCES repos(id) ON DELETE CASCADE,
    file_path    TEXT NOT NULL,
    language     TEXT NOT NULL,
    symbol       TEXT,                       -- function / class name, if any
    kind         TEXT NOT NULL,              -- function | class | method | module | section | window
    start_line   INT NOT NULL,
    end_line     INT NOT NULL,
    content      TEXT NOT NULL,
    search_text  TEXT NOT NULL,              -- content + split identifiers, for keyword search
    embedding    vector({dim}) NOT NULL,
    tsv          tsvector GENERATED ALWAYS AS (to_tsvector('simple', search_text)) STORED
);

CREATE INDEX IF NOT EXISTS chunks_repo_idx ON chunks (repo_id);
CREATE INDEX IF NOT EXISTS chunks_tsv_idx ON chunks USING GIN (tsv);
CREATE INDEX IF NOT EXISTS chunks_embedding_idx ON chunks USING hnsw (embedding vector_cosine_ops);
"""


def create_schema() -> None:
    with get_conn() as conn:
        conn.execute(schema_sql(get_settings().embedding_dim))
