"""Local embedding and reranking models (FastEmbed, ONNX, runs on CPU).

Models are loaded lazily the first time they're needed, because loading takes
a few seconds and we don't want to pay that on every import.

Two different kinds of model:
* Embedding model (bi-encoder): turns text into a vector on its own. Fast,
  so we can pre-compute vectors for every chunk.
* Reranker (cross-encoder): reads the question AND a chunk together and
  scores how relevant the chunk is. Much more accurate, but too slow to run
  on every chunk, so we only run it on the top ~50 candidates.
"""

from functools import lru_cache

import numpy as np

from .config import get_settings


@lru_cache
def _embedder():
    from fastembed import TextEmbedding

    return TextEmbedding(model_name=get_settings().embedding_model)


@lru_cache
def _reranker():
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    return TextCrossEncoder(model_name=get_settings().rerank_model)


def embed_documents(texts: list[str], batch_size: int = 32) -> list[np.ndarray]:
    return list(_embedder().passage_embed(texts, batch_size=batch_size))


def embed_query(text: str) -> np.ndarray:
    # query_embed adds the query instruction prefix some models (like BGE) expect.
    return next(iter(_embedder().query_embed(text)))


def rerank(query: str, documents: list[str]) -> list[float]:
    if not documents:
        return []
    return [float(s) for s in _reranker().rerank(query, documents)]
