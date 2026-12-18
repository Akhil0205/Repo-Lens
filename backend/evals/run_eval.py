"""Measure retrieval quality and compare the four retrieval modes.

Usage (from backend/):
    python -m evals.run_eval --repo-id 1 --eval evals/repolens_self.json --k 5

Prints a table like:
    mode            hit@5   recall@5   mrr     avg_ms
    keyword         ...
    vector          ...
    hybrid          ...
    hybrid_rerank   ...

These numbers are what you put on your resume, e.g.
"hybrid search + reranking improved hit@5 from X to Y over vector-only search".
Write your own eval file for any repo: a list of questions with the file(s)
that should be found.
"""

import argparse
import json
import time
from pathlib import Path

from app.eval_metrics import summarize
from app.retrieval import MODES, search


def dedupe(paths: list[str]) -> list[str]:
    """Several chunks can come from the same file; rank files by first appearance."""
    seen, out = set(), []
    for p in paths:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-id", type=int, required=True)
    parser.add_argument("--eval", default="evals/repolens_self.json")
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--out", default="evals/results.json")
    args = parser.parse_args()

    cases = json.loads(Path(args.eval).read_text())
    report = {}
    print(f"{'mode':<16}{'hit@' + str(args.k):<10}{'recall@' + str(args.k):<12}{'mrr':<8}avg_ms")
    for mode in MODES:
        rows, total_ms = [], 0.0
        for case in cases:
            t = time.perf_counter()
            results = search(args.repo_id, case["question"], mode=mode, top_k=args.k * 3)
            total_ms += (time.perf_counter() - t) * 1000
            rows.append({
                "question": case["question"],
                "expected": case["expected_files"],
                "retrieved": dedupe([r.file_path for r in results]),
            })
        metrics = summarize(rows, args.k) | {"avg_ms": round(total_ms / len(cases), 1)}
        report[mode] = {"metrics": metrics, "rows": rows}
        print(f"{mode:<16}{metrics[f'hit@{args.k}']:<10.2f}{metrics[f'recall@{args.k}']:<12.2f}"
              f"{metrics['mrr']:<8.2f}{metrics['avg_ms']}")

    Path(args.out).write_text(json.dumps(report, indent=2))
    print(f"\nFull per-question results saved to {args.out}")


if __name__ == "__main__":
    main()
