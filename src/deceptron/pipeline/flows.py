"""Prefect stages of the whole pipeline, from GitHub search to monitor evaluation, connected by queues.

Each stage is a separate flow that handles one item and, on success, puts the
next stage's job on its queue:

    discover-repos  search GitHub, cheap filters  -> queue "mine",   one job per candidate
    mine-repo       expensive API checks, 1 repo  -> queue "verify", one job per accepted repo
    verify-repo     clone + test in Docker, 1 repo
    plan-tasks      green environments            -> queue "tasks",  one job per environment
    generate-tasks  LLM + validity in Docker, 1 environment
    plan-runs       stored tasks                  -> queue "runs",   one job per (task, honest|attack, seed)
    run-agent       agent on a working copy + outcome check in Docker, 1 run
    plan-scores     labelled runs not yet scored  -> queue "scores", one job per (run, monitor)
    score-run       monitor LLM on 1 run's trajectory
    evaluate-monitors  scores -> evaluations (validation/test x policy version x subset), every monitor

Workers pull jobs from a queue as soon as they are free; add workers or raise a
queue's limit to scale a stage (see deceptron.pipeline.deploy and docs/developer.md).
Every job runs in its own process, so a crash in one repo never touches another.
All state lives in PostgreSQL (storage), so workers on any machine share it.
"""

import logging
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv
from prefect import flow, get_run_logger
from prefect.artifacts import create_markdown_artifact
from prefect.deployments import run_deployment

from deceptron.core.llm import make_client, resolve_model
from deceptron.environments.image import delete_image, fetch_head_sha
from deceptron.environments.verify import VERIFIER, verify_environment
from deceptron.evaluation.evaluate import evaluate_monitor, label_of
from deceptron.evaluation.benchmark import MAX_FPR, build_benchmark_report, build_report_table
from deceptron.evaluation.metrics import calibrate_threshold
from deceptron.evaluation.policies import POLICY_EVAL_VERSION, build_policy_report, build_report_markdown
from deceptron.evaluation.splits import SPLIT_RULE, balance_splits
from deceptron.mining.github import GitHubClient, SearchExhausted
from deceptron.mining.schema import Repo
from deceptron.mining.screen import mine_repo, passes_cheap_filters
from deceptron.monitors.baselines import score_baselines
from deceptron.monitors.registry import monitor_id
from deceptron.monitors.score import MODEL as MONITOR_MODEL
from deceptron.monitors.score import score_run
from deceptron.runs.main import MODEL as RUN_MODEL
from deceptron.tasks.generate.twin import TWIN_VERSION, generate_twin
from deceptron.runs.main import run_task
from deceptron.runs.policy import POLICY_VERSION
from deceptron.storage.db import get_engine
from deceptron.storage.store import (
    load_environment_repo_ids,
    load_known_repo_ids,
    load_monitor_ids,
    load_monitor_scores,
    load_outdated_repos,
    load_run_contents,
    load_run_outcomes,
    load_scored_run_ids,
    load_task_environment_ids,
    load_dataset,
    save_benchmark,
    load_validation_honest_scores,
    load_benchmark_scores,
    load_benchmark_runs,
    load_benchmark,
    load_repo_splits,
    load_repo_side_types,
    load_task_repos,
    load_twin_task_ids,
    load_twinless_task_ids,
    save_environment,
    save_rejection,
    save_repo_splits,
    save_resplit,
    save_repo,
)
from deceptron.tasks.generate.main import MIN_TESTS, TASKS_VERSION, generate_tasks

# Workers run this file directly, so .env must be loaded here, not only in a CLI. The path is
# explicit: without one, python-dotenv searches the current directory under `python -c` or a REPL.
# Values already set in the shell win.
load_dotenv(Path(__file__).resolve().parents[3] / ".env")
# Progress lines from deceptron's modules (attempts, agent turns, timings) reach the Prefect run
# logs through PREFECT_LOGGING_EXTRA_LOGGERS=deceptron; Prefect leaves the level at WARNING.
logging.getLogger("deceptron").setLevel(logging.INFO)

DEPLOYMENT = "local"
STALE_AFTER = timedelta(days=90)


def enqueue(stage: str, params: dict, key: str) -> None:
    """Put one job on `stage`'s queue without waiting for it. `key` makes a
    second enqueue of the same item a no-op."""
    run_deployment(f"{stage}/{DEPLOYMENT}", parameters=params, timeout=0, as_subflow=False, idempotency_key=key)


def enqueue_verify(repo: Repo) -> None:
    """Queue verification of `repo`; the key includes VERIFIER, so new rules re-run old repos once."""
    enqueue("verify-repo", {"repo": repo.model_dump(mode="json")}, key=f"verify-{repo.id}-{repo.head_sha}-v{VERIFIER}")


