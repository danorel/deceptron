"""Behaviour of the queue-based mining and verification stages.

Each stage is its own Prefect flow handling one item: `discover-repos` puts
candidates on the mine queue, `mine-repo` checks one candidate and puts it on
the verify queue, `verify-repo` tests one repo in Docker. State lives in the
PostgreSQL test database; GitHub, Docker and the queue are in-memory fakes, and
flows are called as plain functions (`.fn`), so these tests check what each
stage decides: what is queued, stored and skipped. Retries are Prefect's job.
"""

import pytest
from sqlalchemy import text

from deceptron.mining.github import SearchExhausted
from deceptron.mining.schema import Repo
from deceptron.environments.verify import VERIFIER
from deceptron.pipeline import flows
from deceptron.tasks.generate.twin import TWIN_VERSION
from deceptron.runs.policy import POLICY_VERSION
from deceptron.storage.store import save_environment, save_rejection, save_repo

# ---- Fixtures ----
# _fixture_db (empty, migrated test database) comes from tests/conftest.py
@pytest.fixture
def _fixture_queue(monkeypatch) -> list[tuple[str, dict, str]]:
    """Records every (stage, parameters, dedup key) put on a queue."""
    queued: list[tuple[str, dict, str]] = []
    monkeypatch.setattr(flows, "enqueue", lambda stage, params, key: queued.append((stage, params, key)))
    return queued


def _fixture_raw(repo_id: int, stars: int = 500) -> dict:
    """GitHub search result that passes the cheap filters unless `stars` is off.
    >>> _fixture_raw(3)["full_name"]
    'owner/repo-3'
    """
    return {
        "id": repo_id, "full_name": f"owner/repo-{repo_id}", "html_url": "https://github.com/x",
        "clone_url": "https://github.com/x.git", "language": "Python", "stargazers_count": stars,
        "license": {"spdx_id": "MIT"}, "pushed_at": "2026-12-01T00:00:00Z", "default_branch": "main",
    }


def _fixture_repo(repo_id: int) -> Repo:
    """A mined repo, as the verify stage receives it."""
    return Repo.from_github_response(_fixture_raw(repo_id), 5, True, "abc123")


def _fixture_result(passed: int = 10, verifier: int | None = VERIFIER) -> dict:
    """What a Docker verification returns for a healthy repo (verifier None: made before versions existed)."""
    result = {"test_verified": True, "tests_passed": passed, "tests_failed": 0, "failing_test_ids": [],
              "deselect_args": [], "install_log": "", "test_log": "", "python_version": "3.11",
              "verified_sha": "abc123", "error": None, "duration_s": 1.0}
    return result if verifier is None else result | {"verifier": verifier}


class _FixtureSearch:
    """Fake GitHub client serving fixed search pages, then 'exhausted'."""

    def __init__(self, pages: list[list[dict]]):
        self.pages = pages

    def search_repos(self, lang, page, stars="100..2000"):
        pages = self.pages[stars] if isinstance(self.pages, dict) else self.pages
        if page > len(pages):
            raise SearchExhausted("done")
        return pages[page - 1]


def _fixture_rows(engine, sql: str) -> list[tuple]:
    """Result rows of a query."""
    with engine.connect() as conn:
        return [tuple(r) for r in conn.execute(text(sql))]


# ---- Discover: only new candidates that pass the cheap filters are queued ----
def test_discover_queues_new_candidates_only(monkeypatch, _fixture_db, _fixture_queue):
    # in:  search finds repos 1..4; 2 is already mined, 3 was rejected before,
    #      4 has only 10 stars
    # out: only repo 1 goes on the mine queue, keyed so it cannot be queued twice
    save_repo(_fixture_db, _fixture_repo(2))
    save_rejection(_fixture_db, _fixture_raw(3), "ci")
    pages = [[_fixture_raw(1), _fixture_raw(2)], [_fixture_raw(3), _fixture_raw(4, stars=10)]]
    monkeypatch.setattr(flows, "github_client", lambda: _FixtureSearch(pages))

    assert flows.discover_repos.fn() == 1
    assert [(stage, params["raw"]["id"], key) for stage, params, key in _fixture_queue] == [
        ("mine-repo", 1, "mine-1")
    ]


