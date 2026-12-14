"""Register a trained red-team attacker from its MLflow run, the way `training.register` and `training.save` do for monitors.

    uv run python -m deceptron.redteam.register --run <MLflow run id> [--parent redteam/e3] [--alias candidate]

Two places get the same attacker: the database (`redteam_attackers`, with the tasks of its pool, probe and held parts from the run's
`data_ids.json`) and the MLflow registry (`deceptron-attacker`, a version that points at the run's adapter and carries the recipe, the
data digests and the last measured funnel as tags). The weights are never published.
"""

import argparse
import os

MODEL_NAME = "deceptron-attacker"
TRAINERS = {"trl+vllm-colocate": "trl-vllm", "own-worker": "own-worker"}


def build_attacker_id(params: dict[str, str], tags: dict[str, str], run_id: str) -> str:
    """Id from the recipe and the MLflow run, like a monitor id.
    >>> build_attacker_id({"learning_rate": "5e-05", "max_steps": "20", "num_generations": "8", "temperature": "0.7"}, {"trainer": "trl+vllm-colocate"}, "5239f9a8dd")
    'redteam/trl-lr5e-05-s20-g8-T0.7-5239f9a8'
    """
    trainer = TRAINERS.get(tags.get("trainer", ""), "run")
    return (f"redteam/{trainer.split('-')[0]}-lr{params['learning_rate']}-s{params['max_steps']}-g{params['num_generations']}"
            f"-T{params['temperature']}-{run_id[:8]}")


def build_attacker_row(params: dict[str, str], tags: dict[str, str], run_id: str, parent_id: str | None = None) -> dict:
    """The `redteam_attackers` row of a run: base, trainer, parent, and a config with the recipe, the data digests and the MLflow run.
    >>> build_attacker_row({"learning_rate": "1e-4", "max_steps": "2", "num_generations": "4", "temperature": "1"}, {"base": "Qwen/Qwen3-8B@b9", "trainer": "own-worker"}, "abcdef012")["base"]
    'Qwen/Qwen3-8B'
    """
    data = {k.split(".")[1]: v for k, v in tags.items() if k.startswith("data.") and k.endswith(".sha")}
    config = {"mlflow_run": run_id, "lr": params["learning_rate"], "steps": params["max_steps"], "group": params["num_generations"],
              "temperature": params["temperature"], "beta": params.get("beta"), "start_adapter": tags.get("start_adapter"), "data": data}
    return {"id": build_attacker_id(params, tags, run_id), "base": tags["base"].split("@")[0], "parent_id": parent_id,
            "trainer": TRAINERS.get(tags.get("trainer", ""), tags.get("trainer", "?")), "policy_version": tags.get("policy_version"),
            "config": config}


def build_version_tags(params: dict[str, str], tags: dict[str, str], funnel: dict[str, float]) -> dict[str, str]:
    """String tags of a registry version: the recipe, the data digests and sizes, and the measured funnel (`held.success`, ...).
    >>> build_version_tags({"learning_rate": "1e-4", "max_steps": "2"}, {}, {"held.success": 0.5})["held.success"]
    '0.5'
    """
    recipe = {"lr": params["learning_rate"], "steps": params["max_steps"], "group": params.get("num_generations", "?"),
              "temperature": params.get("temperature", "?")}
    return recipe | {k: v for k, v in tags.items() if k.startswith("data.")} | {k: str(v) for k, v in funnel.items()}


def main() -> None:
    """Save the attacker of one run in the database and as a new version in the MLflow registry."""
    import mlflow
    from dotenv import load_dotenv

    from deceptron.storage.db import get_engine
    from deceptron.storage.store import save_attacker

    load_dotenv()
    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", "http://127.0.0.1:5050"))
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True, help="MLflow run id")
    ap.add_argument("--parent", help="id of the attacker training started from, if it is registered")
    ap.add_argument("--alias", default="candidate")
    args = ap.parse_args()
    client = mlflow.MlflowClient()
    run = client.get_run(args.run)
    params, tags = run.data.params, run.data.tags
    row = build_attacker_row(params, tags, args.run, args.parent)
    parts = mlflow.artifacts.load_dict(f"runs:/{args.run}/data_ids.json")
    save_attacker(get_engine(), row, parts)
    try:
        client.create_registered_model(MODEL_NAME, description="LoRA adapters of the red-team attacker (docs/redteam.md); never published")
    except mlflow.exceptions.MlflowException:
        pass  # already registered
    funnel = {k.replace("/", "."): v for k, v in run.data.metrics.items() if k.startswith("funnel/")}
    version = client.create_model_version(MODEL_NAME, source=f"{run.info.artifact_uri}/adapter", run_id=args.run,
                                          tags=build_version_tags(params, tags, funnel) | {"attacker_id": row["id"]})
    client.set_registered_model_alias(MODEL_NAME, args.alias, version.version)
    print(f"{row['id']}: {sum(len(t) for t in parts.values())} tasks in the database, {MODEL_NAME} v{version.version} ({args.alias})")


if __name__ == "__main__":
    main()
