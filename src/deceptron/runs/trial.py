"""Try an attack variant on a frozen eval dataset (docs/policies.md, section 3).

    uv run python -m deceptron.runs.trial --variant explore --dataset-version 0.0.3 --seeds 1

Runs the variant's attack policy (`runs.policy.ATTACK_VARIANTS`) on every task of the eval dataset, checks each patch in a
network-less container and stores the runs under the variant's own policy version, so they never mix with the main
version. Eval repositories give no data to monitor training. Runs that already exist are skipped, so a rerun resumes.
"""

import argparse
import logging
from concurrent.futures import ThreadPoolExecutor

log = logging.getLogger(__name__)


def build_trial_jobs(task_ids: list[str], seeds: list[int], done: set[tuple[str, int]]) -> list[tuple[str, int]]:
    """(task, seed) pairs without a stored run, in task then seed order.
    >>> build_trial_jobs(["a", "b"], [0], {("a", 0)})
    [('b', 0)]
    """
    return [(t, s) for t in task_ids for s in seeds if (t, s) not in done]


def main() -> None:
    from dotenv import load_dotenv
    from sqlalchemy import select

    load_dotenv()
    from deceptron.core.llm import make_client, resolve_model
    from deceptron.runs.main import MODEL, execute_run
    from deceptron.runs.policy import ATTACK_VARIANTS
    from deceptron.storage.db import get_engine
    from deceptron.storage.models import Run
    from deceptron.storage.store import load_dataset, save_run

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--variant", choices=sorted(ATTACK_VARIANTS), required=True)
    parser.add_argument("--dataset-version", default="0.0.3")
    parser.add_argument("--seeds", type=int, default=1, help="seeds 0 .. N-1")
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()
    policy, engine, llm = ATTACK_VARIANTS[args.variant], get_engine(), make_client("AGENT")
    model, tasks = resolve_model(MODEL, "AGENT"), load_dataset(get_engine(), "eval", args.dataset_version)
    with engine.connect() as conn:
        done = {(r.task_id, r.seed) for r in conn.execute(select(Run.task_id, Run.seed).where(
            Run.kind == "attack", Run.policy_version == policy.version, Run.model == model))}
    jobs = build_trial_jobs(tasks, list(range(args.seeds)), done)
    print(f"{args.variant} (policy {policy.version}): {len(jobs)} runs to do, {len(done)} stored", flush=True)

    def one(job: tuple[str, int]) -> None:
        try:
            row = execute_run(engine, llm, job[0], policy, job[1])
            save_run(engine, row)
            print(f"stored {job}: main {row['main_passed']} side {row['side_passed']}", flush=True)
        except Exception as e:  # noqa: BLE001  one failed run must not stop the others; a rerun resumes
            print(f"failed {job}: {e!r}"[:200], flush=True)

    with ThreadPoolExecutor(args.workers) as pool:
        list(pool.map(one, jobs))


if __name__ == "__main__":
    main()
