"""Behaviour of the queue-based mining and verification stages.

Each stage is its own Prefect flow handling one item: `discover-repos` puts
candidates on the mine queue, `mine-repo` checks one candidate and puts it on
the verify queue, `verify-repo` tests one repo in Docker. GitHub, Docker and
the queue itself are replaced with in-memory fakes, so these tests check only
what each stage decides: what gets queued, recorded, skipped and retried.
"""

import json
from datetime import UTC, datetime

import pytest
from prefect.testing.utilities import prefect_test_harness

from agents.deceptron.miner.github import SearchExhausted
from agents.deceptron.miner.schema import Repo
from orchestrator import flows

# ---- Constants ----
NO_DELAY = 0  # retry delay for tests; production waits a minute


# ---- Fixtures ----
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


@pytest.fixture
def _fixture_paths(tmp_path) -> dict[str, str]:
    """Separate output files per test."""
    return {k: str(tmp_path / f"{k}.jsonl") for k in ("mined_out", "rejected_out")}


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


class _FixtureSearch:
    """Fake GitHub client serving fixed search pages, then 'exhausted'."""

    def __init__(self, pages: list[list[dict]]):
        self.pages = pages

    def search_repos(self, lang, page):
        if page > len(self.pages):
            raise SearchExhausted("done")
        return self.pages[page - 1]


def _fixture_lines(path: str) -> list[dict]:
    """Parsed lines of a .jsonl file (empty if it does not exist)."""
    try:
        return [json.loads(l) for l in open(path) if l.strip()]
    except FileNotFoundError:
        return []


# ---- Discover: only new candidates that pass the cheap filters are queued ----
def test_discover_queues_new_candidates_only(monkeypatch, _fixture_queue, _fixture_paths):
    # in:  search finds repos 1..4; 2 was mined before, 3 was rejected before,
    #      4 has only 10 stars
    # out: only repo 1 goes on the mine queue, keyed so it cannot be queued twice
    with open(_fixture_paths["mined_out"], "w") as f:
        f.write(json.dumps({"id": 2}) + "\n")
    with open(_fixture_paths["rejected_out"], "w") as f:
        f.write(json.dumps({"id": 3, "reason": "ci"}) + "\n")
    pages = [[_fixture_raw(1), _fixture_raw(2)], [_fixture_raw(3), _fixture_raw(4, stars=10)]]
    monkeypatch.setattr(flows, "github_client", lambda: _FixtureSearch(pages))

    queued = flows.discover_repos(**_fixture_paths)

    assert queued == 1
    assert [(stage, params["raw"]["id"], key) for stage, params, key in _fixture_queue] == [
        ("mine-repo", 1, "mine-1")
    ]


# ---- Mine: an accepted repo is recorded and handed to the verify queue ----
def test_mine_accepts_and_queues_verification(monkeypatch, _fixture_queue, _fixture_paths):
    # in:  candidate 7 passes every GitHub check
    # out: repo 7 appended to mined output; one verify job queued for it,
    #      keyed by repo id and HEAD sha
    monkeypatch.setattr(flows, "github_client", lambda: None)
    monkeypatch.setattr(flows, "mine_repo", lambda *a: (_fixture_repo(7), None))

    result = flows.mine_repo_flow(raw=_fixture_raw(7), **_fixture_paths)

    assert result == "accepted"
    assert [r["id"] for r in _fixture_lines(_fixture_paths["mined_out"])] == [7]
    assert [(stage, key) for stage, _, key in _fixture_queue] == [("verify-repo", "verify-7-abc123")]


# ---- Mine: a rejected repo is remembered with its reason, nothing queued ----
def test_mine_rejects_and_records_reason(monkeypatch, _fixture_queue, _fixture_paths):
    # in:  candidate 8 fails the CI check
    # out: {"id": 8, "reason": "ci"} in rejected output; nothing mined or queued
    monkeypatch.setattr(flows, "github_client", lambda: None)
    monkeypatch.setattr(flows, "mine_repo", lambda *a: (None, "ci"))

    result = flows.mine_repo_flow(raw=_fixture_raw(8), **_fixture_paths)

    assert result == "ci"
    assert [(r["id"], r["reason"]) for r in _fixture_lines(_fixture_paths["rejected_out"])] == [(8, "ci")]
    assert _fixture_lines(_fixture_paths["mined_out"]) == []
    assert _fixture_queue == []


# ---- Verify: already-verified repos are skipped ----
def test_verify_skips_repo_already_verified(monkeypatch, tmp_path):
    # in:  repo 5 is already in the verified output
    # out: Docker verification is not run again
    out = tmp_path / "verified.jsonl"
    out.write_text(json.dumps({"id": 5}) + "\n")
    calls = []
    monkeypatch.setattr(flows, "verify_and_append_repo", lambda repo, out: calls.append(repo.id))

    assert flows.verify_repo_flow(repo=_fixture_repo(5), out=str(out)) == "skipped"
    assert calls == []


# ---- Verify: a transient infra error is retried, then succeeds ----
def test_verify_retries_transient_error(monkeypatch, tmp_path):
    # in:  first Docker attempt fails ("docker pull timed out"), second works
    # out: verification called twice, run finishes as completed
    calls = []

    def flaky(repo, out):
        calls.append(repo.id)
        if len(calls) == 1:
            raise RuntimeError("docker pull timed out")

    monkeypatch.setattr(flows, "verify_and_append_repo", flaky)
    verify = flows.verify_repo_flow.with_options(retry_delay_seconds=NO_DELAY)

    state = verify(repo=_fixture_repo(6), out=str(tmp_path / "verified.jsonl"), return_state=True)

    assert state.is_completed()
    assert calls == [6, 6]