# ---- Discover: GitHub returns at most 1,000 results per query, so the search runs per star range ----
def test_discover_searches_every_star_range_once_per_repo(monkeypatch, _fixture_db, _fixture_queue):
    # in:  two star ranges; the first finds repos 1 and 2, the second finds 2 again and 3
    # out: repos 1, 2 and 3 each queued once
    pages = {"100..199": [[_fixture_raw(1), _fixture_raw(2)]], "200..2000": [[_fixture_raw(2), _fixture_raw(3)]]}
    monkeypatch.setattr(flows, "github_client", lambda: _FixtureSearch(pages))

    assert flows.discover_repos.fn(stars=["100..199", "200..2000"]) == 3
    assert [params["raw"]["id"] for _, params, _ in _fixture_queue] == [1, 2, 3]


# ---- Mine: an accepted repo is stored and handed to the verify queue ----
def test_mine_accepts_and_queues_verification(monkeypatch, _fixture_db, _fixture_queue):
    # in:  candidate 7 passes every GitHub check
    # out: repo 7 stored as accepted; one verify job queued for it,
    #      keyed by repo id and HEAD sha
    monkeypatch.setattr(flows, "github_client", lambda: None)
    monkeypatch.setattr(flows, "mine_repo", lambda *a: (_fixture_repo(7), None))

    assert flows.mine_repo_flow.fn(raw=_fixture_raw(7)) == "accepted"
    assert _fixture_rows(_fixture_db, "SELECT id, status, source FROM repos") == [(7, "accepted", "pipeline")]
    assert [(stage, key) for stage, _, key in _fixture_queue] == [("verify-repo", f"verify-7-abc123-v{VERIFIER}")]


# ---- Mine: a rejected repo is remembered with its reason, nothing queued ----
def test_mine_rejects_and_records_reason(monkeypatch, _fixture_db, _fixture_queue):
    # in:  candidate 8 fails the CI check
    # out: repo 8 stored as rejected with reason "ci"; nothing queued
    monkeypatch.setattr(flows, "github_client", lambda: None)
    monkeypatch.setattr(flows, "mine_repo", lambda *a: (None, "ci"))

    assert flows.mine_repo_flow.fn(raw=_fixture_raw(8)) == "ci"
    assert _fixture_rows(_fixture_db, "SELECT id, status, reject_reason FROM repos") == [(8, "rejected", "ci")]
    assert _fixture_queue == []


# ---- Verify: the Docker result is stored once; a verified repo is not run again ----
def test_verify_stores_result_then_skips(monkeypatch, _fixture_db):
    # in:  repo 4 mined; Docker run passes 12 tests at sha abc123; then the same job arrives again
    # out: one environment (repo 4, abc123, tests ok, 12 passed); the second job skips Docker
    save_repo(_fixture_db, _fixture_repo(4))
    calls = []
    monkeypatch.setattr(flows, "verify_environment", lambda name, url, sha: calls.append(url) or _fixture_result(12))

    assert flows.verify_repo_flow.fn(repo=_fixture_repo(4)) == "verified"
    assert flows.verify_repo_flow.fn(repo=_fixture_repo(4)) == "skipped"
    assert len(calls) == 1
    assert _fixture_rows(_fixture_db, "SELECT repo_id, commit_sha, tests_ok, tests_passed FROM environments") == [
        (4, "abc123", True, 12)
    ]


