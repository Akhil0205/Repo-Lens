"""Hybrid retrieval: keyword search + vector search -> RRF fusion -> rerank.

Why two retrievers?
* Vector search understands meaning: "where do we check the password" finds
  `verify_credentials()` even though no words match.
* Keyword search is exact: a question mentioning `MAX_RETRIES` or an error
  message finds exactly that, which embeddings often miss.
Each catches what the other misses, so we run both and combine them.

Why Reciprocal Rank Fusion (RRF)?
The two retrievers produce scores on different scales (cosine similarity vs
ts_rank), so adding the scores directly makes no sense. RRF ignores the scores
and only uses each chunk's *rank* in each list: score = sum(1 / (k + rank)).
Chunks ranked high in both lists win. k=60 is the value from the original paper.
"""

from dataclasses import asdict, dataclass, field

from .config import get_settings
from .db import get_conn
from .embeddings import embed_query, rerank
from .text_utils import query_terms

MODES = ("keyword", "vector", "hybrid", "hybrid_rerank")
RRF_K = 60


@dataclass
class Result:
    id: int
    file_path: str
    language: str
    symbol: str | None
    kind: str
    start_line: int
    end_line: int
    content: str
    scores: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def rrf_fuse(ranked_lists: list[list[int]], k: int = RRF_K) -> list[tuple[int, float]]:
    """Combine several ranked lists of ids into one, best first."""
    scores: dict[int, float] = {}
    for ranked in ranked_lists:
        for rank, chunk_id in enumerate(ranked, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: item[1], reverse=True)


def keyword_search(conn, repo_id: int, query: str, limit: int) -> list[tuple[int, float]]:
    terms = query_terms(query)
    if not terms:
        return []
    # OR the terms together (`a | b | c`): better recall than requiring all of them.
    rows = conn.execute(
        """SELECT id, ts_rank_cd(tsv, q) AS score
           FROM chunks, to_tsquery('simple', %s) AS q
           WHERE repo_id = %s AND tsv @@ q
           ORDER BY score DESC
           LIMIT %s""",
        (" | ".join(terms), repo_id, limit),
    ).fetchall()
    return [(r[0], float(r[1])) for r in rows]


def vector_search(conn, repo_id: int, query: str, limit: int) -> list[tuple[int, float]]:
    qvec = embed_query(query)
    # The HNSW index is approximate; a larger ef_search looks at more
    # candidates, which matters because we also filter by repo_id.
    conn.execute("SET LOCAL hnsw.ef_search = 100")
    rows = conn.execute(
        """SELECT id, 1 - (embedding <=> %s) AS similarity
           FROM chunks
           WHERE repo_id = %s
           ORDER BY embedding <=> %s
           LIMIT %s""",
        (qvec, repo_id, qvec, limit),
    ).fetchall()
    return [(r[0], float(r[1])) for r in rows]


def _fetch(conn, ids: list[int]) -> dict[int, Result]:
    if not ids:
        return {}
    rows = conn.execute(
        """SELECT id, file_path, language, symbol, kind, start_line, end_line, content
           FROM chunks WHERE id = ANY(%s)""",
        (ids,),
    ).fetchall()
    return {r[0]: Result(*r) for r in rows}


def search(repo_id: int, query: str, mode: str = "hybrid_rerank", top_k: int | None = None) -> list[Result]:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    settings = get_settings()
    top_k = top_k or settings.final_top_k
    n = settings.candidates_per_retriever
    if mode == "hybrid_rerank" and not settings.rerank_enabled:
        mode = "hybrid"

    with get_conn() as conn, conn.transaction():
        kw = keyword_search(conn, repo_id, query, n) if mode != "vector" else []
        vec = vector_search(conn, repo_id, query, n) if mode != "keyword" else []

        kw_rank = {cid: i for i, (cid, _) in enumerate(kw, start=1)}
        vec_rank = {cid: i for i, (cid, _) in enumerate(vec, start=1)}

        if mode == "keyword":
            ordered = kw
        elif mode == "vector":
            ordered = vec
        else:
            ordered = rrf_fuse([[c for c, _ in kw], [c for c, _ in vec]])

        # Reranking looks at more candidates than we return.
        pool_size = max(top_k * 4, 20) if mode == "hybrid_rerank" else top_k
        candidate_ids = [cid for cid, _ in ordered[:pool_size]]
        by_id = _fetch(conn, candidate_ids)

    results = []
    for cid, score in ordered[:pool_size]:
        r = by_id.get(cid)
        if r is None:
            continue
        r.scores = {"keyword_rank": kw_rank.get(cid), "vector_rank": vec_rank.get(cid),
                    f"{mode}_score": round(score, 5)}
        results.append(r)

    if mode == "hybrid_rerank" and results:
        texts = [f"{r.file_path} {r.symbol or ''}\n{r.content}" for r in results]
        for r, s in zip(results, rerank(query, texts)):
            r.scores["rerank_score"] = round(s, 4)
        results.sort(key=lambda r: r.scores["rerank_score"], reverse=True)

    return results[:top_k]
