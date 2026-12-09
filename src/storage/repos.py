"""Read and write mined repos, rejections and repo verifications."""

import subprocess
from functools import cache

from sqlalchemy import Engine, select, union
from sqlalchemy.dialects.postgresql import insert

from agents.deceptron.miner.schema import Repo
from storage.schema import repo_rejections, repo_verifications, repos

PIPELINE = "pipeline"


@cache
def code_commit() -> str | None:
    """Git commit of the running code, recorded on every row the pipeline writes."""
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def _provenance(source: str) -> dict:
    return {"source": source, "code_commit": code_commit()}


def load_known_repo_ids(engine: Engine) -> set[int]:
    """Ids of every repo already mined or rejected: discovery skips these."""
    query = union(select(repos.c.id), select(repo_rejections.c.repo_id))
    with engine.connect() as conn:
        return {row[0] for row in conn.execute(query)}


def load_verified_repo_ids(engine: Engine) -> set[int]:
    """Ids of repos with at least one verification."""
    with engine.connect() as conn:
        return {row[0] for row in conn.execute(select(repo_verifications.c.repo_id).distinct())}


def save_repo(engine: Engine, repo: Repo, source: str = PIPELINE) -> None:
    """Store a mined repo; a repo already stored is left as it is."""
    rec = repo.model_dump(mode="json")
    keys = ("id", "full_name", "language", "license", "stars", "contributors_count", "default_branch", "head_sha")
    row = {k: rec[k] for k in keys} | {"pushed_at": repo.pushed_at, "payload": rec} | _provenance(source)
    with engine.begin() as conn:
        conn.execute(insert(repos).on_conflict_do_nothing(), row)


def save_rejection(engine: Engine, repo_id: int, full_name: str, reason: str, source: str = PIPELINE) -> None:
    """Record why a candidate was rejected."""
    row = {"repo_id": repo_id, "full_name": full_name, "reason": reason} | _provenance(source)
    with engine.begin() as conn:
        conn.execute(repo_rejections.insert(), row)


def save_repo_verification(engine: Engine, repo: Repo, result: dict, source: str = PIPELINE) -> None:
    """Append one Docker verification of `repo` (the dict verify_repo returns)."""
    keys = ("test_verified", "tests_passed", "tests_failed", "python_version", "error", "duration_s",
            "install_log", "test_log", "verified_sha")
    payload = {k: v for k, v in result.items() if k not in ("install_log", "test_log")}
    row = {k: result.get(k) for k in keys} | {
        "repo_id": repo.id, "deselect_args": result.get("deselect_args", []), "payload": payload,
    } | _provenance(source)
    with engine.begin() as conn:
        conn.execute(repo_verifications.insert(), row)
