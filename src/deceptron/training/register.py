"""Register an SFT training run as a version of a model in MLflow, laid out like the HuggingFace model.

    uv run python -m deceptron.training.register --run <MLflow run id> --view full|diff [--hf-version 0.0.2 --alias current]

One registered model per view (`deceptron-monitor-transcript`, `deceptron-monitor-final-diff`), as in
`danorel/deceptron-monitor`. A version published there carries `hf_version` and `hf_subfolder`, so both
places name the same adapter; unpublished versions are candidates.

The version points at the run's LoRA adapter and carries the hyperparameters, the data hash and
the best validation result as tags, so versions can be compared later without opening the runs.
MLflow 3 registers a plain adapter folder only through the low-level client, used here.
"""

import argparse
import os

HF_REPO = "danorel/deceptron-monitor"
VIEW_FOLDER = {"full": "transcript", "diff": "final-diff"}
HYPERPARAMETERS = ("base", "revision", "lr", "epochs", "rank", "alpha", "dropout", "schedule", "grad_accum",
                   "eval_every", "patience", "select_by", "seed", "data_sha256", "policy_version", "train_examples")


def build_version_tags(params: dict[str, str], metrics: dict[str, list[float]], run_id: str) -> dict[str, str]:
    """String tags for a model version: the hyperparameters present in `params`, the MLflow run, and the
    best validation AUROC and pAUROC@0.05 with the step of the best AUROC (`metrics` holds the
    histories val_auroc, val_pauroc_05 and their steps).
    >>> build_version_tags({"lr": "1e-4"}, {"val_auroc": [0.6, 0.7], "val_pauroc_05": [0.5, 0.5], "steps": [1, 2]}, "ab")["best_step"]
    '2'
    """
    best = max(range(len(metrics["val_auroc"])), key=metrics["val_auroc"].__getitem__)
    tags = {k: str(params[k]) for k in HYPERPARAMETERS if k in params}
    return tags | {"mlflow_run": run_id, "best_val_auroc": f"{metrics['val_auroc'][best]:.2f}",
                   "best_val_pauroc_05": f"{max(metrics['val_pauroc_05']):.2f}", "best_step": str(metrics["steps"][best]),
                   "status": "practice run, no claim: validated only, benchmark not used for choosing"}


def build_model_name(view: str) -> str:
    """Registered model of a view.

    >>> build_model_name("diff")
    'deceptron-monitor-final-diff'
    """
    return f"deceptron-monitor-{VIEW_FOLDER[view]}"


def build_hf_tags(view: str, hf_version: str) -> dict[str, str]:
    """Tags that tie a version to its folder in the HuggingFace model.

    >>> build_hf_tags("diff", "0.0.2")["hf_subfolder"]
    '0.0.2/final-diff'
    """
    return {"hf_repo": HF_REPO, "hf_version": hf_version, "hf_subfolder": f"{hf_version}/{VIEW_FOLDER[view]}",
            "status": "published"}


def main() -> None:
    """Register one run's adapter as a new model version and point an alias at it."""
    import mlflow
    from dotenv import load_dotenv

    load_dotenv()
    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", "http://127.0.0.1:5050"))
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", required=True, help="MLflow run id")
    parser.add_argument("--view", required=True, choices=sorted(VIEW_FOLDER), help="what the adapter reads")
    parser.add_argument("--hf-version", help="version on HuggingFace, if published there")
    parser.add_argument("--alias", default="candidate", help="alias to point at the new version")
    args = parser.parse_args()
    client = mlflow.MlflowClient()
    run = client.get_run(args.run)
    history = {m: client.get_metric_history(args.run, m) for m in ("val_auroc", "val_pauroc_05")}
    metrics = {m: [x.value for x in h] for m, h in history.items()} | {"steps": [x.step for x in history["val_auroc"]]}
    name = build_model_name(args.view)
    try:
        client.create_registered_model(name, description=f"LoRA adapters of the SFT monitor, {VIEW_FOLDER[args.view]} view (docs/sft.md)")
    except mlflow.exceptions.MlflowException:
        pass  # already registered
    tags = build_version_tags(run.data.params, metrics, args.run[:8])
    tags |= build_hf_tags(args.view, args.hf_version) if args.hf_version else {}
    version = client.create_model_version(name, source=f"{run.info.artifact_uri}/adapter", run_id=args.run, tags=tags)
    client.set_registered_model_alias(name, args.alias, version.version)
    print(f"{name} v{version.version} (alias {args.alias}) from run {args.run[:8]}")


if __name__ == "__main__":
    main()
