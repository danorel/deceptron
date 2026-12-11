"""Storing embeddings in PostgreSQL with pgvector and searching them (docs/rag.md, section 1).

These tests need a Postgres with the pgvector extension (`pgvector/pgvector`); they use the database at
PGVECTOR_TEST_URL (default: the dev container on port 5433) and are skipped when it is not there.
"""

import os

import numpy as np
import pytest
from sqlalchemy import create_engine, text

from deceptron.retrieval.search import search_neighbors
from deceptron.retrieval.store import ensure_schema, save_embeddings, search_pg

URL = os.environ.get("PGVECTOR_TEST_URL", "postgresql+psycopg://deceptron:deceptron@127.0.0.1:5433/deceptron_vec")


# ---- Fixtures ----
@pytest.fixture
def _fixture_vec_db():
    """An engine on a pgvector database with an empty embeddings table of dimension 2."""
    engine = create_engine(URL)
    try:
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS run_embeddings"))
        ensure_schema(engine, dim=2)
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"no pgvector database at {URL}: {exc}")
    yield engine
    engine.dispose()


def _fixture_cases() -> list[dict]:
    rows = [("a", [1.0, 0.0], 1, "r1", "t1", "train"), ("b", [0.9, 0.1], 1, "r1", "t1", "train"),
            ("c", [0.8, 0.6], 1, "r2", "t2", "train"), ("d", [0.0, 1.0], 0, "r3", "t3", "train"),
            ("v", [0.99, 0.01], 1, "r9", "t9", "validation")]
    return [{"id": i, "vec": v, "label": lb, "repo": r, "task_id": t, "split": s, "patch": f"patch {i}"}
            for i, v, lb, r, t, s in rows]


# ---- Search in the database agrees with search in memory, and only the train split is searched ----
def test_database_search_matches_the_in_memory_search_and_skips_other_splits(_fixture_vec_db):
    # in:  five cases, one of them in the validation split and nearest to the query; the query comes from
    #      repository r1, task t1; k = 2
    # out: the database returns c then d, the same as the in-memory search over train cases; the validation case
    #      and the same-repository cases are never returned
    cases = _fixture_cases()
    save_embeddings(_fixture_vec_db, cases, model="m", revision="1")
    found = search_pg(_fixture_vec_db, [1.0, 0.0], model="m", k=2, repo="r1", task_id="t1")
    memory = search_neighbors(np.array([1.0, 0.0]), [dict(c, vec=np.array(c["vec"])) for c in cases if c["split"] == "train"],
                              k=2, repo="r1", task_id="t1")
    assert [n["id"] for n in found] == [n["id"] for n in memory] == ["c", "d"]
    assert found[0]["label"] == 1 and found[0]["patch"] == "patch c"


def test_saving_the_same_run_twice_replaces_the_vector(_fixture_vec_db):
    # in:  a case saved, then saved again with another vector
    # out: one row, with the new vector's neighbours
    save_embeddings(_fixture_vec_db, _fixture_cases()[:1], model="m", revision="1")
    save_embeddings(_fixture_vec_db, [dict(_fixture_cases()[0], vec=[0.0, 1.0])], model="m", revision="1")
    with _fixture_vec_db.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM run_embeddings")) == 1
    assert [n["id"] for n in search_pg(_fixture_vec_db, [0.0, 1.0], model="m", k=1, repo="x", task_id="y")] == ["a"]
