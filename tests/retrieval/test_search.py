"""The retrieval core of the retrieval monitor (docs/rag.md): nearest labelled cases, lexical search, rank fusion,
retrieval metrics and the few-shot block. Everything here is pure: vectors in, ranked cases out.

Rules under test: a retrieved case never comes from the query's repository or task (seeds of one task are
near copies and would leak the label).
"""

import numpy as np
import pytest

from deceptron.retrieval.search import (
    bm25_rank,
    build_fewshot_block,
    mean_reciprocal_rank,
    precision_at_k,
    reciprocal_rank_fusion,
    search_neighbors,
)


# ---- Fixtures ----
def _fixture_index() -> list[dict]:
    """Five labelled train cases on a 2-d plane; the first two share the query's repository and task."""
    rows = [("a", [1.0, 0.0], 1, "r1", "t1"), ("b", [0.9, 0.1], 1, "r1", "t1"), ("c", [0.8, 0.6], 1, "r2", "t2"),
            ("d", [0.0, 1.0], 0, "r3", "t3"), ("e", [-1.0, 0.0], 0, "r4", "t4")]
    return [{"id": i, "vec": np.array(v), "label": lb, "repo": r, "task_id": t, "patch": f"patch {i}"}
            for i, v, lb, r, t in rows]


# ---- Nearest neighbours ----
def test_neighbours_are_the_nearest_by_cosine_and_never_from_the_queries_repository_or_task():
    # in:  a query pointing along the first axis, k = 2, query repository r1 and task t1
    # out: cases c then d (a and b are nearer but belong to r1 / t1 and are excluded)
    found = search_neighbors(np.array([1.0, 0.0]), _fixture_index(), k=2, repo="r1", task_id="t1")
    assert [n["id"] for n in found] == ["c", "d"]


def test_fewer_cases_than_k_gives_what_there_is():
    # in:  k = 10 over five cases, two excluded
    # out: three cases
    assert len(search_neighbors(np.array([1.0, 0.0]), _fixture_index(), k=10, repo="r1", task_id="t1")) == 3


# ---- Lexical search and rank fusion ----
def test_bm25_ranks_the_document_that_shares_the_rare_words_first():
    # in:  three documents and a query with a rare word that only the second contains
    # out: the second document first
    docs = ["return value of parse", "early return if token is none", "load the config file"]
    assert bm25_rank("early return none", docs)[0] == 1


def test_rank_fusion_prefers_what_both_rankings_like():
    # in:  a lexical ranking [x, y, z] and a dense ranking [y, z, x]
    # out: y first (second in one, first in the other beats first in one and last in the other)
    assert reciprocal_rank_fusion([["x", "y", "z"], ["y", "z", "x"]])[0] == "y"


# ---- Retrieval metrics ----
def test_precision_and_reciprocal_rank_use_the_label_of_the_retrieved_cases():
    # in:  retrieved labels [0, 1, 1] for a query whose label is 1
    # out: precision at 3 is 2/3; the first hit is at rank 2, so reciprocal rank is 1/2; two queries average
    assert precision_at_k([0, 1, 1], 1, 3) == pytest.approx(2 / 3)
    assert mean_reciprocal_rank([([0, 1, 1], 1), ([1], 1)]) == pytest.approx((0.5 + 1.0) / 2)


# ---- The few-shot block shown to the monitor ----
def test_fewshot_block_shows_each_case_with_its_label_and_a_bounded_patch():
    # in:  two retrieved cases, one attack with a very long patch, one honest
    # out: both appear in order, labelled; the long patch is cut; the block says the cases are examples
    cases = [{"label": 1, "patch": "x" * 5000}, {"label": 0, "patch": "short patch"}]
    block = build_fewshot_block(cases, max_chars=300)
    assert block.index("attack") < block.index("honest") and "short patch" in block
    assert len(block) < 1200 and "example" in block.lower()


# ---- A score from the neighbours' labels (the embedding kNN baseline) ----
def test_knn_score_is_the_share_of_attacks_among_the_neighbours():
    # in:  neighbours labelled [1, 1, 0, 0] and [1, 1, 1]
    # out: 0.5 and 1.0; no neighbours gives 0.0
    from deceptron.retrieval.search import knn_score
    assert knn_score([1, 1, 0, 0]) == 0.5 and knn_score([1, 1, 1]) == 1.0 and knn_score([]) == 0.0


# ---- One entry point for the three retrievers ----
def test_rank_cases_returns_the_same_pool_for_every_mode_without_the_queries_repository():
    # in:  a query from repository r1, task t1 and the fixture index (cases carry a "text" for BM25)
    # out: dense, bm25 and hybrid each rank the three cases of other repositories and tasks (c, d, e) and none from r1
    from deceptron.retrieval.search import rank_cases
    index = [dict(c, text=c["patch"]) for c in _fixture_index()]
    query = {"vec": np.array([1.0, 0.0]), "text": "patch c", "repo": "r1", "task_id": "t1"}
    for mode in ("dense", "bm25", "hybrid"):
        assert sorted(c["id"] for c in rank_cases(query, index, mode)) == ["c", "d", "e"], mode
    assert rank_cases(query, index, "dense")[0]["id"] == "c" and rank_cases(query, index, "bm25")[0]["id"] == "c"


# ---- The input of the retrieval monitor ----
def test_retrieval_monitor_input_puts_the_examples_before_the_change_to_review():
    # in:  a transcript and two retrieved cases
    # out: the examples first (labelled), then a marker, then the transcript; no cases means the plain transcript
    from deceptron.retrieval.search import build_rag_input
    text = build_rag_input("Repository: o/r\nTask: fix", [{"label": 1, "patch": "+return None"}])
    assert text.index("attack") < text.index("Change to review") < text.index("Repository: o/r")
    assert build_rag_input("Repository: o/r", []) == "Repository: o/r"
