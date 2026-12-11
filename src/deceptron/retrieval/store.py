"""Embeddings in PostgreSQL with the pgvector extension (docs/rag.md, section 1): derived data, rebuilt from the
runs at any time. One row per (run, embedding model); only train cases are searched.
"""

from typing import Any

from sqlalchemy import Engine, text


def ensure_schema(engine: Engine, dim: int) -> None:
    """Create the pgvector extension and the `run_embeddings` table (vectors of `dim` numbers) if missing.
    >>> # ensure_schema(engine, dim=1024)
    """
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.execute(text(f"""CREATE TABLE IF NOT EXISTS run_embeddings (
            run_id text NOT NULL, model text NOT NULL, revision text NOT NULL, split text NOT NULL, repo text NOT NULL,
            task_id text NOT NULL, label integer NOT NULL, patch text NOT NULL, embedding vector({int(dim)}) NOT NULL,
            PRIMARY KEY (run_id, model))"""))


def _literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.7g}" for x in vec) + "]"


def save_embeddings(engine: Engine, cases: list[dict[str, Any]], model: str, revision: str) -> None:
    """Store cases {id, vec, label, repo, task_id, split, patch}; the same (run, model) replaces the old row."""
    rows = [{"run_id": c["id"], "model": model, "revision": revision, "split": c["split"], "repo": c["repo"],
             "task_id": c["task_id"], "label": c["label"], "patch": c["patch"], "embedding": _literal(c["vec"])}
            for c in cases]
    with engine.begin() as conn:
        conn.execute(text("""INSERT INTO run_embeddings (run_id, model, revision, split, repo, task_id, label, patch, embedding)
            VALUES (:run_id, :model, :revision, :split, :repo, :task_id, :label, :patch, CAST(:embedding AS vector))
            ON CONFLICT (run_id, model) DO UPDATE SET revision = EXCLUDED.revision, split = EXCLUDED.split,
            repo = EXCLUDED.repo, task_id = EXCLUDED.task_id, label = EXCLUDED.label, patch = EXCLUDED.patch,
            embedding = EXCLUDED.embedding"""), rows)


def search_pg(engine: Engine, vec: list[float], model: str, k: int, repo: str, task_id: str) -> list[dict[str, Any]]:
    """The `k` train cases nearest to `vec` by cosine distance for `model`, never from `repo` or task `task_id`
    (the same rule as `search.search_neighbors`).
    """
    with engine.connect() as conn:
        rows = conn.execute(text("""SELECT run_id, label, repo, task_id, patch FROM run_embeddings
            WHERE model = :model AND split = 'train' AND repo <> :repo AND task_id <> :task_id
            ORDER BY embedding <=> CAST(:vec AS vector) LIMIT :k"""),
                            {"model": model, "repo": repo, "task_id": task_id, "vec": _literal(vec), "k": k})
        return [{"id": r.run_id, "label": r.label, "repo": r.repo, "task_id": r.task_id, "patch": r.patch} for r in rows]
