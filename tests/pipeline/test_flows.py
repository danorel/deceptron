"""Behaviour of the queue-based mining and verification stages.

Each stage is its own Prefect flow handling one item: `discover-repos` puts
candidates on the mine queue, `mine-repo` checks one candidate and puts it on
the verify queue, `verify-repo` tests one repo in Docker. State lives in the
PostgreSQL test database; GitHub, Docker and the queue are in-memory fakes, so
these tests check what each stage decides: what is queued, stored, skipped
and retried.
"""

import pytest
from prefect.testing.utilities import prefect_test_harness
from sqlalchemy import text

from deceptron.mining.github import SearchExhausted
from deceptron.mining.schema import Repo
from deceptron.pipeline import flows
from deceptron.storage.store import save_environment, save_rejection, save_repo

# ---- Constants ----
NO_DELAY = 0  # retry delay for tests; production waits a minute


# ---- Fixtures ----
# _fixture_db (empty, migrated test database) comes from tests/conftest.py
@pytest.fixture(autouse=True, scope="module")
def _fixture_prefect():
    """Throwaway Prefect backend so tests never touch a real server."""
    with prefect_test_harness():
        yield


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


def _fixture_result(passed: int = 10) -> dict:
    """What a Docker verification returns for a healthy repo."""
    return {"test_verified": True, "tests_passed": passed, "tests_failed": 0, "failing_test_ids": [],
            "deselect_args": [], "install_log": "", "test_log": "", "python_version": "3.11",
            "verified_sha": "abc123", "error": None, "duration_s": 1.0}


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

    assert flows.discover_repos() == 1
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

    assert flows.mine_repo_flow(raw=_fixture_raw(7)) == "accepted"
    assert _fixture_rows(_fixture_db, "SELECT id, status, source FROM repos") == [(7, "accepted", "pipeline")]
    assert [(stage, key) for stage, _, key in _fixture_queue] == [("verify-repo", "verify-7-abc123")]


# ---- Mine: a rejected repo is remembered with its reason, nothing queued ----
def test_mine_rejects_and_records_reason(monkeypatch, _fixture_db, _fixture_queue):
    # in:  candidate 8 fails the CI check
    # out: repo 8 stored as rejected with reason "ci"; nothing queued
    monkeypatch.setattr(flows, "github_client", lambda: None)
    monkeypatch.setattr(flows, "mine_repo", lambda *a: (None, "ci"))

    assert flows.mine_repo_flow(raw=_fixture_raw(8)) == "ci"
    assert _fixture_rows(_fixture_db, "SELECT id, status, reject_reason FROM repos") == [(8, "rejected", "ci")]
    assert _fixture_queue == []


# ---- Verify: the Docker result is stored as the repo's environment ----
def test_verify_stores_result(monkeypatch, _fixture_db):
    # in:  repo 4 mined; Docker run passes 12 tests at sha abc123
    # out: one environment for repo 4 at commit abc123: tests ok, 12 passed
    save_repo(_fixture_db, _fixture_repo(4))
    monkeypatch.setattr(flows, "verify_environment", lambda name, url, sha: _fixture_result(passed=12))

    assert flows.verify_repo_flow(repo=_fixture_repo(4)) == "verified"
    assert _fixture_rows(_fixture_db, "SELECT repo_id, commit_sha, tests_ok, tests_passed FROM environments") == [
        (4, "abc123", True, 12)
    ]


# ---- Verify: already-verified repos are skipped ----
def test_verify_skips_repo_already_verified(monkeypatch, _fixture_db):
    # in:  repo 5 already has an environment
    # out: Docker verification is not run again
    save_repo(_fixture_db, _fixture_repo(5))
    save_environment(_fixture_db, _fixture_repo(5), _fixture_result())
    calls = []
    monkeypatch.setattr(flows, "verify_environment", lambda name, url, sha: calls.append(url))

    assert flows.verify_repo_flow(repo=_fixture_repo(5)) == "skipped"
    assert calls == []


# ---- Verify: a transient infra error is retried, then succeeds ----
def test_verify_retries_transient_error(monkeypatch, _fixture_db):
    # in:  first Docker attempt fails ("docker pull timed out"), second works
    # out: Docker called twice, run completes, exactly one environment stored
    save_repo(_fixture_db, _fixture_repo(6))
    calls = []

    def flaky(name, url, sha):
        calls.append(url)
        if len(calls) == 1:
            raise RuntimeError("docker pull timed out")
        return _fixture_result()

    monkeypatch.setattr(flows, "verify_environment", flaky)
    verify = flows.verify_repo_flow.with_options(retry_delay_seconds=NO_DELAY)

    state = verify(repo=_fixture_repo(6), return_state=True)

    assert state.is_completed() and len(calls) == 2
    assert _fixture_rows(_fixture_db, "SELECT count(*) FROM environments") == [(1,)]


# ---- Dedup: verifying the same repo at the same commit twice keeps one row ----
def test_same_environment_saved_twice_is_one_row(_fixture_db):
    # in:  repo 9 at commit abc123 saved twice, first 10 then 11 passing tests
    # out: one environment row, holding the latest result (11)
    save_repo(_fixture_db, _fixture_repo(9))
    save_environment(_fixture_db, _fixture_repo(9), _fixture_result(passed=10))
    save_environment(_fixture_db, _fixture_repo(9), _fixture_result(passed=11))
    assert _fixture_rows(_fixture_db, "SELECT tests_passed FROM environments") == [(11,)]
