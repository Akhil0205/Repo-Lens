"""Retrieval metrics. Pure functions so they're easy to test.

* hit@k     - did ANY expected file appear in the top k results? (0 or 1)
* recall@k  - what fraction of the expected files appeared in the top k?
* MRR       - Mean Reciprocal Rank: 1 / (position of the first correct result).
              1.0 means the right file was always ranked first.
"""


def hit_at_k(retrieved: list[str], expected: set[str], k: int) -> float:
    return 1.0 if any(f in expected for f in retrieved[:k]) else 0.0


def recall_at_k(retrieved: list[str], expected: set[str], k: int) -> float:
    if not expected:
        return 0.0
    return len(expected & set(retrieved[:k])) / len(expected)


def reciprocal_rank(retrieved: list[str], expected: set[str]) -> float:
    for rank, f in enumerate(retrieved, start=1):
        if f in expected:
            return 1.0 / rank
    return 0.0


def summarize(rows: list[dict], k: int) -> dict:
    """rows: [{"retrieved": [...file paths in rank order], "expected": [...]}]"""
    n = len(rows) or 1
    return {
        f"hit@{k}": sum(hit_at_k(r["retrieved"], set(r["expected"]), k) for r in rows) / n,
        f"recall@{k}": sum(recall_at_k(r["retrieved"], set(r["expected"]), k) for r in rows) / n,
        "mrr": sum(reciprocal_rank(r["retrieved"], set(r["expected"])) for r in rows) / n,
    }
