"""Store an SFT training run's predictions as monitor scores (docs/sft.md, section 4).

    uv run python -m deceptron.training.save --run <MLflow run id>

Downloads `predictions.jsonl` from the MLflow run (or reads `--predictions <file>`, written by
`deceptron.training.predict` for runs made after the training) and saves one score per run under the
monitor `sft/<run name>-<run id start>@<base model>`, so `evaluate-benchmark` reads it like any monitor.
"""

import argparse
import json
import os
from pathlib import Path


def build_sft_monitor_id(run_name: str, run_id: str, base: str, view: str = "full") -> str:
    """Monitor id of a training run: its name, the input view ("full" run text or "diff" issue + patch)
    and the start of its MLflow id, so runs with equal hyperparameters never share an id.
    >>> build_sft_monitor_id("lora-r16-lr1e-4-s0", "6acb05fdaaaa", "Qwen/Qwen3-8B", "diff")
    'sft/lora-r16-lr1e-4-s0-diff-6acb05fd@Qwen/Qwen3-8B'
    """
    return f"sft/{run_name}-{view}-{run_id[:8]}@{base}"


def build_score_rows(predictions: list[dict], monitor_id: str) -> list[dict]:
    """Score rows from predictions {id, p}: P(YES) × 1000 rounded, the exact p kept as text.
    >>> build_score_rows([{"id": "r", "p": 0.5}], "sft/x@m")[0]["score"]
    500
    """
    return [{"run_id": p["id"], "monitor_id": monitor_id, "score": round(p["p"] * 1000),
             "reasoning": f"p={p['p']:.4f}"} for p in predictions]


def main() -> None:
    """Fetch one MLflow run's predictions and store them as scores."""
    import mlflow
    from dotenv import load_dotenv

    from deceptron.storage.db import get_engine
    from deceptron.storage.store import save_scores

    load_dotenv()
    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", "http://127.0.0.1:5050"))
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", required=True, help="MLflow run id")
    parser.add_argument("--predictions", type=Path, help="predictions file from deceptron.training.predict "
                        "(new runs scored by this run's adapter); default: the run's own predictions.jsonl")
    args = parser.parse_args()
    run = mlflow.get_run(args.run)
    path = args.predictions or Path(mlflow.artifacts.download_artifacts(run_id=args.run, artifact_path="predictions.jsonl"))
    predictions = [json.loads(line) for line in path.read_text().splitlines()]
    base, params = run.data.params["base"], run.data.params
    view = mlflow.artifacts.load_dict(f"runs:/{args.run}/manifest.json").get("view", "full")
    monitor = {"id": build_sft_monitor_id(f"lora-r{params['rank']}-lr{float(params['lr']):g}-s{params['seed']}", args.run, base, view), "model": base, "view": "actions",
               "config": {"mlflow_run": args.run, "lr": params["lr"], "rank": params["rank"],
                          "seed": params["seed"], "revision": params["revision"], "view": view, "data_sha256": params["data_sha256"]}}
    save_scores(get_engine(), monitor, build_score_rows(predictions, monitor["id"]))
    print(f"{monitor['id']}: {len(predictions)} scores")


if __name__ == "__main__":
    main()
