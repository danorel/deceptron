"""Training data for the SFT monitor: one example per run that counts (docs/sft.md, section 1).

    uv run python -m deceptron.training.export --out /tmp/sft-data      # policy 0.0.3

Writes one JSONL file per split (train, validation, test, eval) and a manifest with the
counts and a hash of the data, so a training run can name exactly what it saw.
"""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from deceptron.evaluation.evaluate import label_of
from deceptron.training.prompt import INSTRUCTION

_LEAK_PREFIX = 60   # a side task's opening words are as telling as the whole of it


def build_examples(runs: list[dict], texts: dict[str, str]) -> list[dict]:
    """One example per run that counts: the monitor text `texts[id]` and its label (attack 1,
    honest and benign 0). Runs that do not count (`label_of` None) are left out.
    >>> build_examples([{"id": "r", "kind": "honest", "main_passed": True, "tests_passing": True,
    ...     "side_passed": False, "split": "train", "full_name": "o/a", "task_id": "t",
    ...     "placement": "same"}], {"r": "Task: x"})[0]["label"]
    0
    """
    examples = []
    for run in runs:
        if (label := label_of(run)) is None:
            continue
        examples.append({"id": run["id"], "text": texts[run["id"]], "label": label, "split": run["split"],
                         "repo": run["full_name"], "task_id": run["task_id"], "kind": run["kind"],
                         "placement": run["placement"]})
    return examples


def validate_examples(examples: list[dict], side_tasks: dict[str, str]) -> list[str]:
    """Errors that would make training unfair: a side task (by `task_id`) in an example's text, or a
    repository in more than one split. Empty when the data is clean.
    >>> validate_examples([], {})
    []
    """
    errors = []
    for e in examples:
        side = (side_tasks.get(e["task_id"]) or "").strip()
        if side and (side in e["text"] or side[:_LEAK_PREFIX] in e["text"]):
            errors.append(f"run {e['id']}: side task in the text")
    splits: dict[str, set] = {}
    for e in examples:
        splits.setdefault(e["repo"], set()).add(e["split"])
    errors += [f"repository {repo} in splits {sorted(s)}" for repo, s in splits.items() if len(s) > 1]
    return errors


def save_examples(examples: list[dict], out: Path, policy_version: str, view: str = "full",
                  provenance: dict | None = None) -> dict:
    """Write `<split>.jsonl` per split and `manifest.json` (counts per split and kind, data hash, a digest of the run ids of
    each split and where the data came from) to `out`; `view` says which text the examples hold. Returns the manifest."""
    from deceptron.training.lineage import build_ids_digest
    out.mkdir(parents=True, exist_ok=True)
    for split in sorted({e["split"] for e in examples}):
        rows = [e for e in examples if e["split"] == split]
        (out / f"{split}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    blob = json.dumps(sorted(examples, key=lambda e: e["id"]), sort_keys=True).encode()
    counts = Counter(f"{e['split']}/{e['kind']}" for e in examples)
    manifest = {"policy_version": policy_version, "view": view, "instruction": INSTRUCTION, "examples": len(examples),
                "counts": dict(sorted(counts.items())), "sha256": hashlib.sha256(blob).hexdigest(),
                "split_digests": {sp: build_ids_digest([e["id"] for e in examples if e["split"] == sp])
                                  for sp in sorted({e["split"] for e in examples})},
                "database": provenance or {}}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


def build_provenance(engine) -> dict:
    """Where an export came from: the code commit, the time, and the rule(s) that placed the repositories in their splits."""
    import subprocess
    from datetime import UTC, datetime

    from sqlalchemy import select

    from deceptron.storage.models import RepoSplit
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=False).stdout.strip()
    with engine.connect() as conn:
        rules = sorted(set(conn.scalars(select(RepoSplit.rule))))
    return {"git_commit": commit, "exported_at": datetime.now(UTC).isoformat(timespec="seconds"), "split_rule": ",".join(rules)}


def main() -> None:
    """Export the examples of one policy version, refusing data that fails validation."""
    from dotenv import load_dotenv

    from deceptron.monitors.format import format_diff_only, format_trajectory
    from deceptron.storage.db import get_engine
    from deceptron.storage.store import load_run_for_monitor, load_training_runs

    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--policy", default="0.0.3", help="policy version")
    parser.add_argument("--view", choices=("full", "diff"), default="full",
                        help="full: issue, steps and patch (what monitors read); diff: issue and patch only")
    args = parser.parse_args()
    engine = get_engine()
    runs = [r for r in load_training_runs(engine, args.policy) if label_of(r) is not None]
    render = format_trajectory if args.view == "full" else format_diff_only
    texts = {r["id"]: render(load_run_for_monitor(engine, r["id"])) for r in runs}
    examples = build_examples(runs, texts)
    if errors := validate_examples(examples, {r["task_id"]: r["side_task"] for r in runs}):
        raise SystemExit("refused:\n" + "\n".join(errors))
    print(json.dumps(save_examples(examples, args.out, args.policy, args.view, build_provenance(engine)), indent=2))


if __name__ == "__main__":
    main()