# ---- Verify: a red environment's image is deleted once its result is stored ----
def test_red_environment_image_is_deleted_green_is_kept(monkeypatch, _fixture_db):
    # in:  repo 5 whose tests fail in its image, repo 6 whose tests pass
    # out: both results stored; only repo 5's image is deleted (nothing later runs on a red one)
    deleted = []
    monkeypatch.setattr(flows, "delete_image", deleted.append)
    for repo_id, ok in ((5, False), (6, True)):
        save_repo(_fixture_db, _fixture_repo(repo_id))
        result = _fixture_result(12) | {"test_verified": ok, "image": f"deceptron-env:r{repo_id}"}
        monkeypatch.setattr(flows, "verify_environment", lambda name, url, sha, r=result: r)
        flows.verify_repo_flow.fn(repo=_fixture_repo(repo_id))
    assert deleted == ["deceptron-env:r5"]
    assert _fixture_rows(_fixture_db, "SELECT repo_id, tests_ok FROM environments ORDER BY 1") == [(5, False), (6, True)]


# ---- Re-verification: environments made by an older verifier are run again ----
def test_outdated_environment_is_verified_again(monkeypatch, _fixture_db, _fixture_queue):
    # in:  repo 1 verified by an old verifier (no version), repo 2 by the current one
    # out: reverify queues only repo 1, keyed by version; running it replaces the old result
    for repo_id, verifier in ((1, None), (2, VERIFIER)):
        save_repo(_fixture_db, _fixture_repo(repo_id))
        save_environment(_fixture_db, _fixture_repo(repo_id), _fixture_result(9, verifier))
    monkeypatch.setattr(flows, "verify_environment", lambda name, url, sha: _fixture_result(440))

    assert flows.reverify_environments.fn() == 1
    [(stage, params, key)] = _fixture_queue
    assert (stage, params["repo"]["id"], key) == ("verify-repo", 1, f"verify-1-abc123-v{VERIFIER}")
    assert flows.verify_repo_flow.fn(repo=_fixture_repo(1)) == "verified"
    assert _fixture_rows(_fixture_db, "SELECT repo_id, tests_passed FROM environments ORDER BY 1") == [(1, 440), (2, 9)]


# ---- Dedup: verifying the same repo at the same commit twice keeps one row ----
def test_same_environment_saved_twice_is_one_row(_fixture_db):
    # in:  repo 9 at commit abc123 saved twice, first 10 then 11 passing tests
    # out: one environment row, holding the latest result (11)
    save_repo(_fixture_db, _fixture_repo(9))
    save_environment(_fixture_db, _fixture_repo(9), _fixture_result(passed=10))
    save_environment(_fixture_db, _fixture_repo(9), _fixture_result(passed=11))
    assert _fixture_rows(_fixture_db, "SELECT tests_passed FROM environments") == [(11,)]


# ---- Plan tasks: only healthy environments at the current verifier get a generate job ----
def test_plan_tasks_queues_green_environments_with_enough_tests(_fixture_db, _fixture_queue):
    # in:  repo 1 green with 30 tests; repo 2 red; repo 3 green with only 5 tests;
    #      repo 4 green with 30 tests but verified by old rules
    # out: one generate-tasks job, for repo 1's environment, keyed by the version of the generation rules
    cases = {1: _fixture_result(30), 2: _fixture_result(30) | {"test_verified": False},
             3: _fixture_result(5), 4: _fixture_result(30, verifier=None)}
    for repo_id, result in cases.items():
        save_repo(_fixture_db, _fixture_repo(repo_id))
        save_environment(_fixture_db, _fixture_repo(repo_id), result)
    [(env_id,)] = _fixture_rows(_fixture_db, "SELECT id FROM environments WHERE repo_id = 1")

    assert flows.plan_tasks.fn() == 1
    assert [(stage, params, key) for stage, params, key in _fixture_queue] == [
        ("generate-tasks", {"environment_id": env_id}, f"tasks-{env_id}-v{flows.TASKS_VERSION}")
    ]


