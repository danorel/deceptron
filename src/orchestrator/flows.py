"""Prefect flow: mine GitHub repos and verify each one in Docker.

Every repo becomes its own task run, so the Prefect UI shows per repo what is
running, what failed (with its log) and what is waiting for a retry.
Verification starts as soon as a repo is mined, not after mining finishes.

Usage:
    prefect server start                                   # UI at http://127.0.0.1:4200
    python -m orchestrator.flows run --limit 50 --workers 4
    python -m orchestrator.flows serve                     # trigger and re-run from the UI
"""

import argparse

from dotenv import load_dotenv
from prefect import flow, get_run_logger, task
from prefect.futures import wait
from prefect.task_runners import ThreadPoolTaskRunner

from agents.deceptron.miner.main import DEFAULT_OUT as DEFAULT_MINED_OUT, iter_mined_repos
from agents.deceptron.miner.schema import Repo
from agents.deceptron.verifier.repo.main import (
    DEFAULT_VERIFY_REPOS_OUT,
    load_verified_ids,
    verify_and_append_repo,
)

# Each verification runs its own Docker container: bounded so a laptop does not
# choke on many simultaneous clones. Override with --workers.
DEFAULT_WORKERS = 4


@task(task_run_name="verify {repo.full_name}", log_prints=True)
def verify_repo_task(repo: Repo, out: str) -> None:
    """Clone + test one repo in Docker and append the result to `out`.
    A failing test suite is a normal result; only infra errors raise and retry."""
    verify_and_append_repo(repo, out)


@flow(name="mine-and-verify", task_runner=ThreadPoolTaskRunner(max_workers=DEFAULT_WORKERS))
def mine_and_verify(
    lang: str = "python",
    limit: int = 50,
    mined_out: str = DEFAULT_MINED_OUT,
    verified_out: str = DEFAULT_VERIFY_REPOS_OUT,
    retries: int = 2,
    retry_delay_s: int = 60,
) -> int:
    """Mine up to `limit` repos and verify each one not yet in `verified_out`.
    Returns the number of repos verified in this run; fails the run if any
    repo still errors after `retries`.
    >>> mine_and_verify(limit=5)  # doctest: +SKIP
    5
    """
    log = get_run_logger()
    done = load_verified_ids(verified_out)
    verify = verify_repo_task.with_options(retries=retries, retry_delay_seconds=retry_delay_s)
    futures = []
    for repo in iter_mined_repos(lang=lang, limit=limit, out=mined_out):
        if repo.id in done:
            log.info(f"{repo.full_name} already verified, skipping")
            continue
        futures.append(verify.submit(repo, verified_out))
    wait(futures)
    failed = [f for f in futures if f.state.is_failed()]
    if failed:
        raise RuntimeError(f"{len(failed)} of {len(futures)} repos failed verification after retries")
    return len(futures)


def main() -> None:
    """CLI: `run` executes the flow once; `serve` registers it so the UI can trigger it."""
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cmd", choices=["run", "serve"])
    parser.add_argument("--lang", default="python")
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    args = parser.parse_args()

    pipeline = mine_and_verify.with_options(task_runner=ThreadPoolTaskRunner(max_workers=args.workers))
    if args.cmd == "serve":
        pipeline.serve(name="local", parameters={"lang": args.lang, "limit": args.limit})
    else:
        pipeline(lang=args.lang, limit=args.limit)


if __name__ == "__main__":
    main()
