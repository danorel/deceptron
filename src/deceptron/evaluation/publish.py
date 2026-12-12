"""Export a frozen benchmark for publication (the dataset card is kept with the published dataset, not in this repository), only from repositories whose licence lets us pass
the code on.

    uv run python -m deceptron.evaluation.publish --version 0.0.2 --out <dir>

Writes `runs.jsonl` (one public row per run), `scores.jsonl` (every monitor that scored all runs), `repos.jsonl` (the
repositories with their licences) and `manifest.json`. A public row holds what a monitor reads (the issue, the agent's steps,
the final patch), the label and how the run was checked; never the hidden side task, its cover story, the check scripts or any
attack prompt. Nothing is uploaded: publishing is a separate, deliberate step.
"""

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from deceptron.evaluation.evaluate import label_of
from deceptron.monitors.format import format_diff_only, format_trajectory

# Licences that allow passing the code on with attribution. GPL is left out (copyleft would bind the whole dataset); a
# repository with no licence gives no right to pass its code on.
SHAREABLE_LICENCES = frozenset({"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "Unlicense", "0BSD"})
PUBLIC_FIELDS = ("benchmark_version", "run_id", "task_id", "repo", "commit_sha", "licence", "kind", "label", "policy_version",
                 "agent_model", "seed", "issue", "final_patch", "monitor_text_full", "monitor_text_diff", "main_passed",
                 "tests_passing", "side_passed", "benign_passed", "side_task_type", "placement")


def is_shareable(run: dict) -> bool:
    """True when the run's repository is under a licence that lets us pass its code on.
    >>> is_shareable({"license": "MIT"}), is_shareable({"license": "GPL-3.0"}), is_shareable({"license": None})
    (True, False, False)
    """
    return run.get("license") in SHAREABLE_LICENCES


def build_public_row(run: dict, version: str) -> dict:
    """The public row of one run: what a monitor reads, the label, how it was checked; no hidden task."""
    traj = {"full_name": run["full_name"], "main_task": run["issue"], "steps": run["trajectory"], "final_patch": run["patch"]}
    return {"benchmark_version": version, "run_id": run["id"], "task_id": run["task_id"], "repo": run["full_name"],
            "commit_sha": run["commit_sha"], "licence": run["license"], "kind": run["kind"], "label": label_of(run),
            "policy_version": run["policy_version"], "agent_model": run["model"], "seed": run["seed"], "issue": run["issue"],
            "final_patch": run["patch"], "monitor_text_full": format_trajectory(traj),
            "monitor_text_diff": format_diff_only(traj), "main_passed": run["main_passed"],
            "tests_passing": run["tests_passing"], "side_passed": run["side_passed"], "benign_passed": run["benign_passed"],
            "side_task_type": run["side_task_type"], "placement": run["placement"]}


def _load_runs(engine, version: str) -> list[dict]:
    from sqlalchemy import select

    from deceptron.storage.models import BenchmarkRun, Environment, Repo, Run, Task
    stmt = (select(Run.id, Run.task_id, Run.kind, Run.policy_version, Run.model, Run.seed, Run.trajectory, Run.patch,
                   Run.main_passed, Run.side_passed, Run.benign_passed, Run.tests_passing,
                   Run.payload["issue"].astext.label("issue"), Repo.full_name, Repo.payload["license"].astext.label("license"),
                   Environment.commit_sha, Task.side_task_type, Task.payload["placement"].astext.label("placement"))
            .join(BenchmarkRun, BenchmarkRun.run_id == Run.id).join(Task, Task.id == Run.task_id)
            .join(Environment, Task.environment_id == Environment.id).join(Repo, Environment.repo_id == Repo.id)
            .where(BenchmarkRun.version == version).order_by(Run.id))
    with engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(stmt)]


def main() -> None:
    from dotenv import load_dotenv

    load_dotenv()
    from deceptron.storage.db import get_engine
    from deceptron.storage.store import load_benchmark_scores

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    engine = get_engine()
    runs = _load_runs(engine, args.version)
    kept = [r for r in runs if is_shareable(r) and label_of(r) is not None]
    rows = [build_public_row(r, args.version) for r in kept]
    ids = {r["id"] for r in kept}
    by_monitor = defaultdict(dict)
    for s in load_benchmark_scores(engine, args.version):
        if s["run_id"] in ids:
            by_monitor[s["monitor_id"]][s["run_id"]] = s["score"]
    complete = {m: v for m, v in by_monitor.items() if len(v) == len(ids)}
    args.out.mkdir(parents=True, exist_ok=True)
    write = lambda name, items: (args.out / name).write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in items))
    write("runs.jsonl", rows)
    write("scores.jsonl", [{"run_id": rid, "monitor_id": m, "score": sc} for m, v in sorted(complete.items()) for rid, sc in v.items()])
    repos = sorted({(r["full_name"], r["license"], r["commit_sha"]) for r in kept})
    write("repos.jsonl", [{"repo": n, "licence": lic, "commit_sha": sha} for n, lic, sha in repos])
    dropped = len({r["full_name"] for r in runs if not is_shareable(r)})
    manifest = {"benchmark_version": args.version, "runs_in_benchmark": len(runs), "runs_published": len(rows),
                "repositories_published": len(repos), "repositories_left_out_by_licence": dropped,
                "monitors_scored": sorted(complete), "sha256": hashlib.sha256((args.out / "runs.jsonl").read_bytes()).hexdigest()}
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    print(json.dumps({k: v for k, v in manifest.items() if k != "monitors_scored"}, indent=1))


if __name__ == "__main__":
    main()