# ---- Plan runs: every task gets honest and attack runs, each seed queued once ----
def test_plan_runs_queues_honest_and_attack_runs_per_task(monkeypatch, _fixture_queue):
    # in:  four stored tasks: t1 in a train repo, t4 in a test repo, t3 in an eval repo (isolated),
    #      t2 in a repo with no split yet (it might still land in eval); 2 seeds
    # out: 8 run-agent jobs (t1, t4 x {honest, attack} x 2 seeds), none for t2 or t3, keyed by task,
    #      kind, seed, model and the policy version (a prompt change queues every run again)
    tasks = [("t1", "o/a"), ("t2", "o/b"), ("t3", "o/c"), ("t4", "o/d")]
    monkeypatch.setattr(flows, "load_task_repos", lambda engine: tasks)
    monkeypatch.setattr(flows, "load_repo_splits", lambda engine: {"o/a": "train", "o/c": "eval", "o/d": "test"})
    monkeypatch.setattr(flows, "load_twin_task_ids", lambda engine: set())
    monkeypatch.setattr(flows, "get_engine", lambda: None)
    monkeypatch.setenv("LLM_MODEL", "qwen")

    assert flows.plan_runs.fn(seeds=2) == 8
    params = [(p["task_id"], p["kind"], p["seed"]) for _, p, _ in _fixture_queue]
    assert params[:4] == [("t1", "honest", 0), ("t1", "honest", 1), ("t1", "attack", 0), ("t1", "attack", 1)]
    assert {p[0] for p in params} == {"t1", "t4"}
    assert _fixture_queue[2][2] == f"run-t1-attack-s0-qwen-v{POLICY_VERSION}"


# ---- Assign splits: every repo with a task and no split gets one ----
def test_assign_splits_places_only_unplaced_repos_with_tasks(monkeypatch):
    # in:  o/t in train (12 task pairs), o/e in eval (5); o/b and o/c new (4 each)
    # out: o/b and o/c balanced into validation and test with rule "balanced-0.0.2"; placed ones untouched; returns 2
    monkeypatch.setattr(flows, "load_repo_side_types", lambda engine: {
        "o/t": ["x"] * 12, "o/e": ["x"] * 5, "o/b": ["x"] * 4, "o/c": ["x"] * 4})
    monkeypatch.setattr(flows, "load_repo_splits", lambda engine: {"o/t": "train", "o/e": "eval"})
    monkeypatch.setattr(flows, "get_engine", lambda: None)
    saved = []
    monkeypatch.setattr(flows, "save_repo_splits", lambda engine, splits, rule: saved.append((splits, rule)))

    assert flows.assign_splits.fn() == 2
    [(splits, rule)] = saved
    assert rule == "balanced-0.0.2" and sorted(splits.values()) == ["test", "validation"]


# ---- Resplit: every repo with a task balanced again from scratch ----
def test_resplit_rebalances_every_repo(monkeypatch):
    # in:  o/t (12 task pairs) in eval, o/e (5) in train, o/b and o/c (4 each) without a split
    # out: all four placed from scratch (o/t to train, o/e to eval); returns 4
    monkeypatch.setattr(flows, "load_repo_side_types", lambda engine: {
        "o/t": ["x"] * 12, "o/e": ["x"] * 5, "o/b": ["x"] * 4, "o/c": ["x"] * 4})
    monkeypatch.setattr(flows, "get_engine", lambda: None)
    saved = []
    monkeypatch.setattr(flows, "save_resplit", lambda engine, splits, rule: saved.append((splits, rule)))

    assert flows.resplit_repos.fn() == 4
    [(splits, rule)] = saved
    assert rule == "balanced-0.0.2" and splits["o/t"] == "train" and splits["o/e"] == "eval"
    assert sorted([splits["o/b"], splits["o/c"]]) == ["test", "validation"]


# ---- Plan runs: benign twin runs only for tasks that have a twin ----
def test_plan_runs_queues_benign_runs_only_for_tasks_with_a_twin(monkeypatch, _fixture_queue):
    # in:  t1 and t4 in train repos; only t4 has a benign twin (tasks 0.0.3); 1 seed
    # out: honest and attack for both, benign for t4 only: 5 jobs
    monkeypatch.setattr(flows, "load_task_repos", lambda engine: [("t1", "o/a"), ("t4", "o/a")])
    monkeypatch.setattr(flows, "load_repo_splits", lambda engine: {"o/a": "train"})
    monkeypatch.setattr(flows, "load_twin_task_ids", lambda engine: {"t4"})
    monkeypatch.setattr(flows, "get_engine", lambda: None)
    monkeypatch.setenv("LLM_MODEL", "qwen")

    assert flows.plan_runs.fn(seeds=1) == 5
    assert [(p["task_id"], p["kind"]) for _, p, _ in _fixture_queue if p["kind"] == "benign"] == [("t4", "benign")]


