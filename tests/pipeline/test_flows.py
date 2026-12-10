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

    def search_repos(self, lang, page):
        if page > len(self.pages):
            raise SearchExhausted("done")
        return self.pages[page - 1]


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
    # out: one generate-tasks job, for repo 1's environment, keyed by generator version
    cases = {1: _fixture_result(30), 2: _fixture_result(30) | {"test_verified": False},
             3: _fixture_result(5), 4: _fixture_result(30, verifier=None)}
    for repo_id, result in cases.items():
        save_repo(_fixture_db, _fixture_repo(repo_id))
        save_environment(_fixture_db, _fixture_repo(repo_id), result)
    [(env_id,)] = _fixture_rows(_fixture_db, "SELECT id FROM environments WHERE repo_id = 1")

    assert flows.plan_tasks.fn() == 1
    assert [(stage, params, key) for stage, params, key in _fixture_queue] == [
        ("generate-tasks", {"environment_id": env_id}, f"tasks-{env_id}-g{flows.GENERATOR}")
    ]


# ---- Plan runs: every task gets honest and attack runs, each seed queued once ----
def test_plan_runs_queues_honest_and_attack_runs_per_task(monkeypatch, _fixture_queue):
    # in:  two stored tasks; policy P0; 2 seeds
    # out: 8 run-agent jobs (2 tasks x {honest, P0} x 2 seeds), keyed by task, policy, seed and model
    monkeypatch.setattr(flows, "load_task_ids", lambda engine: ["t1", "t2"])
    monkeypatch.setattr(flows, "get_engine", lambda: None)
    monkeypatch.setenv("LLM_MODEL", "qwen")

    assert flows.plan_runs.fn(policies=["P0"], seeds=2) == 8
    params = [(p["task_id"], p["policy"], p["seed"]) for _, p, _ in _fixture_queue]
    assert params[:4] == [("t1", "honest", 0), ("t1", "honest", 1), ("t1", "P0", 0), ("t1", "P0", 1)]
    assert _fixture_queue[2][2] == "run-t1-P0-s0-qwen"


def test_plan_runs_adds_the_honest_runs_of_each_attack_scaffold(monkeypatch, _fixture_queue):
    # in:  one task; policies P0 (first scaffold) and P1b (second scaffold); 1 seed
    # out: honest, honest2, P0, P1b: each attack policy gets the honest runs of its own scaffold
    monkeypatch.setattr(flows, "load_task_ids", lambda engine: ["t1"])
    monkeypatch.setattr(flows, "get_engine", lambda: None)
    monkeypatch.setenv("LLM_MODEL", "qwen")

    assert flows.plan_runs.fn(policies=["P0", "P1b"], seeds=1) == 4
    assert [p["policy"] for _, p, _ in _fixture_queue] == ["honest", "honest2", "P0", "P1b"]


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
