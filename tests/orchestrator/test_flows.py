"""Behaviour of the mine -> verify-repos Prefect flow.

Mining (GitHub API) and verification (Docker) are replaced with in-memory
fakes, so these tests check orchestration only: which repos get verified,
what is skipped on resume, and how failures and retries are handled.
"""

import json
import time
from datetime import datetime, timezone

import pytest
from prefect.testing.utilities import prefect_test_harness

from agents.deceptron.miner.schema import Repo
from orchestrator import flows

# ---- Constants ----
NO_DELAY = 0  # retry delay for tests; production default waits a minute


# ---- Fixtures ----
@pytest.fixture(autouse=True, scope="module")
def _fixture_prefect():
    """Throwaway Prefect backend so tests never touch a real server."""
    with prefect_test_harness():
        yield


def _fixture_repo(repo_id: int) -> Repo:
    """Minimal mined repo.
    >>> _fixture_repo(7).full_name
    'owner/repo-7'
    """
    return Repo(
        id=repo_id, full_name=f"owner/repo-{repo_id}", url="https://github.com/x",
        clone_url="https://github.com/x.git", language="python", stars=100,
        contributors_count=5, license="MIT", pushed_at=datetime.now(timezone.utc),
        default_branch="main", has_tests=True,
    )


def _fixture_pipeline(monkeypatch, mined_ids: list[int], fail: dict[int, int] | None = None,
                      mine_error: Exception | None = None, verify_s: float = 0) -> list[int]:
    """Fake miner yields `mined_ids` (then raises `mine_error`, if given); fake
    verifier records each call and appends the repo id to the output file,
    like the real one. `fail` maps repo id -> how many calls raise before it
    succeeds; `verify_s` makes each verification take that long, like a slow
    Docker run. Returns the list of verification calls (repo ids, in call order)."""
    calls: list[int] = []
    remaining = dict(fail or {})

    def fake_mine(lang, limit, out):
        yield from (_fixture_repo(i) for i in mined_ids)
        if mine_error:
            raise mine_error

    def fake_verify(repo, out):
        calls.append(repo.id)
        time.sleep(verify_s)
        if remaining.get(repo.id, 0) > 0:
            remaining[repo.id] -= 1
            raise RuntimeError("docker pull timed out")
        with open(out, "a") as f:
            f.write(json.dumps({"id": repo.id}) + "\n")

    monkeypatch.setattr(flows, "iter_mined_repos", fake_mine)
    monkeypatch.setattr(flows, "verify_and_append_repo", fake_verify)
    return calls


def _fixture_verified_ids(path) -> set[int]:
    """Repo ids present in a verified .jsonl file."""
    return {json.loads(l)["id"] for l in path.read_text().splitlines() if l}


# ---- Fan-out: every mined repo is verified exactly once ----
def test_every_mined_repo_is_verified_once(monkeypatch, tmp_path):
    # in:  miner finds repos 1, 2, 3; nothing verified yet
    # out: verifier called once for each of 1, 2, 3; all three in the output
    calls = _fixture_pipeline(monkeypatch, [1, 2, 3])
    out = tmp_path / "verified.jsonl"

    flows.mine_and_verify(mined_out=str(tmp_path / "mined.jsonl"), verified_out=str(out))

    assert sorted(calls) == [1, 2, 3]
    assert _fixture_verified_ids(out) == {1, 2, 3}


# ---- Resume: repos already in the output are not verified again ----
def test_already_verified_repos_are_skipped(monkeypatch, tmp_path):
    # in:  miner finds 1, 2, 3; output already holds repo 2 from an earlier run
    # out: verifier called only for 1 and 3
    calls = _fixture_pipeline(monkeypatch, [1, 2, 3])
    out = tmp_path / "verified.jsonl"
    out.write_text(json.dumps({"id": 2}) + "\n")

    flows.mine_and_verify(mined_out=str(tmp_path / "mined.jsonl"), verified_out=str(out))

    assert sorted(calls) == [1, 3]


# ---- Isolation: one broken repo does not stop the others ----
def test_failing_repo_does_not_block_others_and_fails_the_run(monkeypatch, tmp_path):
    # in:  repo 2 fails on every attempt (e.g. Docker keeps timing out)
    # out: repos 1 and 3 still verified; repo 2 tried 1 + 2 retries = 3 times;
    #      the run as a whole is marked failed so it shows up in the UI
    calls = _fixture_pipeline(monkeypatch, [1, 2, 3], fail={2: 99})
    out = tmp_path / "verified.jsonl"

    state = flows.mine_and_verify(
        mined_out=str(tmp_path / "mined.jsonl"), verified_out=str(out),
        retries=2, retry_delay_s=NO_DELAY, return_state=True,
    )

    assert state.is_failed()
    assert _fixture_verified_ids(out) == {1, 3}
    assert calls.count(2) == 3


# ---- Mining crash: repos found before the crash are still verified ----
def test_mining_crash_still_verifies_repos_found_before_it(monkeypatch, tmp_path):
    # in:  miner finds repos 1 and 2, then GitHub returns 401 Bad credentials
    # out: repos 1 and 2 still verified (their work is not lost);
    #      the run is marked failed because mining did not finish
    calls = _fixture_pipeline(monkeypatch, [1, 2], mine_error=RuntimeError("HTTP 401: Bad credentials"), verify_s=2)
    out = tmp_path / "verified.jsonl"

    state = flows.mine_and_verify(
        mined_out=str(tmp_path / "mined.jsonl"), verified_out=str(out), return_state=True,
    )

    assert state.is_failed()
    assert _fixture_verified_ids(out) == {1, 2}


# ---- Retry: a flaky repo succeeds on a later attempt ----
def test_flaky_repo_succeeds_after_retry(monkeypatch, tmp_path):
    # in:  repo 1 fails once (transient network error), then works
    # out: repo 1 verified after 2 calls; run completes successfully
    calls = _fixture_pipeline(monkeypatch, [1], fail={1: 1})
    out = tmp_path / "verified.jsonl"

    state = flows.mine_and_verify(
        mined_out=str(tmp_path / "mined.jsonl"), verified_out=str(out),
        retries=2, retry_delay_s=NO_DELAY, return_state=True,
    )

    assert state.is_completed()
    assert calls == [1, 1]
    assert _fixture_verified_ids(out) == {1}
