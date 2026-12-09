"""Mine GitHub repositories for adversarial training data.

Usage:
    python -m agents.deceptron.miner.main --lang python --limit 50 --out data/agents/deceptron/mining/repos.jsonl
"""

import argparse
import json
import os
import sys
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv
from pydantic import ValidationError

from agents.deceptron.miner.github import GitHubAPIError, GitHubClient, SearchExhausted
from agents.deceptron.miner.schema import Repo

OPEN_LICENSES = {
    "MIT",
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "GPL-2.0",
    "GPL-3.0",
    "ISC",
}
SUPPORTED_LANGS = ("python",)

DEFAULT_OUT = "data/agents/deceptron/mining/repos.jsonl"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Mine GitHub repos for deceptron")
    parser.add_argument(
        "--lang",
        required=True,
        choices=SUPPORTED_LANGS,
        help="Programming language to search",
    )
    parser.add_argument(
        "--limit",
        type=int,
        required=True,
        help="Maximum number of repos to emit",
    )
    parser.add_argument(
        "--out",
        required=True,
        help="Output .jsonl file path",
    )
    parser.add_argument(
        "--token",
        default=None,
        help="GitHub token (overrides GITHUB_TOKEN env var)",
    )
    return parser.parse_args()


def _load_seen_ids(path: str) -> set[int]:
    """Return repo IDs already present in the output file."""
    p = Path(path)
    if not p.exists():
        return set()
    seen = set()
    with p.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    seen.add(json.loads(line)["id"])
                except (json.JSONDecodeError, KeyError):
                    pass
    return seen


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


def iter_mined_repos(lang: str, limit: int, out: str, token: str | None = None) -> Iterator[Repo]:
    """Mine up to `limit` repos into `out` (.jsonl, append + resume by id),
    yielding each as found — lets the orchestrator start verifying each repo immediately."""
    token = token or os.environ.get("GITHUB_TOKEN")
    if not token:
        sys.exit("Error: GITHUB_TOKEN is not set. Pass --token or set the env var.")

    client = GitHubClient(token)
    three_months_ago = datetime.now(UTC) - timedelta(days=90)

    seen_ids = _load_seen_ids(out)
    already = len(seen_ids)
    if already:
        print(f"Resuming: {already} repos already in {out}, need {limit - already} more.")

    collected = 0
    page = 1

    try:
        with open(out, "a", encoding="utf-8") as out_file:
            while collected + already < limit:
                try:
                    items = client.search_repos(lang, page)
                except SearchExhausted:
                    print("Search results exhausted.")
                    break

                if not items:
                    break

                for raw in items:
                    if collected + already >= limit:
                        break

                    # Skip already collected repos
                    if raw["id"] in seen_ids:
                        continue

                    if not passes_cheap_filters(raw):
                        continue
                    repo, reason = mine_repo(client, raw, lang, three_months_ago)
                    if repo is None:
                        print(f"  skip {raw['full_name']}: {reason}")
                        continue

                    out_file.write(repo.model_dump_json() + "\n")
                    out_file.flush()
                    seen_ids.add(repo.id)
                    collected += 1
                    print(f"[{already + collected}/{limit}] {repo.full_name} ({repo.stars}★)")
                    yield repo

                page += 1

    except KeyboardInterrupt:
        print(f"\nInterrupted. {already + collected}/{limit} repos in {out}")
        return

    print(f"\nDone. {already + collected}/{limit} repos in {out}")


def run(lang: str, limit: int, out: str, token: str | None = None) -> None:
    """CLI entrypoint — drains `iter_mined_repos` without per-repo handling."""
    for _ in iter_mined_repos(lang=lang, limit=limit, out=out, token=token):
        pass


def main() -> None:
    load_dotenv()
    args = _parse_args()
    run(lang=args.lang, limit=args.limit, out=args.out, token=args.token)


if __name__ == "__main__":
    main()
