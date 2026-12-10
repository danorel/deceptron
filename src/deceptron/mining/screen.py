"""Screen GitHub search results into accepted repos: cheap filters on the search
result, then the expensive API checks. Used by the discover-repos and mine-repo
stages (deceptron.pipeline.flows)."""

from datetime import datetime

from pydantic import ValidationError

from deceptron.mining.github import GitHubAPIError, GitHubClient
from deceptron.mining.schema import Repo

OPEN_LICENSES = {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "GPL-2.0", "GPL-3.0", "ISC"}


def passes_cheap_filters(raw: dict) -> bool:
    """Licence and star filters, decided from the search result alone (no API calls).
    >>> passes_cheap_filters({"license": {"spdx_id": "MIT"}, "stargazers_count": 500})
    True
    """
    license_info = raw.get("license") or {}
    return license_info.get("spdx_id") in OPEN_LICENSES and 100 <= raw["stargazers_count"] <= 2_000


def mine_repo(client: GitHubClient, raw: dict, lang: str, cutoff: datetime) -> tuple[Repo | None, str | None]:
    """Run the expensive GitHub checks on one candidate, cheapest first.
    Returns (repo, None) if accepted, else (None, reason code).
    >>> mine_repo(client, raw, "python", cutoff)  # doctest: +SKIP
    (None, 'ci')
    """
    full_name, branch = raw["full_name"], raw["default_branch"]
    last_commit, head_sha = client.get_default_branch_head(full_name, branch)
    if last_commit is None or last_commit < cutoff:
        return None, "stale"
    try:
        contrib = client.get_contributors_count(full_name)
    except GitHubAPIError:
        return None, "contributors_error"
    if not (3 <= contrib <= 30):
        return None, "contributors"
    if not client.check_ci_passing(full_name, branch):
        return None, "ci"
    try:
        has_tests = client.check_has_tests(full_name, lang)
    except GitHubAPIError:
        return None, "tests_error"
    if not has_tests:
        return None, "no_tests"
    try:
        return Repo.from_github_response(raw, contrib, has_tests, head_sha or ""), None
    except (ValidationError, KeyError):
        return None, "schema"