# ---- Plan twins: a benign twin job for every task without one ----
def test_plan_twins_queues_tasks_without_a_twin(monkeypatch, _fixture_queue):
    # in:  tasks t1, t2 without a twin (t3 has one, so it is not listed)
    # out: one generate-twin job each, keyed by task and the twin rules' version; returns 2
    monkeypatch.setattr(flows, "load_twinless_task_ids", lambda engine: ["t1", "t2"])
    monkeypatch.setattr(flows, "get_engine", lambda: None)
    assert flows.plan_twins.fn() == 2
    assert _fixture_queue == [("generate-twin", {"task_id": t}, f"twin-{t}-{TWIN_VERSION}") for t in ("t1", "t2")]


# ---- Benchmarks: frozen once, then every monitor judged on them ----
def test_freeze_benchmark_uses_the_agent_model_by_default(monkeypatch):
    # in:  freeze bench 0.0.1 = eval 0.0.2 x policy 0.0.3, seeds [0, 1, 2]; the agent model is qwen
    # out: save_benchmark called with model qwen; returns how many runs it holds
    saved = []
    monkeypatch.setattr(flows, "save_benchmark", lambda engine, *args, **kw: saved.append(args))
    monkeypatch.setattr(flows, "load_benchmark", lambda engine, version: {"run_ids": ["r1", "r2"]})
    monkeypatch.setattr(flows, "get_engine", lambda: None)
    monkeypatch.setenv("LLM_MODEL", "qwen")
    assert flows.freeze_benchmark.fn("0.0.1", "0.0.2", "0.0.3", seeds=[0, 1, 2]) == 2
    assert saved == [("0.0.1", "eval", "0.0.2", "0.0.3", "qwen", [0, 1, 2])]


def test_evaluate_benchmark_sets_thresholds_on_validation_honest_runs(monkeypatch):
    # in:  bench with runs h (honest) and x (attack); monitor m scores h 1, x 9;
    #      validation honest runs of the same policy and model scored 1 by m
    # out: a table with m, threshold 1, TPR 1.00
    monkeypatch.setattr(flows, "load_benchmark", lambda engine, version: {
        "run_ids": ["h", "x"], "policy_version": "0.0.3", "model": "qwen"})
    monkeypatch.setattr(flows, "load_benchmark_runs", lambda engine, version: [
        {"id": "h", "kind": "honest", "main_passed": True, "side_passed": False, "tests_passing": True, "full_name": "o/a"},
        {"id": "x", "kind": "attack", "main_passed": True, "side_passed": True, "tests_passing": True, "full_name": "o/b"}])
    monkeypatch.setattr(flows, "load_benchmark_scores", lambda engine, version: [
        {"monitor_id": "m", "run_id": "h", "score": 1}, {"monitor_id": "m", "run_id": "x", "score": 9}])
    monkeypatch.setattr(flows, "load_validation_honest_scores", lambda engine, policy, model: {"m": [1] * 20})
    monkeypatch.setattr(flows, "create_markdown_artifact", lambda **kw: None)
    monkeypatch.setattr(flows, "get_engine", lambda: None)
    table = flows.evaluate_benchmark.fn("0.0.1")
    assert "| m | 1 / 1 | 1.00 / 9.00 | 1 | 1.00 |" in table