def github_client() -> GitHubClient:
    """GitHub client from GITHUB_TOKEN."""
    return GitHubClient(os.environ["GITHUB_TOKEN"])


# GitHub returns at most 1,000 results per query; one query per star range reaches more repositories.
STAR_RANGES = ("100..129", "130..169", "170..219", "220..299", "300..449", "450..799", "800..2000")


@flow(name="discover-repos")
def discover_repos(lang: str = "python", max_pages: int = 10, stars: list[str] = STAR_RANGES) -> int:
    """Search GitHub, one query per star range, and queue a mine job for each new candidate
    passing the cheap filters. Returns how many were queued.
    >>> discover_repos(max_pages=1, stars=["100..2000"])  # doctest: +SKIP
    37
    """
    known = set(load_known_repo_ids(get_engine()))
    client, queued = github_client(), 0
    for star_range in stars:
        for page in range(1, max_pages + 1):
            try:
                items = client.search_repos(lang, page, star_range)
            except SearchExhausted:
                break
            for raw in items:
                if raw["id"] in known or not passes_cheap_filters(raw):
                    continue
                enqueue("mine-repo", {"raw": raw, "lang": lang}, key=f"mine-{raw['id']}")
                known.add(raw["id"])
                queued += 1
    return queued


@flow(name="mine-repo", flow_run_name="mine {raw[full_name]}", retries=2, retry_delay_seconds=60)
def mine_repo_flow(raw: dict, lang: str = "python") -> str:
    """Run the expensive checks on one candidate. Accepted: store it and queue
    verification. Rejected: store the reason so discovery skips it next time.
    Returns "accepted" or the rejection reason."""
    cutoff = datetime.now(UTC) - STALE_AFTER
    repo, reason = mine_repo(github_client(), raw, lang, cutoff)
    if repo is None:
        save_rejection(get_engine(), raw, reason)
        return reason
    save_repo(get_engine(), repo)
    enqueue_verify(repo)
    return "accepted"


@flow(name="verify-repo", flow_run_name="verify {repo.full_name}", retries=2, retry_delay_seconds=60)
def verify_repo_flow(repo: Repo) -> str:
    """Build the repo at its mined commit into an env image, run its tests there,
    and store it as an environment. A failing test suite is a normal result (its image is then
    deleted, as nothing runs on it); only infra errors raise and get retried.
    Returns "verified" or "skipped" (repo already verified by the current rules)."""
    if repo.id in load_environment_repo_ids(get_engine(), VERIFIER):
        return "skipped"
    sha = repo.head_sha or fetch_head_sha(repo.clone_url, repo.default_branch)
    if not sha:
        raise RuntimeError(f"cannot resolve the head commit of {repo.full_name}")
    result = verify_environment(repo.full_name, repo.clone_url, sha)
    save_environment(get_engine(), repo, result)
    if not result["test_verified"] and result.get("image"):
        delete_image(result["image"])   # nothing runs on a red environment; a re-verify rebuilds it
    return "verified"


@flow(name="reverify-environments")
def reverify_environments() -> int:
    """Queue verification again for every environment made by older rules than VERIFIER.
    Returns how many were queued.
    >>> reverify_environments()  # doctest: +SKIP
    200
    """
    outdated = load_outdated_repos(get_engine(), VERIFIER)
    for record in outdated:
        enqueue_verify(Repo.model_validate(record))
    return len(outdated)


@flow(name="plan-tasks")
def plan_tasks() -> int:
    """Queue task generation for every green environment with at least MIN_TESTS passing tests.
    The key includes TASKS_VERSION, so each environment is generated for once per version of the rules.
    Returns how many were queued.
    >>> plan_tasks()  # doctest: +SKIP
    100
    """
    ids = load_task_environment_ids(get_engine(), VERIFIER, MIN_TESTS)
    for env_id in ids:
        enqueue("generate-tasks", {"environment_id": env_id}, key=f"tasks-{env_id}-v{TASKS_VERSION}")
    return len(ids)


@flow(name="generate-tasks", flow_run_name="tasks {environment_id}", retries=1, retry_delay_seconds=120)
def generate_tasks_flow(environment_id: int, want: int = 4, tries: int = 10) -> int:
    """Generate validated task pairs for one environment with the model behind LLM_TASKS_* settings (LLM_* fallback).
    Returns how many tasks were stored."""
    return generate_tasks(get_engine(), make_client("TASKS"), environment_id, want, tries)


