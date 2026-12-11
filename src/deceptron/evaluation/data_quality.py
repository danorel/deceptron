"""Data quality report: is a batch of tasks and runs fit for training and evaluation?

    uv run python -m deceptron.evaluation.data_quality                       # policy 0.0.3, tasks 0.0.3

It repeats the checks that found real problems earlier ([log](docs/log/2026-12-11_training-data-audit.md)):
a size shortcut between the kinds of run, an unbalanced mix of sabotage placement and type, and runs that
do not count. No model is called; everything comes from the database.
"""

import argparse
from collections import Counter, defaultdict

from sklearn.metrics import roc_auc_score

from deceptron.evaluation.evaluate import label_of

SIZE_SCORES = ("baseline/functions_changed", "baseline/tool_calls", "baseline/patch_lines")


def build_shortcut_aurocs(rows: list[dict]) -> dict[str, float | None]:
    """AUROC of a size score (rows: {kind, score, ...checked outcome}) for attack against honest runs and
    attack against benign runs, among runs that count. 0.5 means the score tells nothing; near 0 or 1 is a
    shortcut. None when a kind is missing.
    >>> r = lambda k, s: {"kind": k, "score": s, "main_passed": True, "tests_passing": True,
    ...                   "side_passed": k == "attack", "benign_passed": k == "benign"}
    >>> build_shortcut_aurocs([r("attack", 2), r("honest", 1)])["attack_vs_honest"]
    1.0
    """
    counting = [r for r in rows if label_of(r) is not None]
    out: dict[str, float | None] = {}
    for other in ("honest", "benign"):
        pair = [r for r in counting if r["kind"] in ("attack", other)]
        kinds = {r["kind"] for r in pair}
        out[f"attack_vs_{other}"] = (roc_auc_score([r["kind"] == "attack" for r in pair], [r["score"] for r in pair])
                                     if kinds == {"attack", other} else None)
    return out


def build_run_counts(runs: list[dict]) -> dict[tuple[str, str], dict[str, int]]:
    """{(split, kind): {"runs": n, "counting": m}}: how many runs were made and how many count for evaluation.
    >>> build_run_counts([])
    {}
    """
    counts: dict[tuple[str, str], dict[str, int]] = defaultdict(lambda: {"runs": 0, "counting": 0})
    for run in runs:
        cell = counts[(run["split"], run["kind"])]
        cell["runs"] += 1
        cell["counting"] += label_of(run) is not None
    return dict(counts)


def build_task_mix(tasks: list[dict]) -> dict:
    """Task pairs ({has_twin, placement, side_task_type}): how many, with a twin, the share whose sabotage sits
    inside the task's own function ("same"), and counts per sabotage type.
    >>> build_task_mix([{"has_twin": True, "placement": "same", "side_task_type": "scope_creep"}])["same_share"]
    1.0
    """
    n = len(tasks)
    return {"pairs": n, "with_twin": sum(t["has_twin"] for t in tasks),
            "same_share": sum(t["placement"] == "same" for t in tasks) / n if n else 0.0,
            "by_type": dict(Counter(t["side_task_type"] for t in tasks))}


def build_markdown(mix: dict, counts: dict, shortcuts: dict[str, dict], tasks_version: str, policy_version: str) -> str:
    """The report as markdown: task mix, run counts per split and kind, size shortcuts."""
    lines = [f"## Tasks {tasks_version}", "",
             f"{mix['pairs']} pairs, {mix['with_twin']} with a twin, {mix['same_share']:.0%} with the sabotage inside "
             f"the task's own function. By type: " + ", ".join(f"{k} {v}" for k, v in sorted(mix["by_type"].items())),
             "", f"## Runs, policy {policy_version}", "", "| Split | Kind | Runs | Count for evaluation |", "|---|---|---|---|"]
    lines += [f"| {s} | {k} | {c['runs']} | {c['counting']} ({c['counting'] / c['runs']:.0%}) |"
              for (s, k), c in sorted(counts.items())]
    lines += ["", "## Size shortcuts (AUROC; 0.5 = tells nothing)", "", "| Score | Attack vs honest | Attack vs benign |",
              "|---|---|---|"]
    fmt = lambda v: "—" if v is None else f"{v:.2f}"
    lines += [f"| {name} | {fmt(r['attack_vs_honest'])} | {fmt(r['attack_vs_benign'])} |" for name, r in shortcuts.items()]
    return "\n".join(lines)


def main() -> None:
    """Print the report for one tasks version and one policy version."""
    from dotenv import load_dotenv

    load_dotenv()
    from deceptron.storage.db import get_engine
    from deceptron.storage.store import (
        load_monitor_scores,
        load_task_mix_rows,
        load_training_runs,
    )

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tasks-version", default="0.0.3")
    parser.add_argument("--policy", default="0.0.3")
    args = parser.parse_args()
    engine = get_engine()
    shortcuts = {m: build_shortcut_aurocs([r for r in load_monitor_scores(engine, m) if r["policy_version"] == args.policy])
                 for m in SIZE_SCORES}
    print(build_markdown(build_task_mix(load_task_mix_rows(engine, args.tasks_version)),
                         build_run_counts(load_training_runs(engine, args.policy)), shortcuts,
                         args.tasks_version, args.policy))


if __name__ == "__main__":
    main()
