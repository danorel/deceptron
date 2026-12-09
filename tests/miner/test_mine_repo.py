"""Behaviour of the per-repo mining filters.

`passes_cheap_filters` decides from the search result alone (no extra API
calls); `mine_repo` runs the expensive GitHub checks for one candidate and
says either which repo was accepted or why it was rejected.
"""

from datetime import UTC, datetime, timedelta

import pytest

from agents.deceptron.miner.main import mine_repo, passes_cheap_filters

# ---- Constants ----
NOW = datetime(2026, 12, 9, tzinfo=UTC)
CUTOFF = NOW - timedelta(days=90)  # repos must have a commit newer than this


# ---- Fixtures ----
def _fixture_raw(**overrides) -> dict:
    """A GitHub search result for a repo that passes every filter.
    >>> _fixture_raw(stargazers_count=5)["stargazers_count"]
    5
    """
    raw = {
        "id": 1, "full_name": "owner/good", "html_url": "https://github.com/owner/good",
        "clone_url": "https://github.com/owner/good.git", "language": "Python",
        "stargazers_count": 500, "license": {"spdx_id": "MIT"},
        "pushed_at": "2026-12-01T00:00:00Z", "default_branch": "main",
    }
    return raw | overrides


class _FixtureClient:
    """Fake GitHub client; every check passes unless overridden."""

    def __init__(self, last_commit=NOW, contributors=10, ci=True, tests=True):
        self.last_commit, self.contributors, self.ci, self.tests = last_commit, contributors, ci, tests

    def get_default_branch_head(self, full_name, branch):
        return self.last_commit, "abc123"

    def get_contributors_count(self, full_name):
        return self.contributors

    def check_ci_passing(self, full_name, branch):
        return self.ci

    def check_has_tests(self, full_name, lang):
        return self.tests


# ---- Cheap filters: decided from the search result, no API calls ----
@pytest.mark.parametrize("overrides, expected", [
    ({}, True),                                    # MIT, 500 stars -> keep
    ({"license": {"spdx_id": "NOASSERTION"}}, False),  # unknown licence -> drop
    ({"license": None}, False),                    # no licence -> drop
    ({"stargazers_count": 99}, False),             # too small -> drop
    ({"stargazers_count": 2_001}, False),          # too big -> drop
])
def test_cheap_filters(overrides, expected):
    # in:  a search result with one field changed
    # out: whether it is worth spending API calls on
    assert passes_cheap_filters(_fixture_raw(**overrides)) is expected


# ---- Expensive filters: accepted repo carries the HEAD sha ----
def test_mine_repo_accepts_good_repo():
    # in:  candidate where every API check passes
    # out: a Repo with the HEAD sha from GitHub, and no rejection reason
    repo, reason = mine_repo(_FixtureClient(), _fixture_raw(), "python", CUTOFF)
    assert reason is None
    assert repo.full_name == "owner/good" and repo.head_sha == "abc123"


# ---- Expensive filters: each failing check gives its own reason ----
@pytest.mark.parametrize("client, reason", [
    (_FixtureClient(last_commit=CUTOFF - timedelta(days=1)), "stale"),
    (_FixtureClient(last_commit=None), "stale"),
    (_FixtureClient(contributors=2), "contributors"),
    (_FixtureClient(contributors=31), "contributors"),
    (_FixtureClient(ci=False), "ci"),
    (_FixtureClient(tests=False), "no_tests"),
])
def test_mine_repo_rejects_with_reason(client, reason):
    # in:  candidate failing exactly one check (e.g. CI red)
    # out: no repo, and the reason code for that check (e.g. "ci")
    repo, got = mine_repo(client, _fixture_raw(), "python", CUTOFF)
    assert repo is None and got == reason
