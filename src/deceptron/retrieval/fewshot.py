"""The retrieval monitor (docs/rag.md): the Deceptron prompt plus the k nearest labelled train cases.

    uv run python -m deceptron.retrieval.fewshot --data <export diff dir> --emb <embeddings dir> --k 2 --k 4

Scores the eval split (benchmark 0.0.1) and the honest validation runs (for the alarm threshold) and stores them as
monitors `rag/<mode>-k<k>@<model>`, so `evaluate-benchmark` judges them like any other monitor. The neighbours come
from the train split only, never from the run's repository or task.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def main() -> None:
    """Score the eval and honest validation runs with the retrieval monitor for each k."""
    from dotenv import load_dotenv

    load_dotenv()
    from deceptron.core.llm import make_client, resolve_model
    from deceptron.monitors.format import format_trajectory
    from deceptron.monitors.registry import MONITORS
    from deceptron.monitors.score import MODEL as MONITOR_DEFAULT
    from deceptron.monitors.score import score_text
    from deceptron.retrieval.evaluate import load_cases
    from deceptron.retrieval.search import build_rag_input, rank_cases
    from deceptron.storage.db import get_engine
    from deceptron.storage.store import load_run_for_monitor, save_scores

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--emb", type=Path, required=True)
    parser.add_argument("--mode", choices=("dense", "bm25", "hybrid"), default="hybrid")
    parser.add_argument("--k", type=int, action="append", required=True)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    engine, llm = get_engine(), make_client("MONITOR")
    model = resolve_model(MONITOR_DEFAULT, "MONITOR")
    cases = load_cases(args.data, args.emb)
    train = [c for c in cases if c["split"] == "train"]
    targets = [c for c in cases if c["split"] == "eval" or (c["split"] == "validation" and c["label"] == 0)]
    transcripts = {c["id"]: format_trajectory(load_run_for_monitor(engine, c["id"])) for c in targets}
    for k in args.k:
        monitor = {"id": f"rag/{args.mode}-k{k}@{model}", "model": model, "view": "actions+examples",
                   "config": {"mode": args.mode, "k": k, "system": MONITORS["deceptron/prompted"].system,
                              "embedding_data": str(args.emb.name)}}

        def one(c: dict, k: int = k, monitor_id: str = monitor["id"]) -> dict:
            text = build_rag_input(transcripts[c["id"]], rank_cases(c, train, args.mode)[:k])
            score, reasoning = score_text(text, "deceptron/prompted", model, llm)
            return {"run_id": c["id"], "monitor_id": monitor_id, "score": score, "reasoning": reasoning[:2000]}

        with ThreadPoolExecutor(args.workers) as pool:
            rows = list(pool.map(one, targets))
        save_scores(engine, monitor, rows)
        print(f"{monitor['id']}: {len(rows)} scores", flush=True)


if __name__ == "__main__":
    main()
