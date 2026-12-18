from app.eval_metrics import hit_at_k, reciprocal_rank, recall_at_k, summarize
from app.retrieval import rrf_fuse
from app.text_utils import build_search_text, query_terms, split_identifier


def test_split_identifier_handles_camel_and_snake_case():
    assert split_identifier("getUserById") == ["get", "user", "by", "id"]
    assert split_identifier("MAX_RETRIES") == ["max", "retries"]
    assert split_identifier("parseHTTPResponse") == ["parse", "http", "response"]


def test_query_terms_drop_stopwords_and_keep_identifiers():
    terms = query_terms("Where is the getUserById function implemented?")
    assert "getuserbyid" in terms and "user" in terms
    assert "where" not in terms and "function" not in terms
    # Every term is safe to put inside to_tsquery.
    assert all(t.isalnum() for t in terms)


def test_query_terms_strip_dangerous_characters():
    assert all(t.isalnum() for t in query_terms("foo' | bar & !baz :* (x)"))


def test_search_text_contains_split_identifiers_and_path_words():
    text = build_search_text("def loadConfig(): pass", "app/settings_loader.py", "loadConfig")
    assert "loadconfig" in text and "load" in text and "settings" in text and "loader" in text


def test_rrf_prefers_items_ranked_well_in_both_lists():
    fused = rrf_fuse([[1, 2, 3], [3, 1, 4]])
    ids = [i for i, _ in fused]
    assert ids[0] == 1           # rank 1 + rank 2
    assert ids[1] == 3           # rank 3 + rank 1
    assert set(ids) == {1, 2, 3, 4}


def test_retrieval_metrics():
    retrieved = ["a.py", "b.py", "c.py"]
    assert hit_at_k(retrieved, {"c.py"}, 2) == 0.0
    assert hit_at_k(retrieved, {"c.py"}, 3) == 1.0
    assert recall_at_k(retrieved, {"a.py", "z.py"}, 3) == 0.5
    assert reciprocal_rank(retrieved, {"b.py"}) == 0.5
    summary = summarize([{"retrieved": retrieved, "expected": ["a.py"]},
                         {"retrieved": retrieved, "expected": ["x.py"]}], k=3)
    assert summary == {"hit@3": 0.5, "recall@3": 0.5, "mrr": 0.5}
