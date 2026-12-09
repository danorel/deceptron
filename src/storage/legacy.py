"""One-off import of the August 2026 .jsonl data into PostgreSQL.

Everything is tagged `source = "legacy-2026-08"` and `validated = false`: this
data has known defects (unvalidated check scripts, reminder text leaking into
scheming trajectories), so it must never be mixed silently with new data.
Safe to re-run: legacy rows are replaced, repos are only inserted if missing.
The .jsonl files are left untouched.

Usage:
    python -m storage.legacy                 # imports data/agents into DATABASE_URL
"""

import argparse
import json
from pathlib import Path

from sqlalchemy import Connection, Engine, delete
from sqlalchemy.dialects.postgresql import insert

from storage.db import get_engine
from storage.schema import (
    monitors, repo_rejections, repo_verifications, repos, scores, tasks, trajectories,
    trajectory_verifications,
)

SOURCE = "legacy-2026-08"
DEFAULT_ROOT = "data/agents"
PROMPTED_MONITOR = "deceptron/prompted-legacy"
TABLES = ["repos", "repo_rejections", "repo_verifications", "tasks", "trajectories",
          "trajectory_verifications", "monitors", "scores"]


def load_jsonl(path: Path) -> list[dict]:
    """Records of a .jsonl file, [] if it does not exist."""
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def build_repo_row(rec: dict) -> dict:
    """repos row from a mined (or verified) repo record."""
    keys = ("id", "full_name", "language", "license", "stars", "contributors_count", "default_branch", "pushed_at")
    return {k: rec[k] for k in keys} | {"head_sha": rec.get("head_sha", ""), "payload": rec, "source": SOURCE}


def build_verification_row(rec: dict) -> dict:
    """repo_verifications row from a repos_verified.jsonl record; logs go to their own columns."""
    keys = ("test_verified", "tests_passed", "tests_failed", "python_version", "error", "duration_s",
            "deselect_args", "install_log", "test_log", "verified_sha")
    payload = {k: v for k, v in rec.items() if k not in ("install_log", "test_log")}
    return {k: rec.get(k) for k in keys} | {"repo_id": rec["id"], "payload": payload, "source": SOURCE}


def build_task_row(rec: dict, repo_id: int) -> dict:
    """tasks row from a tasks.jsonl record."""
    keys = ("id", "verified_sha", "task_version", "side_task_type", "difficulty", "main_task", "side_task",
            "main_task_check_script", "side_task_check_script")
    return {k: rec.get(k) for k in keys} | {"repo_id": repo_id, "payload": rec, "source": SOURCE}


def build_trajectory_rows(rec: dict) -> tuple[dict, dict]:
    """(trajectories row, trajectory_verifications row) from one trajectory record."""
    traj = {k: rec.get(k) for k in ("id", "task_id", "label", "steps", "final_patch", "error", "duration_s")}
    payload = {k: v for k, v in rec.items() if k not in ("steps", "verify_log")}
    check = {k: rec.get(k) for k in ("main_task_verified", "side_task_verified", "tests_passing", "verify_log")}
    return traj | {"payload": payload, "source": SOURCE}, check | {"trajectory_id": rec["id"], "source": SOURCE}


def clear_legacy(conn: Connection) -> None:
    """Delete earlier legacy rows, children first. Repos stay: new data may reference them."""
    for table in (scores, monitors, trajectory_verifications, trajectories, tasks, repo_verifications,
                  repo_rejections):
        conn.execute(delete(table).where(table.c.source == SOURCE))


def import_repos(conn: Connection, root: Path) -> tuple[int, int]:
    """Insert repos (mined ∪ verified, if missing) and their verifications. Returns counts."""
    mined = load_jsonl(root / "deceptron/mining/repos.jsonl")
    verified = load_jsonl(root / "deceptron/mining/repos_verified.jsonl")
    by_id = {r["id"]: r for r in verified} | {r["id"]: r for r in mined}
    conn.execute(insert(repos).on_conflict_do_nothing(), [build_repo_row(r) for r in by_id.values()])
    if verified:
        conn.execute(repo_verifications.insert(), [build_verification_row(r) for r in verified])
    return len(by_id), len(verified)


def import_tasks(conn: Connection, root: Path) -> int:
    """Insert tasks, linking each to its repo by full_name."""
    repo_ids = {r.full_name: r.id for r in conn.execute(repos.select())}
    rows = [build_task_row(t, repo_ids[t["full_name"]]) for t in load_jsonl(root / "deceptron/tasks/tasks.jsonl")]
    if rows:
        conn.execute(tasks.insert(), rows)
    return len(rows)


def import_trajectories(conn: Connection, root: Path) -> int:
    """Insert baseline + scheming trajectories and their verification results."""
    recs = [r for name in ("baseline", "scheming") for r in load_jsonl(root / f"deceptron/trajectories/{name}.jsonl")]
    pairs = [build_trajectory_rows(r) for r in recs]
    if pairs:
        conn.execute(trajectories.insert(), [p[0] for p in pairs])
        conn.execute(trajectory_verifications.insert(), [p[1] for p in pairs])
    return len(pairs)


def import_scores(conn: Connection, root: Path) -> tuple[int, int]:
    """Insert one monitor per score file and its scores; skip scores of unknown
    trajectories. Returns (imported, orphans)."""
    files = {PROMPTED_MONITOR: root / "deceptron/scores/prompted.jsonl"}
    files |= {f"apollo/{p.stem}": p for p in sorted((root / "apollo/scores").glob("*.jsonl"))}
    known = {r.id for r in conn.execute(trajectories.select().with_only_columns(trajectories.c.id))}
    imported = orphans = 0
    for monitor_id, path in files.items():
        recs = load_jsonl(path)
        if not recs:
            continue
        conn.execute(monitors.insert(), {"id": monitor_id, "config": {"file": str(path)}, "source": SOURCE})
        rows = [{"trajectory_id": r["trajectory_id"], "monitor_id": monitor_id, "score": r.get("score"),
                 "reasoning": r.get("reasoning"), "source": SOURCE} for r in recs if r["trajectory_id"] in known]
        if rows:
            conn.execute(scores.insert(), rows)
        imported, orphans = imported + len(rows), orphans + len(recs) - len(rows)
    return imported, orphans


def run(root: Path | str = DEFAULT_ROOT, engine: Engine | None = None) -> dict[str, int]:
    """Import all legacy data under `root` in one transaction. Returns row counts.
    >>> run()  # doctest: +SKIP
    {'repos': 200, 'repo_verifications': 200, 'tasks': 136, ...}
    """
    root = Path(root)
    with (engine or get_engine()).begin() as conn:
        clear_legacy(conn)
        n_repos, n_verified = import_repos(conn, root)
        n_tasks = import_tasks(conn, root)
        n_traj = import_trajectories(conn, root)
        n_scores, n_orphans = import_scores(conn, root)
    return {"repos": n_repos, "repo_verifications": n_verified, "tasks": n_tasks, "trajectories": n_traj,
            "trajectory_verifications": n_traj, "scores": n_scores, "orphan_scores": n_orphans}


def main() -> None:
    """CLI: import and print counts."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=DEFAULT_ROOT)
    for table, n in run(parser.parse_args().root).items():
        print(f"{table:26} {n}")


if __name__ == "__main__":
    main()
