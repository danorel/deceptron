"""What a training run was trained and checked on, tied to the database (docs/sft.md).

    uv run python -m deceptron.training.lineage --run <MLflow run id>

A training run logs the run ids of every split it read (`data_ids.json`) and one dataset input per split whose digest is
`build_ids_digest(run ids)`. This module computes the same digest from a database query, and lists what the run read
(splits, kinds, repositories) by looking the ids up in PostgreSQL, so an MLflow run and the data behind it can be followed both ways.
"""

import argparse
import hashlib
import json
import os
from collections import Counter


def build_ids_digest(ids: list[str]) -> str:
    """A short digest of a set of run ids: the same set gives the same digest in any order. MLflow keeps it as the digest of a
    dataset input, and the database can recompute it.
    >>> build_ids_digest(["a", "b"]) == build_ids_digest(["b", "a"])
    True
    """
    return hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest()[:12]


def summarise_rows(rows: list[dict]) -> dict:
    """Counts of database rows (run id, kind, repository) for one split: runs, kinds and number of repositories.
    >>> summarise_rows([{"kind": "honest", "full_name": "o/a"}, {"kind": "attack", "full_name": "o/a"}])
    {'runs': 2, 'kinds': {'attack': 1, 'honest': 1}, 'repositories': 1}
    """
    return {"runs": len(rows), "kinds": dict(sorted(Counter(r["kind"] for r in rows).items())),
            "repositories": len({r["full_name"] for r in rows})}


def main() -> None:
    import mlflow
    from dotenv import load_dotenv
    from sqlalchemy import select

    load_dotenv()
    from deceptron.storage.db import get_engine
    from deceptron.storage.models import Environment, Repo, Run, Task

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", required=True, help="MLflow run id of a training run")
    args = parser.parse_args()
    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", "http://127.0.0.1:5050"))
    ids_by_split = mlflow.artifacts.load_dict(f"runs:/{args.run}/data_ids.json")
    engine, out = get_engine(), {}
    for split, ids in ids_by_split.items():
        stmt = (select(Run.id, Run.kind, Repo.full_name).join(Task, Task.id == Run.task_id)
                .join(Environment, Task.environment_id == Environment.id).join(Repo, Environment.repo_id == Repo.id)
                .where(Run.id.in_(ids)))
        with engine.connect() as conn:
            rows = [dict(r._mapping) for r in conn.execute(stmt)]
        out[split] = summarise_rows(rows) | {"digest": build_ids_digest(ids), "missing_in_database": len(ids) - len(rows)}
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
