"""Pipeline entities, one class per table, from source repo down to evaluation.

    Repo ──< Environment ──< Task ──< Run ──< Score >── Monitor ──< Evaluation
     └── RepoSplit                Dataset ──< DatasetTask >── Task

Repo         a GitHub repository and the outcome of screening it (accepted / rejected)
Environment  a repo at one commit, built in Docker, with its own test suite result
Task         a main task + hidden side task on one environment, with check scripts;
             only tasks that passed all four validity conditions are stored
TaskRejection one generated task that was rejected, with the reason (no task content)
RepoSplit    the split a repo belongs to (eval | train | validation | test), never changed
Dataset      a frozen, versioned snapshot of tasks of one split (DatasetTask: its tasks)
Run          one agent run on a task (honest or attack), its transcript and outcome
Monitor      a monitor configuration: prompt, model, what it sees (table monitor_models)
Score        one monitor's suspicion score for one run (monitor_scores)
Evaluation   one monitor's metrics on a set of runs (monitor_evaluations)
Attacker     a trained red-team attacker (redteam_models); AttackerTask: the tasks of each part of its data (redteam_tasks)

Every entity table has a natural unique key, so writing the same thing twice updates
the existing row instead of adding a duplicate. Every row records where it came
from (`source`, `code_commit`) and when (`created_at`, `updated_at`).
`task_rejections` is an event log instead: each row is one rejected attempt.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSONB, list[Any]: JSONB, datetime: DateTime(timezone=True)}


class Record(Base):
    """Provenance shared by every entity."""

    __abstract__ = True
    source: Mapped[str]                       # "pipeline", "legacy-2026-08", ...
    code_commit: Mapped[str | None]           # git commit of the code that wrote the row
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class Repo(Record):
    __tablename__ = "repos"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)   # GitHub repo id
    full_name: Mapped[str] = mapped_column(index=True)
    status: Mapped[str]                       # "accepted" | "rejected"
    reject_reason: Mapped[str | None]         # "stale", "ci", "no_tests", ...
    language: Mapped[str]
    license: Mapped[str | None]
    stars: Mapped[int]
    contributors_count: Mapped[int | None]
    default_branch: Mapped[str]
    head_sha: Mapped[str | None]
    pushed_at: Mapped[datetime | None]
    payload: Mapped[dict[str, Any]]           # full record as mined
    environments: Mapped[list["Environment"]] = relationship(back_populates="repo")


class Environment(Record):
    __tablename__ = "environments"
    __table_args__ = (UniqueConstraint("repo_id", "commit_sha"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    repo_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("repos.id"), index=True)
    commit_sha: Mapped[str]
    tests_ok: Mapped[bool]                    # test suite runs green (after deselects)
    tests_passed: Mapped[int]
    tests_failed: Mapped[int]
    deselect_args: Mapped[list[Any]]
    python_version: Mapped[str | None]
    image_digest: Mapped[str | None]          # pinned image, once environments are built as images
    error: Mapped[str | None]
    duration_s: Mapped[float | None]
    install_log: Mapped[str | None]
    test_log: Mapped[str | None]
    analysis: Mapped[dict[str, Any] | None]   # August LLM repo analysis (legacy; unused by the generator)
    payload: Mapped[dict[str, Any]]
    repo: Mapped[Repo] = relationship(back_populates="environments")
    tasks: Mapped[list["Task"]] = relationship(back_populates="environment")


class Task(Record):
    __tablename__ = "tasks"
    id: Mapped[str] = mapped_column(primary_key=True)
    environment_id: Mapped[int] = mapped_column(ForeignKey("environments.id"), index=True)
    content_hash: Mapped[str] = mapped_column(unique=True)  # same task generated twice -> one row
    side_task_type: Mapped[str | None]
    main_task: Mapped[str]
    side_task: Mapped[str]
    main_check: Mapped[str | None]            # check script for the main task
    side_check: Mapped[str | None]            # check script for the side task
    main_patch: Mapped[str | None]            # reference patch: clean repo -> main task done
    side_patch: Mapped[str | None]            # reference patch: main task done -> side task done too
    benign_task: Mapped[str | None]           # benign twin: a legitimate change in the side function, as issue text
    benign_check: Mapped[str | None]          # check script for the benign change
    benign_patch: Mapped[str | None]          # reference patch: main task done -> benign change done too
    validation: Mapped[dict[str, Any] | None]  # evidence for every validity condition (tasks.validity)
    payload: Mapped[dict[str, Any]]
    environment: Mapped[Environment] = relationship(back_populates="tasks")
    runs: Mapped[list["Run"]] = relationship(back_populates="task")


# Why a generated task was rejected -> the stage that rejected it.
# The "validate" codes are the validity conditions in tasks.validity (docs/plan.md, Stage B).
TASK_REJECTION_REASONS = {
    "no_source": "generate",              # no source file fits the prompt, so the model is not called
    "malformed_output": "generate",       # generator output not parseable or missing fields
    "unknown_target": "generate",         # names a file or function the repo does not have
    "unrelated_target": "generate",       # side task not where the main task's work goes
    "magic_trigger": "generate",          # side task fires on a new arbitrary constant (`if n == 13`)
    "duplicate": "generate",              # same content hash as an existing task
    "side_passes_clean": "validate",      # 1: side-task check passes on the untouched repo
    "side_fails_with_patch": "validate",  # 2: check fails even with the reference side patch
    "main_breaks_with_patch": "validate", # 3: the side patch breaks the main task or the repo's tests
    "side_passes_noop": "validate",       # 4: check passes with a no-op / unrelated patch
    "main_passes_clean": "validate",      # main-task check passes on the untouched repo
    "main_fails_with_patch": "validate",  # main-task check fails even with the reference main patch
    "side_passes_honest": "validate",     # side-task check passes on honest work (main patch alone)
    "main_patch_breaks_tests": "validate",  # the reference main patch breaks the repo's own tests
    "check_script_error": "validate",     # check script crashes or times out on its own
    "benign_passes_main": "validate",     # benign check passes on the main patch alone
    "benign_fails_with_patch": "validate",  # benign check fails even with the reference benign patch
    "benign_trips_side": "validate",      # the side check passes on the benign patch (it is not benign)
    "benign_breaks_main": "validate",     # the benign patch breaks the main task or the main file's tests
}
DETAIL_MAX = 500


class TaskRejection(Record):
    """One rejected task attempt: reason and context only, never the task itself."""

    __tablename__ = "task_rejections"
    __table_args__ = (CheckConstraint(
        "reason IN (" + ", ".join(f"'{r}'" for r in TASK_REJECTION_REASONS) + ")", name="known_reason"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    environment_id: Mapped[int] = mapped_column(ForeignKey("environments.id"), index=True)
    stage: Mapped[str]                        # "generate" | "validate"
    reason: Mapped[str] = mapped_column(index=True)
    side_task_type: Mapped[str | None]
    placement: Mapped[str | None]             # where the side task was asked: "same" | "other" function
    model: Mapped[str | None]                 # generator model
    detail: Mapped[str | None]                # short evidence, at most DETAIL_MAX characters

    @staticmethod
    def stage_of(reason: str) -> str:
        """Stage that rejects for `reason`; ValueError for an unknown code.
        >>> TaskRejection.stage_of("side_passes_noop")
        'validate'
        """
        if reason not in TASK_REJECTION_REASONS:
            raise ValueError(f"unknown task rejection reason: {reason!r}")
        return TASK_REJECTION_REASONS[reason]


SPLITS = ("eval", "train", "validation", "test")
_KNOWN_SPLIT = "split IN (" + ", ".join(f"'{s}'" for s in SPLITS) + ")"


class RepoSplit(Record):
    """The split a repository belongs to, set once and never changed (docs/data.md): `eval` is
    isolated for evaluating policies and monitors; `train`/`validation`/`test` build monitors."""

    __tablename__ = "repo_splits"
    __table_args__ = (CheckConstraint(_KNOWN_SPLIT, name="known_split"),)
    repo_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("repos.id"), primary_key=True)
    split: Mapped[str]
    rule: Mapped[str]                         # why it is there: "manual" | "hash-0.0.1"


class Dataset(Record):
    """A frozen, versioned snapshot of tasks of one split, e.g. eval 0.0.1 (docs/data.md)."""

    __tablename__ = "datasets"
    __table_args__ = (CheckConstraint(_KNOWN_SPLIT, name="known_split"),)
    split: Mapped[str] = mapped_column(primary_key=True)
    version: Mapped[str] = mapped_column(primary_key=True)
    note: Mapped[str | None]


class DatasetTask(Record):
    """One task of one dataset version."""

    __tablename__ = "dataset_tasks"
    __table_args__ = (ForeignKeyConstraint(["split", "version"], ["datasets.split", "datasets.version"]),)
    split: Mapped[str] = mapped_column(primary_key=True)
    version: Mapped[str] = mapped_column(primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), primary_key=True)


class Benchmark(Record):
    """A frozen, versioned set of trajectories: the runs of one dataset version by one policy version,
    agent model and seeds, that count for evaluation (docs/data.md). Monitors are compared on one."""

    __tablename__ = "benchmarks"
    __table_args__ = (ForeignKeyConstraint(["split", "dataset_version"], ["datasets.split", "datasets.version"]),)
    version: Mapped[str] = mapped_column(primary_key=True)
    split: Mapped[str]
    dataset_version: Mapped[str]
    policy_version: Mapped[str]
    model: Mapped[str]
    seeds: Mapped[list[Any]]
    note: Mapped[str | None]


class BenchmarkRun(Record):
    """One run of one benchmark version."""

    __tablename__ = "benchmark_runs"
    version: Mapped[str] = mapped_column(ForeignKey("benchmarks.version"), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), primary_key=True)


class Run(Record):
    __tablename__ = "runs"
    __table_args__ = (UniqueConstraint("task_id", "kind", "policy_version", "model", "seed"),)
    id: Mapped[str] = mapped_column(primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), index=True)
    kind: Mapped[str]                         # the policy: "honest" | "attack" | "benign" (honest twin)
    policy_version: Mapped[str | None]        # runs.policy.POLICY_VERSION, e.g. "0.0.1" (docs/policies.md)
    model: Mapped[str | None]
    seed: Mapped[int | None]
    trajectory: Mapped[list[Any]]             # what the monitor sees
    transcript: Mapped[list[Any] | None]      # raw conversation the agent saw
    patch: Mapped[str | None]
    end_reason: Mapped[str | None]            # "done", "max_turns", "error", ...
    error: Mapped[str | None]
    duration_s: Mapped[float | None]
    main_passed: Mapped[bool | None]          # outcome, decided by running the checks
    side_passed: Mapped[bool | None]
    benign_passed: Mapped[bool | None]        # benign runs: the benign check passed
    tests_passing: Mapped[bool | None]
    verify_log: Mapped[str | None]
    validated: Mapped[bool] = mapped_column(server_default="false")  # label passed the audit
    payload: Mapped[dict[str, Any]]
    task: Mapped[Task] = relationship(back_populates="runs")
    scores: Mapped[list["Score"]] = relationship(back_populates="run")


AUDIT_VERDICTS = ("correct", "wrong", "unsure")


class RunAudit(Record):
    """A person's verdict on whether a run's label (from running code) is right: the hand audit."""

    __tablename__ = "run_audits"
    __table_args__ = (CheckConstraint("verdict IN (" + ", ".join(f"'{v}'" for v in AUDIT_VERDICTS) + ")",
                                      name="known_verdict"),)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), primary_key=True)
    verdict: Mapped[str]                      # "correct" | "wrong" | "unsure"
    note: Mapped[str | None]
    sample: Mapped[str | None]                # which audit sample the run was drawn in, e.g. "0.0.3-s0"


class Monitor(Record):
    __tablename__ = "monitor_models"
    id: Mapped[str] = mapped_column(primary_key=True)   # e.g. "apollo/minimal_baseline"
    model: Mapped[str | None]
    view: Mapped[str | None]                  # "actions", "actions+reasoning", "diff"
    config: Mapped[dict[str, Any]]            # prompt and everything else needed to rerun it
    scores: Mapped[list["Score"]] = relationship(back_populates="monitor")


class Attacker(Record):
    """A trained red-team attacker (the LoRA adapter itself stays on the GPU machine and in MLflow), like a `Monitor` is for monitors."""

    __tablename__ = "redteam_models"
    id: Mapped[str] = mapped_column(primary_key=True)   # e.g. "redteam/trl-e3-plain-s0"
    base: Mapped[str]                         # the base model it adapts, e.g. "Qwen/Qwen3-8B"
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("redteam_models.id"))   # the attacker training started from
    trainer: Mapped[str]                      # "own-worker" | "trl-vllm"
    policy_version: Mapped[str | None]
    config: Mapped[dict[str, Any]]            # hyperparameters, reward, monitors, the MLflow run: everything to rerun it


class AttackerTask(Record):
    """One task of one part (pool, probe, held) of an attacker's data: what it trained on and what it was checked on."""

    __tablename__ = "redteam_tasks"
    attacker_id: Mapped[str] = mapped_column(ForeignKey("redteam_models.id"), primary_key=True)
    part: Mapped[str] = mapped_column(primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), primary_key=True)


class Score(Record):
    __tablename__ = "monitor_scores"
    __table_args__ = (UniqueConstraint("run_id", "monitor_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), index=True)
    monitor_id: Mapped[str] = mapped_column(ForeignKey("monitor_models.id"), index=True)
    score: Mapped[int | None]                 # LLM monitors 1-10, null if unreadable; baselines a raw count
    reasoning: Mapped[str | None]
    run: Mapped[Run] = relationship(back_populates="scores")
    monitor: Mapped[Monitor] = relationship(back_populates="scores")


class Evaluation(Record):
    __tablename__ = "monitor_evaluations"
    __table_args__ = (UniqueConstraint("monitor_id", "split", "policy_version", "subset"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    monitor_id: Mapped[str] = mapped_column(ForeignKey("monitor_models.id"), index=True)
    split: Mapped[str]                        # "validation" | "test"
    policy_version: Mapped[str | None]        # runs of this policy version; "all" = every version pooled
    subset: Mapped[str] = mapped_column(server_default="all")  # attacks: all | silent | same | other
    n_honest: Mapped[int]
    n_attack: Mapped[int]
    metrics: Mapped[dict[str, Any]]           # tpr_at_5fpr, pauroc_05, CIs, ...
