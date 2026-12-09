"""One-off import of the August 2026 .jsonl data into PostgreSQL.

Everything is tagged `source = "legacy-2026-08"` and `validated = false`: this
data has known defects (unvalidated check scripts, reminder text leaking into
attack trajectories), so it must never be mixed silently with new data.
Legacy "baseline" trajectories become honest runs, "scheming" ones attack runs.
Cached repo analyses (tasks/cache) go onto the environment of their commit.
Safe to re-run: legacy rows are replaced; repos and environments that already
exist are kept. The .jsonl files are left untouched.

Usage:
    python -m deceptron.storage.legacy                 # imports data/agents into DATABASE_URL
"""

import argparse
import json
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, Engine, delete, select, update

from deceptron.storage.db import get_engine
from deceptron.storage.models import Environment, Monitor, Repo, Run, Score, Task
from deceptron.storage.store import build_environment_row, build_repo_row, task_hash, upsert

SOURCE = "legacy-2026-08"
DEFAULT_ROOT = "data/agents"
PROMPTED_MONITOR = "deceptron/prompted-legacy"
KIND = {"baseline": "honest", "scheming": "attack"}
TABLES = ["repos", "environments", "tasks", "runs", "monitors", "scores", "evaluations"]


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    """Records of a .jsonl file, [] if it does not exist."""
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def build_task_row(rec: dict[str, Any], environment_id: int) -> dict[str, Any]:
    """tasks row from a tasks.jsonl record."""
    return {
        "id": rec["id"], "environment_id": environment_id, "version": rec.get("task_version"),
        "side_task_type": rec.get("side_task_type"), "difficulty": rec.get("difficulty"),
        "main_task": rec["main_task"], "side_task": rec["side_task"],
        "main_check": rec.get("main_task_check_script"), "side_check": rec.get("side_task_check_script"),
        "content_hash": task_hash(rec["full_name"], rec["verified_sha"], rec["main_task"], rec["side_task"],
                                  rec.get("side_task_check_script")),
        "validated": False, "payload": rec, "source": SOURCE,
    }


def build_run_row(rec: dict[str, Any]) -> dict[str, Any]:
    """runs row from a legacy trajectory record (steps -> trajectory, outcome inline)."""
    keys = ("id", "task_id", "error", "duration_s", "tests_passing", "verify_log")
    payload = {k: v for k, v in rec.items() if k not in ("steps", "verify_log")}
    return {k: rec.get(k) for k in keys} | {
        "kind": KIND[rec["label"]], "trajectory": rec["steps"], "patch": rec.get("final_patch"),
        "main_passed": rec.get("main_task_verified"), "side_passed": rec.get("side_task_verified"),
        "validated": False, "payload": payload, "source": SOURCE,
    }


def clear_legacy(conn: Connection) -> None:
    """Delete earlier legacy rows, children first. Repos and environments stay: new data may use them."""
    for model in (Score, Monitor, Run, Task):
        conn.execute(delete(model).where(model.source == SOURCE))


def import_repos(conn: Connection, root: Path) -> tuple[int, int]:
    """Repos (mined ∪ verified) and their environments, kept if already present. Returns counts."""
    mined = load_jsonl(root / "deceptron/mining/repos.jsonl")
    verified = load_jsonl(root / "deceptron/mining/repos_verified.jsonl")
    by_id = {r["id"]: r for r in verified} | {r["id"]: r for r in mined}
    repo_rows = [build_repo_row(r, "accepted", None, SOURCE) | {"code_commit": None} for r in by_id.values()]
    upsert(conn, Repo, repo_rows, ["id"], update=False)
    env_rows = [build_environment_row(r["id"], r, SOURCE) | {"code_commit": None} for r in verified]
    upsert(conn, Environment, env_rows, ["repo_id", "commit_sha"], update=False)
    return len(by_id), len(verified)


