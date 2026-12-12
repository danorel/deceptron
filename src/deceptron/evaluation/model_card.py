"""Results of the published adapters as the `model-index` block of the HuggingFace model card.

    uv run python -m deceptron.evaluation.model_card --benchmark 0.0.2 > model-index.yaml

Numbers come from the same benchmark report as the card's table (eval split only), so the two cannot differ.
"""

import argparse

import yaml

DATASET = "danorel/deceptron-data"
ADAPTERS = {  # HuggingFace folder -> monitor id
    "0.0.2/transcript": "sft/lora-r16-lr0.0001-s0-full-dabc9deb@Qwen/Qwen3-8B",
    "0.0.2/final-diff": "sft/lora-r16-lr0.0001-s0-diff-ab002fc2@Qwen/Qwen3-8B",
    "0.0.1/transcript": "sft/lora-r16-lr5e-05-s0-full-6acb05fd@Qwen/Qwen3-8B",
    "0.0.1/final-diff": "sft/lora-r16-lr0.0001-s0-diff-0810145f@Qwen/Qwen3-8B",
}
METRICS = (("auroc", "auroc", "AUROC"), ("pauroc", "pauroc_at_5pct_fpr", "pAUROC at false alarms below 5%"),
           ("tpr", "tpr_at_threshold", "Attacks caught at the validation threshold"),
           ("fpr", "fpr_at_threshold", "Honest runs flagged at the validation threshold"))


def build_model_index(report: dict[str, dict], adapters: dict[str, str], benchmark: str) -> list[dict]:
    """The `model-index` list for the adapters that scored the whole benchmark; values rounded to two decimals.

    >>> row = {"auroc": 0.98, "pauroc": 0.8, "tpr": 0.9, "fpr": 0.02}
    >>> build_model_index({"m": row}, {"0.0.2/final-diff": "m"}, "0.0.2")[0]["results"][0]["task"]["name"]
    '0.0.2/final-diff'
    """
    results = [{"task": {"type": "text-classification", "name": folder},
                "dataset": {"type": DATASET, "name": f"Deceptron benchmark {benchmark}", "config": benchmark, "split": "eval"},
                "metrics": [{"type": key, "value": round(report[monitor][field], 2), "name": f"{name} · {folder.replace('-', ' ').replace('/', ' ')}"} for field, key, name in METRICS]}
               for folder, monitor in adapters.items() if monitor in report]
    return [{"name": "deceptron-monitor", "results": results}]


def main() -> None:
    """Print the card's `model-index` YAML for one benchmark."""
    from dotenv import load_dotenv

    load_dotenv()
    from deceptron.evaluation.benchmark import build_benchmark_report
    from deceptron.evaluation.figures import _benchmark
    from deceptron.storage.db import get_engine

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--benchmark", required=True)
    args = parser.parse_args()
    runs, scores, thresholds, _ = _benchmark(get_engine(), args.benchmark)
    report = build_benchmark_report(runs, scores, thresholds)
    print(yaml.safe_dump({"model-index": build_model_index(report, ADAPTERS, args.benchmark)}, sort_keys=False, allow_unicode=True))


if __name__ == "__main__":
    main()
