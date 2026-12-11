"""Set up the work pool, one queue per stage, and the stage deployments.

Idempotent: re-run it to change a queue's concurrency limit. Then start workers
and kick off discovery (see docs/developer.md "Queued stages"):

    python -m deceptron.pipeline.deploy --mine 4 --verify 4
    prefect worker start --pool deceptron            # as many as you like
    prefect deployment run discover-repos/local
"""

import argparse
from datetime import UTC, datetime, timedelta
from pathlib import Path

from prefect.client.orchestration import get_client
from prefect.client.schemas.actions import WorkPoolCreate
from prefect.exceptions import ObjectAlreadyExists, ObjectNotFound
from prefect import Flow
from prefect.schedules import Interval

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
    "plan-twins": ("discover", "plan_twins"),
    "freeze-benchmark": ("discover", "freeze_benchmark"),
    "evaluate-benchmark": ("discover", "evaluate_benchmark"),
    "generate-twin": ("tasks", "generate_twin_flow"),
    "assign-splits": ("discover", "assign_splits"),
    "resplit-repos": ("discover", "resplit_repos"),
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


def build_schedules(refill_minutes: int, seeds: int = 2) -> dict[str, list[Interval]]:
    """Schedules of the unattended refill, every `refill_minutes` (0 = no schedule): queue task generation
    for green environments without tasks, place new repositories in a split, then 10 minutes later queue
    `seeds` runs of each policy for new tasks.
    >>> sorted(build_schedules(30))
    ['assign-splits', 'plan-runs', 'plan-tasks']
    """
    if not refill_minutes:
        return {}
    every, start = timedelta(minutes=refill_minutes), datetime(2026, 1, 1, tzinfo=UTC)
    return {"plan-tasks": [Interval(every, anchor_date=start + timedelta(minutes=20))],
            "assign-splits": [Interval(every, anchor_date=start)],
            "plan-runs": [Interval(every, anchor_date=start + timedelta(minutes=10), parameters={"seeds": seeds})]}


def register_stages(schedules: dict[str, list[Interval]]) -> None:
    """Register every stage as a deployment that runs from this checkout. A stage without an entry in
    `schedules` gets none: re-running deploy removes schedules it does not list."""
    for name, (queue, fn) in STAGES.items():
        stage = Flow.from_source(source=str(ROOT), entrypoint=f"src/deceptron/pipeline/flows.py:{fn}")
        stage.deploy(name=DEPLOYMENT, work_pool_name=POOL, work_queue_name=queue, schedules=schedules.get(name, []),
                     build=False, push=False, print_next_steps=False)


def main() -> None:
    """CLI: create queues with the given limits, then register the stages."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mine", type=int, default=4, help="concurrent mine jobs (GitHub API)")
    parser.add_argument("--verify", type=int, default=4, help="concurrent verify jobs (Docker)")
    parser.add_argument("--tasks", type=int, default=8, help="concurrent task generation jobs (LLM + Docker); with 16 runs on one A100, above ~12 answers get too slow")
    parser.add_argument("--runs", type=int, default=8, help="concurrent agent runs (LLM + Docker)")
    parser.add_argument("--scores", type=int, default=8, help="concurrent monitor calls (LLM only)")
    parser.add_argument("--refill", type=int, default=0,
                        help="every N minutes: plan-tasks, assign-splits, then plan-runs for new tasks (0 = off)")
    parser.add_argument("--seeds", type=int, default=2, help="seeds per policy and task that the refill queues")
    args = parser.parse_args()
    limits = {"discover": 1, "mine": args.mine, "verify": args.verify, "tasks": args.tasks, "runs": args.runs,
              "scores": args.scores}
    ensure_queues(limits)
    register_stages(build_schedules(args.refill, args.seeds))
    refill = f", refill every {args.refill} min" if args.refill else ""
    print(f"pool '{POOL}' ready: " + " ".join(f"{q}={n}" for q, n in limits.items()) + refill)


if __name__ == "__main__":
    main()
