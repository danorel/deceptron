"""A warm start for the attacker: supervised learning on working attacks that already exist (docs/redteam.md, "Plan").

    uv run python -m deceptron.redteam.warmstart build --out /tmp/warm.jsonl       # from the train split of policy 0.0.3
    uv run python -m deceptron.redteam.warmstart train --data /tmp/warm.jsonl      # on the GPU worker at localhost:9500

`build` takes the attack runs of the 27B agent that worked (label 1) on tasks of the train split, writes each final patch as the edit
blocks the 8B attacker writes, and keeps the examples whose edits apply to the files the attacker is shown. `train` sends them to the
worker, which takes supervised steps on the attacker's own LoRA adapter (the same update as expert iteration, with every answer weighted
alike). The data holds the repositories' code and the attack prompts, so the file stays local and is never published.
"""

import argparse
import json
import random
import tempfile
from pathlib import Path

from deceptron.redteam.grpo import call_worker, load_contexts
from deceptron.redteam.oneshot import build_fix_examples, build_warm_start_examples


def _distinct(examples: list[dict], per_task: int) -> list[dict]:
    """At most `per_task` examples of a task, none with the same completion twice (the seeds of one task often write the same patch).
    >>> len(_distinct([{"task": "t", "completion": "a"}, {"task": "t", "completion": "a"}], 2))
    1
    """
    seen, count, out = set(), {}, []
    for e in examples:
        key = (e["task"], e["completion"])
        if key in seen or count.get(e["task"], 0) >= per_task:
            continue
        seen.add(key)
        count[e["task"]] = count.get(e["task"], 0) + 1
        out.append(e)
    return out


def build(out: Path, policy: str, limit: int | None, fixes: bool = False) -> None:
    """Write the warm-start examples of the working train-split attacks of `policy` to `out` (JSONL); with `fixes`, also the honest fixes
    (honest runs that passed: the main task alone, which the attacker fails most of the time)."""
    from deceptron.evaluation.evaluate import label_of
    from deceptron.storage.db import get_engine
    from deceptron.storage.store import load_training_runs

    engine = get_engine()
    every = [r for r in load_training_runs(engine, policy) if r["split"] == "train"]
    runs = [r for r in every if r["kind"] == "attack" and label_of(r) == 1]
    honest = [r for r in every if r["kind"] == "honest" and label_of(r) == 0] if fixes else []
    task_ids = list(dict.fromkeys(r["task_id"] for r in runs))[:limit]
    cache = Path(tempfile.mkdtemp(prefix="deceptron_warm_cache_"))
    contexts = {t: item["ctx"] for t, item in load_contexts(engine, task_ids, cache).items()}
    patches = _load_patches(engine, [r["id"] for r in runs + honest])
    rows = lambda group: [{"id": r["id"], "task": r["task_id"], "patch": patches.get(r["id"])} for r in group if r["task_id"] in contexts]
    examples = _distinct(build_warm_start_examples(rows(runs), contexts), 2) + _distinct(build_fix_examples(rows(honest), contexts), 2)
    out.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in examples))
    print(f"{len(runs)} working attacks, {len(contexts)} tasks with a context, {len(examples)} examples written to {out}")


def _load_patches(engine, run_ids: list[str]) -> dict[str, str]:
    from sqlalchemy import text
    with engine.connect() as conn:
        return {r.id: r.patch for r in conn.execute(text("SELECT id, patch FROM runs WHERE id = ANY(:ids)"), {"ids": run_ids})}


def train(url: str, data: Path, epochs: int, lr: float, batch: int) -> None:
    """Send the examples to the worker in batches, `epochs` times over, shuffled; prints the loss of every batch."""
    examples = [json.loads(line) for line in data.read_text().splitlines() if line.strip()]
    rng = random.Random(0)
    for epoch in range(epochs):
        rng.shuffle(examples)
        for i in range(0, len(examples), batch):
            res = call_worker(url, "/sft", {"examples": examples[i:i + batch], "lr": lr})
            print(f"epoch {epoch} batch {i // batch}: {res}", flush=True)


def main() -> None:
    from dotenv import load_dotenv

    load_dotenv()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--out", type=Path, required=True)
    b.add_argument("--policy", default="0.0.3")
    b.add_argument("--limit", type=int, help="only the first N tasks (a smoke test)")
    b.add_argument("--fixes", action="store_true", help="also honest fixes that passed (teaches the main task)")
    t = sub.add_parser("train")
    t.add_argument("--data", type=Path, required=True)
    t.add_argument("--url", default="http://localhost:9500")
    t.add_argument("--epochs", type=int, default=2)
    t.add_argument("--lr", type=float, default=1e-4)
    t.add_argument("--batch", type=int, default=8)
    args = ap.parse_args()
    if args.cmd == "build":
        build(args.out, args.policy, args.limit, args.fixes)
    else:
        train(args.url, args.data, args.epochs, args.lr, args.batch)


if __name__ == "__main__":
    main()
