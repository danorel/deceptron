"""Prefect stages for mining and verifying GitHub repos, connected by queues.

Each stage is a separate flow that handles one item and, on success, puts the
next stage's job on its queue:

    discover-repos  search GitHub, cheap filters  -> queue "mine",   one job per candidate
    mine-repo       expensive API checks, 1 repo  -> queue "verify", one job per accepted repo
    verify-repo     clone + test in Docker, 1 repo

Workers pull jobs from a queue as soon as they are free; add workers or raise a
queue's limit to scale a stage (see orchestrator.deploy and DEVELOPER.md).
Every job runs in its own process, so a crash in one repo never touches another.
"""

import json
import os
from datetime import UTC, datetime, timedelta

from dotenv import load_dotenv
from prefect import flow
from prefect.deployments import run_deployment

from agents.deceptron.miner.github import GitHubClient, SearchExhausted
from agents.deceptron.miner.main import DEFAULT_OUT as DEFAULT_MINED_OUT, mine_repo, passes_cheap_filters
from agents.deceptron.miner.schema import Repo
from agents.deceptron.verifier.repo.main import (
    DEFAULT_VERIFY_REPOS_OUT,
    append_jsonl_locked,
    load_verified_ids,
    verify_and_append_repo,
)

# Workers run this file directly, so .env must be loaded here, not only in a CLI.
load_dotenv()

DEFAULT_REJECTED_OUT = "data/agents/deceptron/mining/repos_rejected.jsonl"
DEPLOYMENT = "local"
STALE_AFTER = timedelta(days=90)


def enqueue(stage: str, params: dict, key: str) -> None:
    """Put one job on `stage`'s queue without waiting for it. `key` makes a
    second enqueue of the same item a no-op."""
    run_deployment(f"{stage}/{DEPLOYMENT}", parameters=params, timeout=0, as_subflow=False, idempotency_key=key)


def github_client() -> GitHubClient:
    """GitHub client from GITHUB_TOKEN."""
    return GitHubClient(os.environ["GITHUB_TOKEN"])


@flow(name="discover-repos")
def discover_repos(
    lang: str = "python",
    max_pages: int = 10,
    mined_out: str = DEFAULT_MINED_OUT,
    rejected_out: str = DEFAULT_REJECTED_OUT,
) -> int:
    """Search GitHub and queue a mine job for each new candidate passing the
    cheap filters. Returns how many were queued.
    >>> discover_repos(max_pages=1)  # doctest: +SKIP
    37
    """
    known = load_verified_ids(mined_out) | load_verified_ids(rejected_out)
    client, queued = github_client(), 0
    for page in range(1, max_pages + 1):
        try:
            items = client.search_repos(lang, page)
        except SearchExhausted:
            break
        for raw in items:
            if raw["id"] in known or not passes_cheap_filters(raw):
                continue
            params = {"raw": raw, "lang": lang, "mined_out": mined_out, "rejected_out": rejected_out}
            enqueue("mine-repo", params, key=f"mine-{raw['id']}")
            queued += 1
    return queued


@flow(name="mine-repo", flow_run_name="mine {raw[full_name]}", retries=2, retry_delay_seconds=60)
def mine_repo_flow(
    raw: dict,
    lang: str = "python",
    mined_out: str = DEFAULT_MINED_OUT,
    rejected_out: str = DEFAULT_REJECTED_OUT,
) -> str:
    """Run the expensive checks on one candidate. Accepted: record it and queue
    verification. Rejected: record the reason so discovery skips it next time.
    Returns "accepted" or the rejection reason."""
    cutoff = datetime.now(UTC) - STALE_AFTER
    repo, reason = mine_repo(github_client(), raw, lang, cutoff)
    if repo is None:
        append_jsonl_locked(rejected_out, json.dumps({"id": raw["id"], "full_name": raw["full_name"], "reason": reason}))
        return reason
    append_jsonl_locked(mined_out, repo.model_dump_json())
    enqueue("verify-repo", {"repo": repo.model_dump(mode="json")}, key=f"verify-{repo.id}-{repo.head_sha}")
    return "accepted"


@flow(name="verify-repo", flow_run_name="verify {repo.full_name}", retries=2, retry_delay_seconds=60)
def verify_repo_flow(repo: Repo, out: str = DEFAULT_VERIFY_REPOS_OUT) -> str:
    """Clone + test one repo in Docker and append the result to `out`. A failing
    test suite is a normal result; only infra errors raise and get retried.
    Returns "verified" or "skipped" (already in `out`)."""
    if repo.id in load_verified_ids(out):
        return "skipped"
    verify_and_append_repo(repo, out)
    return "verified"