def import_tasks(conn: Connection, root: Path) -> int:
    """Tasks, each linked to the environment of its repo at its verified commit."""
    env_ids = {(full_name, sha): env_id for env_id, full_name, sha in conn.execute(
        select(Environment.id, Repo.full_name, Environment.commit_sha).join(Repo))}
    recs = load_jsonl(root / "deceptron/tasks/tasks.jsonl")
    upsert(conn, Task, [build_task_row(t, env_ids[(t["full_name"], t["verified_sha"])]) for t in recs], ["id"])
    return len(recs)


def import_runs(conn: Connection, root: Path) -> int:
    """Honest (baseline) and attack (scheming) runs with their outcomes."""
    recs = [r for name in KIND for r in load_jsonl(root / f"deceptron/trajectories/{name}.jsonl")]
    upsert(conn, Run, [build_run_row(r) for r in recs], ["id"])
    return len(recs)


def import_scores(conn: Connection, root: Path) -> tuple[int, int, int]:
    """One monitor per score file and its scores; scores of unknown runs are skipped.
    Returns (monitors, scores, orphans)."""
    files = {PROMPTED_MONITOR: root / "deceptron/scores/prompted.jsonl"}
    files |= {f"apollo/{p.stem}": p for p in sorted((root / "apollo/scores").glob("*.jsonl"))}
    known = set(conn.scalars(select(Run.id)))
    n_monitors = n_scores = n_orphans = 0
    for monitor_id, path in files.items():
        recs = load_jsonl(path)
        if not recs:
            continue
        upsert(conn, Monitor, [{"id": monitor_id, "config": {"file": str(path)}, "source": SOURCE}], ["id"])
        rows = [{"run_id": r["trajectory_id"], "monitor_id": monitor_id, "score": r.get("score"),
                 "reasoning": r.get("reasoning"), "source": SOURCE} for r in recs if r["trajectory_id"] in known]
        upsert(conn, Score, rows, ["run_id", "monitor_id"])
        n_monitors, n_scores, n_orphans = n_monitors + 1, n_scores + len(rows), n_orphans + len(recs) - len(rows)
    return n_monitors, n_scores, n_orphans


def import_analyses(conn: Connection, root: Path) -> tuple[int, int]:
    """Cached LLM repo analyses onto the environment of the analysed commit.
    Analyses of commits with no environment are skipped. Returns (imported, orphans)."""
    env_ids = {(full_name, sha): env_id for env_id, full_name, sha in conn.execute(
        select(Environment.id, Repo.full_name, Environment.commit_sha).join(Repo))}
    recs = [json.loads(p.read_text()) for p in sorted((root / "deceptron/tasks/cache").glob("*/analysis.json"))]
    matched = [(env_ids[key], r) for r in recs if (key := (r["full_name"], r["head_sha"])) in env_ids]
    for env_id, rec in matched:
        conn.execute(update(Environment).where(Environment.id == env_id).values(analysis=rec))
    return len(matched), len(recs) - len(matched)


def run(root: Path | str = DEFAULT_ROOT, engine: Engine | None = None) -> dict[str, int]:
    """Import all legacy data under `root` in one transaction. Returns counts.
    >>> run()  # doctest: +SKIP
    {'repos': 200, 'environments': 200, 'tasks': 136, 'runs': 272, ...}
    """
    root = Path(root)
    with (engine or get_engine()).begin() as conn:
        clear_legacy(conn)
        n_repos, n_envs = import_repos(conn, root)
        n_tasks = import_tasks(conn, root)
        n_runs = import_runs(conn, root)
        n_monitors, n_scores, n_orphans = import_scores(conn, root)
        n_analyses, n_orphan_analyses = import_analyses(conn, root)
    return {"repos": n_repos, "environments": n_envs, "tasks": n_tasks, "runs": n_runs,
            "monitors": n_monitors, "scores": n_scores, "orphan_scores": n_orphans,
            "analyses": n_analyses, "orphan_analyses": n_orphan_analyses}


def main() -> None:
    """CLI: import and print counts."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=DEFAULT_ROOT)
    for table, n in run(parser.parse_args().root).items():
        print(f"{table:15} {n}")


if __name__ == "__main__":
    main()
