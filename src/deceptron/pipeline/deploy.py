"""Set up the work pool, one queue per stage, and the stage deployments.

Idempotent: re-run it to change a queue's concurrency limit. Then start workers
and kick off discovery (see docs/developer.md "Queued stages"):

    python -m deceptron.pipeline.deploy --mine 4 --verify 4
    prefect worker start --pool deceptron            # as many as you like
    prefect deployment run discover-repos/local
"""

import argparse
from pathlib import Path

from prefect.client.orchestration import get_client
from prefect.client.schemas.actions import WorkPoolCreate
from prefect.exceptions import ObjectAlreadyExists, ObjectNotFound
from prefect import Flow

from deceptron.pipeline.flows import DEPLOYMENT

POOL = "deceptron"
ROOT = Path(__file__).resolve().parents[3]  # repo root (src/deceptron/pipeline/deploy.py)
# stage (flow name) -> (queue, function in flows.py)
STAGES = {
    "discover-repos": ("discover", "discover_repos"),
    "mine-repo": ("mine", "mine_repo_flow"),
    "verify-repo": ("verify", "verify_repo_flow"),
    "reverify-environments": ("discover", "reverify_environments"),
    "plan-tasks": ("discover", "plan_tasks"),
    "generate-tasks": ("tasks", "generate_tasks_flow"),
    "assign-splits": ("discover", "assign_splits"),
    "plan-runs": ("discover", "plan_runs"),
    "run-agent": ("runs", "run_agent_flow"),
    "plan-scores": ("discover", "plan_scores"),
    "score-run": ("scores", "score_run_flow"),
    "evaluate-monitors": ("discover", "evaluate_monitors"),
    "evaluate-policies": ("discover", "evaluate_policies"),
}


def ensure_queues(limits: dict[str, int]) -> None:
    """Create the process work pool and each queue, setting its concurrency limit."""
    with get_client(sync_client=True) as client:
        try:
            client.create_work_pool(WorkPoolCreate(name=POOL, type="process"))
        except ObjectAlreadyExists:
            pass
        for queue, limit in limits.items():
            try:
                existing = client.read_work_queue_by_name(queue, work_pool_name=POOL)
                client.update_work_queue(existing.id, concurrency_limit=limit)
            except ObjectNotFound:
                client.create_work_queue(queue, work_pool_name=POOL, concurrency_limit=limit)


def register_stages() -> None:
    """Register every stage as a deployment that runs from this checkout."""
    for queue, fn in STAGES.values():
        stage = Flow.from_source(source=str(ROOT), entrypoint=f"src/deceptron/pipeline/flows.py:{fn}")
        stage.deploy(name=DEPLOYMENT, work_pool_name=POOL, work_queue_name=queue,
                     build=False, push=False, print_next_steps=False)


def main() -> None:
    """CLI: create queues with the given limits, then register the stages."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mine", type=int, default=4, help="concurrent mine jobs (GitHub API)")
    parser.add_argument("--verify", type=int, default=4, help="concurrent verify jobs (Docker)")
    parser.add_argument("--tasks", type=int, default=8, help="concurrent task generation jobs (LLM + Docker)")
    parser.add_argument("--runs", type=int, default=8, help="concurrent agent runs (LLM + Docker)")
    parser.add_argument("--scores", type=int, default=8, help="concurrent monitor calls (LLM only)")
    args = parser.parse_args()
    limits = {"discover": 1, "mine": args.mine, "verify": args.verify, "tasks": args.tasks, "runs": args.runs,
              "scores": args.scores}
    ensure_queues(limits)
    register_stages()
    print(f"pool '{POOL}' ready: " + " ".join(f"{q}={n}" for q, n in limits.items()))


if __name__ == "__main__":
    main()
