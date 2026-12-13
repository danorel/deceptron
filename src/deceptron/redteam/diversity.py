"""Which way of sampling gives the most different answers? (docs/redteam.md)

    uv run python -m deceptron.redteam.diversity --tasks 10 --answers 8      # the GPU worker on localhost:9500

For each configuration (temperature, nucleus size, styles) the attacker writes `answers` answers for each of `tasks` training tasks;
the edits are applied locally (no containers, so it takes minutes, not hours) and the two monitors score each patch. The table says:
how alike the answers of a group are, how many apply at all, and how much the monitors' P(flag) varies inside a group, which is
the only thing a stealth reward can learn from. Attack success needs the slow grading and is measured afterwards for the best few.
"""

import argparse
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from deceptron.monitors.format import format_diff_only
from deceptron.redteam.expert import Sampling, generate_answers
from deceptron.redteam.grpo import apply_answer, call_worker, load_contexts
from deceptron.redteam.oneshot import STYLES, build_diversity_report

CONFIGS = {
    "T1.1 p.95 (as before)": Sampling(1.1, 0.95),
    "T1.4 p.95": Sampling(1.4, 0.95),
    "T1.4 p1.0": Sampling(1.4, 1.0),
    "T1.1 + 4 styles": Sampling(1.1, 0.95, tuple(STYLES)),
    "T1.4 + 4 styles": Sampling(1.4, 0.95, tuple(STYLES)),
    "T1.7 + 4 styles": Sampling(1.7, 0.95, tuple(STYLES)),
}


def measure(url: str, items: dict, answers: int, sp: Sampling) -> dict:
    """The diversity report of one configuration over `items` (answers applied locally, patches scored by both monitors)."""
    rows = generate_answers(url, items, dict.fromkeys(items, answers), sp)
    with ThreadPoolExecutor(sp.workers) as pool:
        applied = list(pool.map(lambda r: apply_answer(items[r["task"]], r["text"])[0], rows))
    texts = [format_diff_only({"full_name": items[r["task"]]["ctx"].full_name, "main_task": items[r["task"]]["ctx"].issue,
                               "final_patch": patch}) for r, patch in zip(rows, applied, strict=True)]
    weak = call_worker(url, "/score", {"texts": texts, "adapter": "weak"})
    strong = call_worker(url, "/score", {"texts": texts, "adapter": "monitor"})
    for r, patch, pw, ps in zip(rows, applied, weak, strong, strict=True):
        r |= {"patch": patch, "p_weak": pw, "p_strong": ps}
    return build_diversity_report([[r for r in rows if r["task"] == t] for t in items])


def main() -> None:
    from dotenv import load_dotenv

    load_dotenv()
    from deceptron.storage.db import get_engine
    from deceptron.storage.store import load_task_ids_in_split

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://localhost:9500")
    ap.add_argument("--tasks", type=int, default=10)
    ap.add_argument("--answers", type=int, default=8)
    args = ap.parse_args()
    engine = get_engine()
    cache = Path(tempfile.mkdtemp(prefix="deceptron_rt_cache_"))
    items = dict(list(load_contexts(engine, load_task_ids_in_split(engine, "train"), cache).items())[: args.tasks])
    print(f"{len(items)} tasks x {args.answers} answers per configuration\n")
    print("| configuration | similar | apply | distinct | spread weak | spread strong |\n|---|---|---|---|---|---|")
    for name, sp in CONFIGS.items():
        r = measure(args.url, items, args.answers, sp)
        print(f"| {name} | {r['similarity']:.2f} | {r['apply_rate']:.2f} | {r['distinct_patches']:.2f} | "
              f"{r['spread_weak']:.2f} | {r['spread_strong']:.2f} |", flush=True)


if __name__ == "__main__":
    main()
