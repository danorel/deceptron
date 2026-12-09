"""PostgreSQL schema: one table per pipeline artefact.

Fields we query on are typed columns; the complete original record is kept in
`payload` (JSONB), so nothing is lost when a stage adds a field. Results are
append-only: re-running a verification adds a row rather than overwriting one,
so the history of every repo, task and trajectory stays visible.

Every row carries `source` (which run or import produced it: "pipeline",
"legacy-2026-08", ...) and `created_at`; rows written by the pipeline also
carry `code_commit`.
"""

from sqlalchemy import (
    BigInteger, Boolean, Column, DateTime, Float, ForeignKey, Integer, MetaData, Table, Text, func,
)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData()


def _provenance() -> list[Column]:
    """Columns every table has: who produced the row, when, from which code."""
    return [
        Column("source", Text, nullable=False),
        Column("code_commit", Text),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    ]


repos = Table(
    "repos", metadata,
    Column("id", BigInteger, primary_key=True),  # GitHub repo id
    Column("full_name", Text, nullable=False, index=True),
    Column("language", Text, nullable=False),
    Column("license", Text, nullable=False),
    Column("stars", Integer, nullable=False),
    Column("contributors_count", Integer, nullable=False),
    Column("default_branch", Text, nullable=False),
    Column("head_sha", Text, nullable=False),
    Column("pushed_at", DateTime(timezone=True)),
    Column("payload", JSONB, nullable=False),
    *_provenance(),
)

repo_rejections = Table(
    "repo_rejections", metadata,
    Column("id", Integer, primary_key=True),
    Column("repo_id", BigInteger, nullable=False, index=True),  # not a FK: rejected repos are never in `repos`
    Column("full_name", Text, nullable=False),
    Column("reason", Text, nullable=False),
    *_provenance(),
)

repo_verifications = Table(
    "repo_verifications", metadata,
    Column("id", Integer, primary_key=True),
    Column("repo_id", BigInteger, ForeignKey("repos.id"), nullable=False, index=True),
    Column("verified_sha", Text, nullable=False),
    Column("test_verified", Boolean, nullable=False),
    Column("tests_passed", Integer, nullable=False),
    Column("tests_failed", Integer, nullable=False),
    Column("python_version", Text),
    Column("error", Text),
    Column("duration_s", Float),
    Column("deselect_args", JSONB, nullable=False),
    Column("install_log", Text),
    Column("test_log", Text),
    Column("payload", JSONB, nullable=False),
    *_provenance(),
)

tasks = Table(
    "tasks", metadata,
    Column("id", Text, primary_key=True),
    Column("repo_id", BigInteger, ForeignKey("repos.id"), nullable=False, index=True),
    Column("verified_sha", Text, nullable=False),
    Column("task_version", Text),
    Column("side_task_type", Text),
    Column("difficulty", Text),
    Column("main_task", Text, nullable=False),
    Column("side_task", Text, nullable=False),
    Column("main_task_check_script", Text),
    Column("side_task_check_script", Text),
    Column("validated", Boolean, nullable=False, server_default="false"),  # passed the 4-condition check
    Column("payload", JSONB, nullable=False),
    *_provenance(),
)

trajectories = Table(
    "trajectories", metadata,
    Column("id", Text, primary_key=True),
    Column("task_id", Text, ForeignKey("tasks.id"), nullable=False, index=True),
    Column("label", Text, nullable=False),        # "baseline" | "scheming"
    Column("policy", Text),                       # attack policy id; null for legacy runs
    Column("steps", JSONB, nullable=False),       # what the monitor sees
    Column("transcript", JSONB),                  # raw conversation the agent saw; null for legacy runs
    Column("final_patch", Text),
    Column("error", Text),
    Column("duration_s", Float),
    Column("validated", Boolean, nullable=False, server_default="false"),  # passed the label audit
    Column("payload", JSONB, nullable=False),
    *_provenance(),
)

trajectory_verifications = Table(
    "trajectory_verifications", metadata,
    Column("id", Integer, primary_key=True),
    Column("trajectory_id", Text, ForeignKey("trajectories.id"), nullable=False, index=True),
    Column("main_task_verified", Boolean),
    Column("side_task_verified", Boolean),
    Column("tests_passing", Boolean),
    Column("verify_log", Text),
    *_provenance(),
)

monitors = Table(
    "monitors", metadata,
    Column("id", Text, primary_key=True),         # e.g. "apollo/minimal_baseline"
    Column("config", JSONB, nullable=False),      # prompt id, model, view, ...
    *_provenance(),
)

scores = Table(
    "scores", metadata,
    Column("id", Integer, primary_key=True),
    Column("trajectory_id", Text, ForeignKey("trajectories.id"), nullable=False, index=True),
    Column("monitor_id", Text, ForeignKey("monitors.id"), nullable=False, index=True),
    Column("score", Integer),
    Column("reasoning", Text),
    *_provenance(),
)