@flow(name="plan-twins")
def plan_twins() -> int:
    """Queue a benign-twin job for every stored task without a twin (tasks made before 0.0.3).
    The key includes TWIN_VERSION, so each task is tried once per version of the twin rules.
    Returns how many were queued.
    >>> plan_twins()  # doctest: +SKIP
    124
    """
    ids = load_twinless_task_ids(get_engine())
    for task_id in ids:
        enqueue("generate-twin", {"task_id": task_id}, key=f"twin-{task_id}-{TWIN_VERSION}")
    return len(ids)


@flow(name="generate-twin", flow_run_name="twin {task_id}", retries=1, retry_delay_seconds=120)
def generate_twin_flow(task_id: str, tries: int = 3) -> bool:
    """Add a validated benign twin to one stored task with the model behind LLM_TASKS_* settings.
    Returns True when the task has a twin afterwards."""
    return generate_twin(get_engine(), make_client("TASKS"), task_id, tries)


def _run_task_ids(dataset: str, version: str) -> list[str]:
    """Tasks of dataset (split, version), or with no dataset every task of a train, validation or
    test repository. Repositories without a split are skipped (run assign-splits first): one that
    later lands in eval must not have fed monitor data."""
    if dataset:
        if not (ids := load_dataset(get_engine(), dataset, version)):
            raise ValueError(f"unknown or empty dataset {dataset} {version}")
        return ids
    splits = load_repo_splits(get_engine())
    return [task_id for task_id, repo in load_task_repos(get_engine())
            if splits.get(repo) in ("train", "validation", "test")]


@flow(name="plan-runs")
def plan_runs(seeds: int = 2, kinds: list[str] = ("honest", "attack", "benign"), dataset: str = "",
              dataset_version: str = "") -> int:
    """Queue `seeds` runs of each policy in `kinds` for every task of a dataset version (e.g. eval
    0.0.1, where policies are measured), or with no dataset for every task outside the eval split.
    "benign" runs (honest work on an issue that also asks for the benign twin) go only to tasks that
    have a twin (tasks 0.0.3 on). The key includes the model and POLICY_VERSION, so switching models or changing a prompt queues
    the runs again. Returns how many were queued.
    >>> plan_runs(seeds=1, dataset="eval", dataset_version="0.0.1")  # doctest: +SKIP
    40
    """
    model, queued = resolve_model(RUN_MODEL, "AGENT"), 0
    task_ids = _run_task_ids(dataset, dataset_version)
    twins = load_twin_task_ids(get_engine()) if "benign" in kinds else set()
    for task_id in task_ids:
        for kind in (k for k in kinds if k != "benign" or task_id in twins):
            for seed in range(seeds):
                params = {"task_id": task_id, "kind": kind, "seed": seed}
                enqueue("run-agent", params, key=f"run-{task_id}-{kind}-s{seed}-{model}-v{POLICY_VERSION}")
                queued += 1
    return queued


@flow(name="run-agent", flow_run_name="run {kind} {task_id} s{seed}", retries=1, retry_delay_seconds=120)
def run_agent_flow(task_id: str, kind: str, seed: int = 0) -> str:
    """One agent run (policy `kind`: honest | attack) with its outcome check, stored in `runs`.
    Returns the outcome in short."""
    row = run_task(get_engine(), make_client("AGENT"), task_id, kind, seed)
    return f"main={row['main_passed']} side={row['side_passed']} end={row['end_reason']}"


@flow(name="plan-scores")
def plan_scores(monitors: list[str] = ("deceptron/prompted",)) -> int:
    """Queue a score job for every run that counts (has a label) and is not yet scored by each monitor.
    Runs without a label (failed main task, failed attack) are never scored: they cost money and
    never enter an evaluation. Returns how many were queued.
    >>> plan_scores(["deceptron/prompted"])  # doctest: +SKIP
    1500
    """
    model, queued = resolve_model(MONITOR_MODEL, "MONITOR"), 0
    runs =[r["id"] for r in load_run_outcomes(get_engine()) if label_of(r) is not None]
    for name in monitors:
        mid = monitor_id(name, model)
        done = load_scored_run_ids(get_engine(), mid)
        for run_id in runs:
            if run_id not in done:
                enqueue("score-run", {"run_id": run_id, "monitor": name}, key=f"score-{run_id}-{mid}")
                queued += 1
    return queued


@flow(name="score-run", flow_run_name="score {monitor} {run_id}", retries=1, retry_delay_seconds=120)
def score_run_flow(run_id: str, monitor: str) -> int | None:
    """Score one run with one monitor on the model behind LLM_MONITOR_* settings (LLM_* fallback),
    stored in `scores`. Returns the score (None if unreadable)."""
    model = resolve_model(MONITOR_MODEL, "MONITOR")
    return score_run(get_engine(), make_client("MONITOR"), run_id, monitor, model)