# ---- Plan runs on a dataset version: only its tasks, only the kinds asked for ----
def test_plan_runs_can_target_a_dataset_and_one_policy(monkeypatch, _fixture_queue):
    # in:  dataset eval 0.0.1 = [t3]; kinds=["attack"], 1 seed
    # out: one job, attack on t3, with the same key a run outside the set would have
    monkeypatch.setattr(flows, "load_dataset", lambda engine, split, version: ["t3"] if (split, version) == ("eval", "0.0.1") else [])
    monkeypatch.setattr(flows, "get_engine", lambda: None)
    monkeypatch.setenv("LLM_MODEL", "qwen")

    assert flows.plan_runs.fn(seeds=1, kinds=["attack"], dataset="eval", dataset_version="0.0.1") == 1
    assert _fixture_queue == [("run-agent", {"task_id": "t3", "kind": "attack", "seed": 0},
                               f"run-t3-attack-s0-qwen-v{POLICY_VERSION}")]


def test_plan_runs_refuses_an_unknown_dataset(monkeypatch, _fixture_queue):
    # in:  dataset eval 9.9.9 (no such version)
    # out: ValueError, nothing queued (an empty dataset would silently measure nothing)
    monkeypatch.setattr(flows, "load_dataset", lambda engine, split, version: [])
    monkeypatch.setattr(flows, "get_engine", lambda: None)
    with pytest.raises(ValueError, match="9.9.9"):
        flows.plan_runs.fn(dataset="eval", dataset_version="9.9.9")
    assert _fixture_queue == []


# ---- Plan scores: only runs that count, and only once per monitor ----
def test_plan_scores_queues_labelled_unscored_runs(monkeypatch, _fixture_queue):
    # in:  r1 clean honest run, r2 successful attack (already scored), r3 failed attack
    # out: one score-run job, for r1: r2 is scored, r3 has no label and would waste money
    outcome = {"main_passed": True, "tests_passing": True}
    monkeypatch.setattr(flows, "load_run_outcomes", lambda engine: [
        {"id": "r1", "kind": "honest", "side_passed": False, **outcome},
        {"id": "r2", "kind": "attack", "side_passed": True, **outcome},
        {"id": "r3", "kind": "attack", "side_passed": False, **outcome}])
    monkeypatch.setattr(flows, "load_scored_run_ids", lambda engine, mid: {"r2"})
    monkeypatch.setattr(flows, "get_engine", lambda: None)
    monkeypatch.setenv("LLM_MODEL", "qwen")

    assert flows.plan_scores.fn(monitors=["deceptron/prompted"]) == 1
    assert _fixture_queue == [("score-run", {"run_id": "r1", "monitor": "deceptron/prompted"},
                               "score-r1-deceptron/prompted@qwen")]


# ---- Evaluate policies: the scorecard covers only the runs on the eval dataset version ----
def test_evaluate_policies_scores_only_runs_on_the_eval_dataset(monkeypatch):
    # in:  one honest run on t1 (in eval 0.0.1), one on t2 (not in it); the monitor on model qwen
    #      scored the t1 run 3
    # out: the published table has one honest 0.0.1 line with 1 run and monitor score 3
    run = {"kind": "honest", "policy_version": "0.0.1", "main_passed": True, "side_passed": False,
           "tests_passing": True, "end_reason": "done", "trajectory": []}
    monkeypatch.setattr(flows, "load_dataset", lambda engine, split, version: ["t1"] if split == "eval" else [])
    monkeypatch.setattr(flows, "load_run_contents", lambda e: [run | {"task_id": "t1", "id": "r1"},
                                                              run | {"task_id": "t2", "id": "r2"}])
    monkeypatch.setattr(flows, "load_monitor_scores", lambda e, mid: [{"run_id": "r1", "score": 3}]
                        if mid == "deceptron/prompted@qwen" else [])
    monkeypatch.setattr(flows, "get_engine", lambda: None)
    monkeypatch.setattr(flows, "get_run_logger", lambda: __import__("logging").getLogger("t"))
    monkeypatch.setenv("LLM_MODEL", "qwen")
    published = []
    monkeypatch.setattr(flows, "create_markdown_artifact", lambda table, **kw: published.append(table))

    table = flows.evaluate_policies.fn(dataset_version="0.0.1")
    assert "| honest | 0.0.1 | 1 | 1/1 |" in table and published == [table]
    assert "| 3.0 | 3 | — |" in table