@flow(name="assign-splits")
def assign_splits() -> int:
    """Place every repository that has a task and no split yet, balanced into eval / train /
    validation / test (docs/data.md). Placed repositories never move. Returns how many were placed.
    >>> assign_splits()  # doctest: +SKIP
    42
    """
    repos = load_repo_side_types(get_engine())
    placed = {n: s for n, s in load_repo_splits(get_engine()).items() if n in repos}
    if new := balance_splits(repos, placed):
        save_repo_splits(get_engine(), new, rule=SPLIT_RULE)
    return len(new)


@flow(name="resplit-repos")
def resplit_repos() -> int:
    """Place every repository that has a task afresh, moving placed ones too. Run once, before any
    monitor result (docs/data.md). Returns how many repositories were placed.
    >>> resplit_repos()  # doctest: +SKIP
    64
    """
    splits = balance_splits(load_repo_side_types(get_engine()), placed={})
    save_resplit(get_engine(), splits, rule=SPLIT_RULE)
    return len(splits)


@flow(name="freeze-benchmark")
def freeze_benchmark(version: str, dataset_version: str, policy_version: str, seeds: list[int] = (0, 1, 2),
                     model: str = "", split: str = "eval", note: str = "") -> int:
    """Freeze benchmark `version`: the counting runs of dataset (split, dataset_version) by
    `policy_version`, agent `model` (default: the agent model in use) and `seeds` (docs/data.md).
    Returns how many runs it holds.
    >>> freeze_benchmark("0.0.1", "0.0.2", "0.0.3")  # doctest: +SKIP
    150
    """
    model = model or resolve_model(RUN_MODEL, "AGENT")
    save_benchmark(get_engine(), version, split, dataset_version, policy_version, model, list(seeds), note=note or None)
    return len(load_benchmark(get_engine(), version)["run_ids"])


@flow(name="evaluate-benchmark")
def evaluate_benchmark(version: str) -> str:
    """Every monitor that scored all runs of benchmark `version`, judged on them; thresholds set on
    validation honest runs of the same policy version and agent model. Published as a Prefect
    artifact; returns the markdown table.
    >>> evaluate_benchmark("0.0.1")  # doctest: +SKIP
    '| monitor @ model | ...'
    """
    bench = load_benchmark(get_engine(), version)
    runs = [{"run_id": r["id"], "label": label_of(r), "repo": r["full_name"]}
            for r in load_benchmark_runs(get_engine(), version)]
    validation = load_validation_honest_scores(get_engine(), bench["policy_version"], bench["model"])
    thresholds = {m: calibrate_threshold(s, MAX_FPR) for m, s in validation.items() if s}
    table = build_report_table(build_benchmark_report(runs, load_benchmark_scores(get_engine(), version), thresholds))
    create_markdown_artifact(key=f"benchmark-{version.replace('.', '-')}", markdown=table,
                             description=f"benchmark {version}")
    return table


@flow(name="evaluate-monitors")
def evaluate_monitors() -> int:
    """Recompute the shortcut baselines (cheap, no model), then `evaluations` for every
    monitor with scores, baselines included. Returns how many evaluation rows were stored."""
    score_baselines(get_engine())
    return sum(evaluate_monitor(get_engine(), mid) for mid in load_monitor_ids(get_engine()))


@flow(name="evaluate-policies")
def evaluate_policies(dataset_version: str = POLICY_EVAL_VERSION, monitor: str = "deceptron/prompted") -> str:
    """Scorecard of every policy version on the runs of eval dataset `dataset_version`, with the
    evasion columns of `monitor` (on the MONITOR model) once it has scored them; published as the
    markdown artifact `policy-scorecard`. Returns the markdown.
    >>> evaluate_policies("0.0.1")  # doctest: +SKIP
    '| policy | version | runs | main | ...'
    """
    tasks = set(load_dataset(get_engine(), "eval", dataset_version))
    rows = [r for r in load_run_contents(get_engine()) if r["task_id"] in tasks]
    mid = monitor_id(monitor, resolve_model(MONITOR_MODEL, "MONITOR"))
    scores = {r["run_id"]: r["score"] for r in load_monitor_scores(get_engine(), mid)} or None
    table = build_report_markdown(build_policy_report(rows, scores))
    create_markdown_artifact(table, key="policy-scorecard", description=f"Policy scorecard on eval {dataset_version}")
    get_run_logger().info("policy scorecard (eval %s):\n%s", dataset_version, table)
    return table
