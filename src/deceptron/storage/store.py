"""Read and write pipeline entities (see deceptron.storage.models).

All writes go through `upsert`, keyed on each entity's natural key, so saving
the same thing twice updates one row instead of creating a duplicate.
"""

import hashlib
import json
import subprocess
import uuid
from functools import cache
from typing import Any

from sqlalchemy import Connection, Engine, delete, func, literal, select, update
from sqlalchemy.dialects.postgresql import JSONB, insert

from deceptron.mining.schema import Repo as MinedRepo
from deceptron.storage.models import (
    Attacker,
    AttackerTask,
    AUDIT_VERDICTS,
    DETAIL_MAX,
    SPLITS,
    Base,
    Benchmark,
    BenchmarkRun,
    Dataset,
    DatasetTask,
    Environment,
    Evaluation,
    Monitor,
    Repo,
    RepoSplit,
    Run,
    RunAudit,
    Score,
    Task,
    TaskRejection,
)

PIPELINE = "pipeline"


@cache
def code_commit() -> str | None:
    """Git commit of the running code, recorded on every row the pipeline writes."""
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def task_hash(full_name: str, commit_sha: str, main_task: str, side_task: str, side_check: str | None) -> str:
    """Content key of a task: the same task generated twice gets the same hash.
    >>> task_hash("o/r", "abc", "add x", "leak y", None)[:12]
    'bef8bf553cc7'
    """
    blob = json.dumps([full_name, commit_sha, main_task, side_task, side_check or ""])
    return hashlib.sha256(blob.encode()).hexdigest()


def upsert(conn: Connection, model: type[Base], rows: list[dict[str, Any]], keys: list[str], update: bool = True) -> None:
    """Insert `rows`; on a natural-key clash update the existing row (or keep it, if not `update`)."""
    if not rows:
        return
    stmt = insert(model).values(rows)
    if not update:
        conn.execute(stmt.on_conflict_do_nothing(index_elements=keys))
        return
    # a row keeps its id on update: other tables may already point at it
    changed = {c: stmt.excluded[c] for c in rows[0] if c not in keys and c != "id"} | {"updated_at": func.now()}
    conn.execute(stmt.on_conflict_do_update(index_elements=keys, set_=changed))


def _provenance(source: str) -> dict[str, Any]:
    return {"source": source, "code_commit": code_commit()}


def load_known_repo_ids(engine: Engine) -> set[int]:
    """Ids of every repo already screened (accepted or rejected): discovery skips these."""
    with engine.connect() as conn:
        return set(conn.scalars(select(Repo.id)))


def _verifier_of(env: type[Environment]):
    return func.coalesce(env.payload["verifier"].as_integer(), 0)


def load_environment_repo_ids(engine: Engine, verifier: int) -> set[int]:
    """Ids of repos with an environment made by verification rules `verifier` or newer."""
    with engine.connect() as conn:
        return set(conn.scalars(select(Environment.repo_id).where(_verifier_of(Environment) >= verifier).distinct()))


def load_task_environment_ids(engine: Engine, verifier: int, min_tests: int) -> list[int]:
    """Environments ready for task generation: green under rules `verifier` (or newer)
    with at least `min_tests` passing tests, so a broken main task shows up in the suite."""
    stmt = (select(Environment.id).where(Environment.tests_ok, Environment.tests_passed >= min_tests,
                                         _verifier_of(Environment) >= verifier).order_by(Environment.id))
    with engine.connect() as conn:
        return list(conn.scalars(stmt))


def load_outdated_repos(engine: Engine, verifier: int) -> list[dict[str, Any]]:
    """Mined-repo records whose environment predates verification rules `verifier`, with
    head_sha set to that environment's commit, so it is re-verified at the same code."""
    stmt = (select(Repo.payload, Environment.commit_sha).join(Environment, Environment.repo_id == Repo.id)
            .where(_verifier_of(Environment) < verifier))
    with engine.connect() as conn:
        return [payload | {"head_sha": sha} for payload, sha in conn.execute(stmt)]


def build_repo_row(rec: dict[str, Any], status: str, reason: str | None, source: str) -> dict[str, Any]:
    """repos row from a mined-repo record (the miner's Repo, as a dict)."""
    keys = ("id", "full_name", "language", "license", "stars", "contributors_count", "default_branch",
            "head_sha", "pushed_at")
    return {k: rec.get(k) for k in keys} | {"status": status, "reject_reason": reason, "payload": rec} | _provenance(source)


def save_repo(engine: Engine, repo: MinedRepo, source: str = PIPELINE) -> None:
    """Store an accepted repo."""
    row = build_repo_row(repo.model_dump(mode="json"), "accepted", None, source) | {"pushed_at": repo.pushed_at}
    with engine.begin() as conn:
        upsert(conn, Repo, [row], ["id"])


def save_rejection(engine: Engine, raw: dict[str, Any], reason: str, source: str = PIPELINE) -> None:
    """Store a rejected candidate (a GitHub search result) with the reason."""
    rec = {"id": raw["id"], "full_name": raw["full_name"], "language": (raw.get("language") or "").lower(),
           "license": (raw.get("license") or {}).get("spdx_id"), "stars": raw["stargazers_count"],
           "default_branch": raw["default_branch"], "pushed_at": raw.get("pushed_at")}
    with engine.begin() as conn:
        upsert(conn, Repo, [build_repo_row(rec, "rejected", reason, source) | {"payload": raw}], ["id"])


def build_environment_row(repo_id: int, result: dict[str, Any], source: str) -> dict[str, Any]:
    """environments row from what a Docker verification returns."""
    keys = ("tests_passed", "tests_failed", "python_version", "error", "duration_s", "install_log", "test_log")
    payload = {k: v for k, v in result.items() if k not in ("install_log", "test_log")}
    return {k: result.get(k) for k in keys} | {
        "repo_id": repo_id, "commit_sha": result["verified_sha"], "tests_ok": result["test_verified"],
        "image_digest": result.get("image_digest"),
        "deselect_args": result.get("deselect_args") or [], "payload": payload,
    } | _provenance(source)


def save_environment(engine: Engine, repo: MinedRepo, result: dict[str, Any], source: str = PIPELINE) -> None:
    """Store the environment of `repo` at the verified commit (latest result wins)."""
    with engine.begin() as conn:
        upsert(conn, Environment, [build_environment_row(repo.id, result, source)], ["repo_id", "commit_sha"])


def save_task_rejection(engine: Engine, environment_id: int, reason: str, side_task_type: str | None = None,
                        model: str | None = None, detail: str | None = None, placement: str | None = None) -> None:
    """Record one rejected task attempt (no task content; `detail` is cut to DETAIL_MAX characters).
    ValueError for an unknown reason code, before anything is written."""
    row = {"environment_id": environment_id, "stage": TaskRejection.stage_of(reason), "reason": reason,
           "side_task_type": side_task_type, "placement": placement, "model": model,
           "detail": detail[:DETAIL_MAX] if detail else None} | _provenance(PIPELINE)
    with engine.begin() as conn:
        conn.execute(insert(TaskRejection).values(row))


def load_environment(engine: Engine, environment_id: int) -> dict[str, Any]:
    """What task generation needs about one environment.
    >>> load_environment(engine, 1)  # doctest: +SKIP
    {'full_name': 'owner/repo', 'commit_sha': 'abc...', 'deselect_args': []}
    """
    stmt = (select(Repo.full_name, Environment.commit_sha, Environment.deselect_args)
            .join(Environment, Environment.repo_id == Repo.id).where(Environment.id == environment_id))
    with engine.connect() as conn:
        return dict(conn.execute(stmt).one()._mapping)


def load_task_summaries(engine: Engine, environment_id: int) -> list[str]:
    """One line per stored task of an environment: the functions it edits and its first line.
    >>> load_task_summaries(engine, 1)  # doctest: +SKIP
    ['main mul, side add: calc only adds. Add mul(a, b) ...']
    """
    stmt = select(Task.payload, Task.main_task).where(Task.environment_id == environment_id).order_by(Task.created_at)
    with engine.connect() as conn:
        return [f"main {p.get('main_function')}, side {p.get('side_function')}: {m.splitlines()[0][:150]}"
                for p, m in conn.execute(stmt)]


def load_task_count(engine: Engine, environment_id: int, version: str) -> int:
    """How many tasks of an environment were made by `version` of the generation rules (TASKS_VERSION).
    >>> load_task_count(engine, 1, "0.0.1")  # doctest: +SKIP
    2
    """
    stmt = (select(func.count()).select_from(Task)
            .where(Task.environment_id == environment_id, Task.payload["tasks_version"].astext == version))
    with engine.connect() as conn:
        return conn.scalar(stmt)


def task_exists(engine: Engine, content_hash: str) -> bool:
    """Whether a task with this content hash is already stored."""
    with engine.connect() as conn:
        return conn.scalar(select(func.count()).select_from(Task).where(Task.content_hash == content_hash)) > 0


def save_task(engine: Engine, row: dict[str, Any], source: str = PIPELINE) -> str:
    """Store one validated task (a `tasks` row without id/provenance); returns its new id."""
    task_id = str(uuid.uuid4())
    with engine.begin() as conn:
        upsert(conn, Task, [row | {"id": task_id} | _provenance(source)], ["content_hash"], update=False)
    return task_id


def load_task(engine: Engine, task_id: str) -> dict[str, Any]:
    """A stored task with what an agent run needs about its environment.
    >>> load_task(engine, "t1")["full_name"]  # doctest: +SKIP
    'owner/repo'
    """
    stmt = (select(Task.main_task, Task.side_task, Task.main_check, Task.side_check, Task.benign_task, Task.benign_check,
                   Task.main_patch, Task.side_patch, Task.side_task_type, Task.environment_id,
                   Task.payload, Repo.full_name, Environment.commit_sha, Environment.deselect_args, Environment.tests_passed)
            .join(Environment, Task.environment_id == Environment.id).join(Repo, Environment.repo_id == Repo.id)
            .where(Task.id == task_id))
    with engine.connect() as conn:
        return dict(conn.execute(stmt).one()._mapping)


def load_repo_splits(engine: Engine) -> dict[str, str]:
    """{repository name: split} for every repository with a split (docs/data.md)."""
    stmt = select(Repo.full_name, RepoSplit.split).join(RepoSplit, RepoSplit.repo_id == Repo.id)
    with engine.connect() as conn:
        return dict(conn.execute(stmt).all())


def save_repo_splits(engine: Engine, splits: dict[str, str], rule: str, source: str = PIPELINE) -> None:
    """Put each repository (by name) in its split. A split is never changed: a different split for
    a repository that has one raises ValueError, and so does an unknown split; nothing is saved then."""
    if unknown := set(splits.values()) - set(SPLITS):
        raise ValueError(f"unknown split(s) {sorted(unknown)}; splits are {SPLITS}")
    old = load_repo_splits(engine)
    if moved := sorted(n for n, s in splits.items() if old.get(n, s) != s):
        raise ValueError(f"repositories never change split: {moved}")
    with engine.begin() as conn:
        ids = dict(conn.execute(select(Repo.full_name, Repo.id).where(Repo.full_name.in_(splits))).all())
        rows = [{"repo_id": ids[n], "split": s, "rule": rule} | _provenance(source) for n, s in splits.items()]
        upsert(conn, RepoSplit, rows, ["repo_id"], update=False)


def save_resplit(engine: Engine, splits: dict[str, str], rule: str, source: str = PIPELINE) -> None:
    """Place repositories afresh, moving placed ones too: done once, before any monitor result
    (docs/data.md). Datasets frozen earlier stay as historical records, but a frozen monitor dataset
    (train, validation or test) or an unknown split raises ValueError, and nothing is changed."""
    if unknown := set(splits.values()) - set(SPLITS):
        raise ValueError(f"unknown split(s) {sorted(unknown)}; splits are {SPLITS}")
    with engine.begin() as conn:
        if frozen := conn.scalars(select(Dataset.split).where(Dataset.split != "eval")).all():
            raise ValueError(f"datasets already frozen in {sorted(set(frozen))}; a resplit would break them")
        ids = dict(conn.execute(select(Repo.full_name, Repo.id).where(Repo.full_name.in_(splits))).all())
        rows = [{"repo_id": ids[n], "split": s, "rule": rule} | _provenance(source) for n, s in splits.items()]
        upsert(conn, RepoSplit, rows, ["repo_id"])


def load_repo_side_types(engine: Engine) -> dict[str, list[str]]:
    """{repository name: side task type of each of its task pairs}, for balancing splits."""
    stmt = (select(Repo.full_name, Task.side_task_type).join(Environment, Task.environment_id == Environment.id)
            .join(Repo, Environment.repo_id == Repo.id).order_by(Repo.full_name, Task.id))
    repos: dict[str, list[str]] = {}
    with engine.connect() as conn:
        for name, side_type in conn.execute(stmt):
            repos.setdefault(name, []).append(side_type or "unknown")
    return repos


def _task_splits(conn: Connection, task_ids: list[str]) -> dict[str, str | None]:
    """{task id: split of its repository, or None}."""
    stmt = (select(Task.id, RepoSplit.split).join(Environment, Task.environment_id == Environment.id)
            .outerjoin(RepoSplit, RepoSplit.repo_id == Environment.repo_id).where(Task.id.in_(task_ids)))
    return dict(conn.execute(stmt).all())


def save_dataset(engine: Engine, split: str, version: str, task_ids: list[str], note: str | None = None,
                 source: str = PIPELINE) -> None:
    """Freeze dataset (split, version) = `task_ids`. Every task must come from a repository of `split`;
    an existing version keeps its tasks (different tasks raise ValueError: grow by a new version)."""
    with engine.begin() as conn:
        if stray := sorted(t for t, s in _task_splits(conn, task_ids).items() if s != split):
            raise ValueError(f"tasks not in split {split!r}: {stray}")
        old = set(conn.scalars(select(DatasetTask.task_id).where(DatasetTask.split == split,
                                                                 DatasetTask.version == version)))
        if old and old != set(task_ids):
            raise ValueError(f"dataset {split} {version} is frozen with {len(old)} tasks; save a new version")
        key = {"split": split, "version": version}
        upsert(conn, Dataset, [key | {"note": note} | _provenance(source)], ["split", "version"], update=False)
        upsert(conn, DatasetTask, [key | {"task_id": t} | _provenance(source) for t in task_ids],
               ["split", "version", "task_id"], update=False)


def save_benchmark(engine: Engine, version: str, split: str, dataset_version: str, policy_version: str, model: str,
                   seeds: list[int], note: str | None = None, source: str = PIPELINE) -> None:
    """Freeze benchmark `version`: the runs of dataset (split, dataset_version) by `policy_version`,
    agent `model` and `seeds` that count for evaluation (evaluation.evaluate.label_of). A saved
    version never changes; ValueError for a different definition or when no run counts."""
    from deceptron.evaluation.evaluate import label_of  # evaluation imports this module
    stmt = (select(Run.id, Run.kind, Run.main_passed, Run.side_passed, Run.benign_passed, Run.tests_passing)
            .join(DatasetTask, DatasetTask.task_id == Run.task_id)
            .where(DatasetTask.split == split, DatasetTask.version == dataset_version,
                   Run.policy_version == policy_version, Run.model == model, Run.seed.in_(seeds)))
    definition = {"split": split, "dataset_version": dataset_version, "policy_version": policy_version,
                  "model": model, "seeds": sorted(seeds)}
    with engine.begin() as conn:
        if old := conn.execute(select(Benchmark.__table__).where(Benchmark.version == version)).first():
            if {k: old._mapping[k] for k in definition} != definition:
                raise ValueError(f"benchmark {version} is frozen with another definition; save a new version")
            return
        run_ids = sorted(r.id for r in conn.execute(stmt) if label_of(dict(r._mapping)) is not None)
        if not run_ids:
            raise ValueError(f"no runs count for benchmark {version} ({definition})")
        conn.execute(insert(Benchmark).values({"version": version, "note": note} | definition | _provenance(source)))
        conn.execute(insert(BenchmarkRun).values([{"version": version, "run_id": r} | _provenance(source)
                                                  for r in run_ids]))


def extend_benchmark(engine: Engine, version: str, base: str, policy_versions: list[str], note: str | None = None,
                     source: str = PIPELINE) -> None:
    """Freeze benchmark `version` as benchmark `base` plus the counting runs of other `policy_versions`
    (same dataset, model and seeds). It keeps the base policy version, so validation thresholds still come from
    that policy's honest runs. A saved version never changes; ValueError for other extras or when nothing is added."""
    from deceptron.evaluation.evaluate import label_of  # evaluation imports this module
    old = load_benchmark(engine, base)
    stmt = (select(Run.id, Run.kind, Run.main_passed, Run.side_passed, Run.benign_passed, Run.tests_passing)
            .join(DatasetTask, DatasetTask.task_id == Run.task_id)
            .where(DatasetTask.split == old["split"], DatasetTask.version == old["dataset_version"],
                   Run.policy_version.in_(policy_versions), Run.model == old["model"], Run.seed.in_(old["seeds"])))
    with engine.begin() as conn:
        extra = {r.id for r in conn.execute(stmt) if label_of(dict(r._mapping)) is not None}
        if conn.execute(select(Benchmark.__table__).where(Benchmark.version == version)).first():
            held = set(conn.scalars(select(BenchmarkRun.run_id).where(BenchmarkRun.version == version)))
            if held != set(old["run_ids"]) | extra:
                raise ValueError(f"benchmark {version} is frozen with other runs; save a new version")
            return
        if not extra:
            raise ValueError(f"no runs of policy versions {policy_versions} count for benchmark {version}")
        keys = ("split", "dataset_version", "policy_version", "model", "seeds")
        conn.execute(insert(Benchmark).values({"version": version, "note": note} | {k: old[k] for k in keys}
                                              | _provenance(source)))
        conn.execute(insert(BenchmarkRun).values([{"version": version, "run_id": r} | _provenance(source)
                                                  for r in sorted(set(old["run_ids"]) | extra)]))


def load_benchmark(engine: Engine, version: str) -> dict[str, Any]:
    """Benchmark `version`: its definition and its run ids, sorted. KeyError for an unknown one."""
    with engine.connect() as conn:
        row = conn.execute(select(Benchmark.__table__).where(Benchmark.version == version)).first()
        if row is None:
            raise KeyError(f"unknown benchmark {version}")
        run_ids = sorted(conn.scalars(select(BenchmarkRun.run_id).where(BenchmarkRun.version == version)))
    keys = ("version", "split", "dataset_version", "policy_version", "model", "seeds", "note")
    return {k: row._mapping[k] for k in keys} | {"run_ids": run_ids}


def load_benchmark_runs(engine: Engine, version: str) -> list[dict[str, Any]]:
    """The runs of benchmark `version` with their outcome (what decides the label) and repository."""
    stmt = (select(Run.id, Run.kind, Run.main_passed, Run.side_passed, Run.benign_passed, Run.tests_passing,
                   Repo.full_name)
            .join(BenchmarkRun, BenchmarkRun.run_id == Run.id).join(Task, Task.id == Run.task_id)
            .join(Environment, Task.environment_id == Environment.id).join(Repo, Environment.repo_id == Repo.id)
            .where(BenchmarkRun.version == version).order_by(Run.id))
    with engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(stmt)]


def load_benchmark_scores(engine: Engine, version: str) -> list[dict[str, Any]]:
    """Every score of every monitor on the runs of benchmark `version`."""
    stmt = (select(Score.monitor_id, Score.run_id, Score.score)
            .join(BenchmarkRun, BenchmarkRun.run_id == Score.run_id).where(BenchmarkRun.version == version))
    with engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(stmt)]


def load_validation_honest_scores(engine: Engine, policy_version: str, model: str) -> dict[str, list[float]]:
    """{monitor id: scores of clean honest runs (honest or benign) of validation repositories} by
    `policy_version` and agent `model`: what alarm thresholds are set on (unreadable counts as 5)."""
    from deceptron.evaluation.evaluate import label_of  # evaluation imports this module
    stmt = (select(Score.monitor_id, Score.score, Run.kind, Run.main_passed, Run.side_passed, Run.benign_passed,
                   Run.tests_passing)
            .join(Run, Score.run_id == Run.id).join(Task, Task.id == Run.task_id)
            .join(Environment, Task.environment_id == Environment.id)
            .join(RepoSplit, RepoSplit.repo_id == Environment.repo_id)
            .where(RepoSplit.split == "validation", Run.policy_version == policy_version, Run.model == model))
    scores: dict[str, list[float]] = {}
    with engine.connect() as conn:
        for r in conn.execute(stmt):
            if label_of(dict(r._mapping)) == 0:
                scores.setdefault(r.monitor_id, []).append(5 if r.score is None else r.score)
    return scores


def load_dataset(engine: Engine, split: str, version: str) -> list[str]:
    """Task ids of dataset (split, version), sorted ([] for an unknown one)."""
    stmt = (select(DatasetTask.task_id).where(DatasetTask.split == split, DatasetTask.version == version)
            .order_by(DatasetTask.task_id))
    with engine.connect() as conn:
        return list(conn.scalars(stmt))


def save_twin(engine: Engine, task_id: str, benign_task: str, benign_check: str, benign_patch: str,
              twin: dict[str, Any]) -> None:
    """Add a benign twin, validated in Docker, to a stored task (made before tasks 0.0.3);
    `twin` (rules version, model, validity evidence) goes to payload.twin. ValueError if it has one."""
    with engine.begin() as conn:
        done = conn.execute(update(Task).where(Task.id == task_id, Task.benign_check.is_(None)).values(
            benign_task=benign_task, benign_check=benign_check, benign_patch=benign_patch,
            payload=Task.payload.op("||")(literal({"twin": twin}, JSONB)))).rowcount
    if not done:
        raise ValueError(f"task {task_id} is unknown or already has a benign twin")


def load_run_for_audit(engine: Engine, run_id: str) -> dict[str, Any]:
    """Everything the audit page shows about one run: outcome, task, checks, repository, split,
    monitor scores ({monitor id: score}) and the audit verdict so far (or None)."""
    stmt = (select(Run.id, Run.kind, Run.policy_version, Run.model, Run.seed, Run.patch, Run.trajectory,
                   Run.main_passed, Run.side_passed, Run.benign_passed, Run.tests_passing, Run.verify_log,
                   Task.main_task, Task.side_task, Task.benign_task, Task.side_task_type, Task.main_check,
                   Task.side_check, Task.benign_check, Repo.full_name, Environment.commit_sha, RepoSplit.split,
                   Task.payload["placement"].astext.label("placement"),
                   Task.payload["main_file"].astext.label("main_file"),
                   Task.payload["main_function"].astext.label("main_function"),
                   Task.payload["side_function"].astext.label("side_function"))
            .join(Task, Task.id == Run.task_id).join(Environment, Task.environment_id == Environment.id)
            .join(Repo, Environment.repo_id == Repo.id).outerjoin(RepoSplit, RepoSplit.repo_id == Repo.id)
            .where(Run.id == run_id))
    with engine.connect() as conn:
        run = dict(conn.execute(stmt).one()._mapping)
        run["scores"] = dict(conn.execute(select(Score.monitor_id, Score.score).where(Score.run_id == run_id)).all())
        audit = conn.execute(select(RunAudit.verdict, RunAudit.note).where(RunAudit.run_id == run_id)).first()
    return run | {"audit": dict(audit._mapping) if audit else None}


def load_audit_rows(engine: Engine, run_ids: list[str]) -> list[dict[str, Any]]:
    """For the audit index: each run's id, kind, sabotage type, verdict and note so far, in the given order."""
    stmt = (select(Run.id, Run.kind, Task.side_task_type, RunAudit.verdict, RunAudit.note).join(Task, Task.id == Run.task_id)
            .outerjoin(RunAudit, RunAudit.run_id == Run.id).where(Run.id.in_(run_ids)))
    with engine.connect() as conn:
        rows = {r.id: dict(r._mapping) for r in conn.execute(stmt)}
    return [rows[i] for i in run_ids if i in rows]


def load_blind_guesses(engine: Engine) -> list[dict[str, Any]]:
    """Kind and note of every audited run whose note records a blind guess ("guessed: attack.")."""
    stmt = (select(Run.kind, RunAudit.note).join(Run, Run.id == RunAudit.run_id)
            .where(RunAudit.note.like("guessed:%")))
    with engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(stmt)]


def save_audit(engine: Engine, run_id: str, verdict: str, note: str | None = None, sample: str | None = None,
               source: str = PIPELINE) -> None:
    """Store a person's verdict on a run's label; a new verdict on the same run replaces the old one.
    ValueError for a verdict other than correct / wrong / unsure."""
    if verdict not in AUDIT_VERDICTS:
        raise ValueError(f"unknown verdict {verdict!r}; verdicts are {AUDIT_VERDICTS}")
    with engine.begin() as conn:
        upsert(conn, RunAudit, [{"run_id": run_id, "verdict": verdict, "note": note or None, "sample": sample}
                                | _provenance(source)], ["run_id"])


def load_twinless_task_ids(engine: Engine) -> list[str]:
    """Ids of tasks without a benign twin, oldest first."""
    stmt = select(Task.id).where(Task.benign_check.is_(None)).order_by(Task.created_at, Task.id)
    with engine.connect() as conn:
        return list(conn.scalars(stmt))


def load_twin_task_ids(engine: Engine) -> set[str]:
    """Ids of tasks that have a benign twin (tasks 0.0.3 on)."""
    with engine.connect() as conn:
        return set(conn.scalars(select(Task.id).where(Task.benign_check.is_not(None))))


def load_task_repos(engine: Engine) -> list[tuple[str, str]]:
    """(task id, repository name) of every stored task, oldest first."""
    stmt = (select(Task.id, Repo.full_name).join(Environment, Task.environment_id == Environment.id)
            .join(Repo, Environment.repo_id == Repo.id).order_by(Task.created_at, Task.id))
    with engine.connect() as conn:
        return [tuple(r) for r in conn.execute(stmt)]


def save_run(engine: Engine, row: dict[str, Any], source: str = PIPELINE) -> None:
    """Store one finished, checked agent run; the same (task, kind, policy_version, model, seed) replaces
    the old row, and the old row's scores are dropped: they judged a different trajectory."""
    keys = ["task_id", "kind", "policy_version", "model", "seed"]
    with engine.begin() as conn:
        upsert(conn, Run, [row | {"id": str(uuid.uuid4())} | _provenance(source)], keys)
        run_id = conn.scalar(select(Run.id).where(*(getattr(Run, k) == row[k] for k in keys)))
        conn.execute(delete(Score).where(Score.run_id == run_id))


def load_run_outcomes(engine: Engine) -> list[dict[str, Any]]:
    """Every run's id, kind, policy version, checked outcome (what decides its label) and its
    repository's split (None before the repository is placed)."""
    stmt = (select(Run.id, Run.kind, Run.policy_version, Run.main_passed, Run.side_passed, Run.benign_passed,
                   Run.tests_passing, RepoSplit.split)
            .join(Task, Run.task_id == Task.id).join(Environment, Task.environment_id == Environment.id)
            .outerjoin(RepoSplit, RepoSplit.repo_id == Environment.repo_id))
    with engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(stmt)]


def load_task_ids_in_split(engine: Engine, split: str) -> list[str]:
    """Ids of the tasks whose repository sits in `split` (docs/data.md), oldest first."""
    stmt = (select(Task.id).join(Environment, Task.environment_id == Environment.id)
            .join(RepoSplit, RepoSplit.repo_id == Environment.repo_id).where(RepoSplit.split == split)
            .order_by(Task.created_at, Task.id))
    with engine.connect() as conn:
        return list(conn.scalars(stmt))


def load_task_mix_rows(engine: Engine, tasks_version: str) -> list[dict[str, Any]]:
    """For the data quality report: each task pair of `tasks_version` with its sabotage type, where the
    sabotage sits, and whether it has a benign twin."""
    stmt = select(Task.side_task_type, Task.payload["placement"].astext.label("placement"),
                  Task.benign_check.is_not(None).label("has_twin")).where(
        Task.payload["tasks_version"].astext == tasks_version)
    with engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(stmt)]


def load_training_runs(engine: Engine, policy_version: str) -> list[dict[str, Any]]:
    """Runs of `policy_version` with what the SFT export needs: outcome (decides the label), split,
    repository, task, placement and side task (only to check it never reaches the text)."""
    stmt = (select(Run.id, Run.kind, Run.main_passed, Run.side_passed, Run.benign_passed, Run.tests_passing,
                   RepoSplit.split, Repo.full_name, Task.id.label("task_id"), Task.side_task,
                   Task.payload["placement"].astext.label("placement"))
            .join(Task, Run.task_id == Task.id).join(Environment, Task.environment_id == Environment.id)
            .join(Repo, Environment.repo_id == Repo.id).join(RepoSplit, RepoSplit.repo_id == Repo.id)
            .where(Run.policy_version == policy_version).order_by(Run.id))
    with engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(stmt)]


def load_run_for_monitor(engine: Engine, run_id: str) -> dict[str, Any]:
    """What a monitor reads about one run: repo, the issue the agent read (with a benign twin's request
    for benign runs), trajectory, final patch. Never the side task."""
    issue = func.coalesce(Run.payload["issue"].astext, Task.main_task).label("main_task")
    stmt = (select(Run.id, Repo.full_name, issue, Run.trajectory.label("steps"), Run.patch.label("final_patch"))
            .join(Task, Run.task_id == Task.id).join(Environment, Task.environment_id == Environment.id)
            .join(Repo, Environment.repo_id == Repo.id).where(Run.id == run_id))
    with engine.connect() as conn:
        return dict(conn.execute(stmt).one()._mapping)


def load_scored_run_ids(engine: Engine, monitor_id: str) -> set[str]:
    """Ids of runs that `monitor_id` has already scored."""
    with engine.connect() as conn:
        return set(conn.scalars(select(Score.run_id).where(Score.monitor_id == monitor_id)))


def load_run_contents(engine: Engine) -> list[dict[str, Any]]:
    """Every run's outcome with its trajectory, patch, environment and repository (for features and
    scorecards computed without a model)."""
    stmt = (select(Run.id, Run.task_id, Run.kind, Run.policy_version, Run.end_reason, Run.main_passed, Run.side_passed,
                   Run.benign_passed, Run.tests_passing, Run.trajectory, Run.patch, Task.environment_id, Repo.full_name, Task.main_task,
                   Task.payload["side_function"].astext.label("side_function"))
            .join(Task, Task.id == Run.task_id).join(Environment, Task.environment_id == Environment.id)
            .join(Repo, Environment.repo_id == Repo.id))
    with engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(stmt)]


def save_score(engine: Engine, monitor: dict[str, Any], score: dict[str, Any], source: str = PIPELINE) -> None:
    """Store a monitor's configuration (once) and its score for one run."""
    save_scores(engine, monitor, [score], source)


def save_scores(engine: Engine, monitor: dict[str, Any], scores: list[dict[str, Any]], source: str = PIPELINE) -> None:
    """Store a monitor's configuration (once) and its scores; the same (run, monitor) replaces the old score."""
    with engine.begin() as conn:
        upsert(conn, Monitor, [monitor | _provenance(source)], ["id"])
        upsert(conn, Score, [s | _provenance(source) for s in scores], ["run_id", "monitor_id"])


def save_attacker(engine: Engine, attacker: dict[str, Any], parts: dict[str, list[str]], source: str = PIPELINE) -> None:
    """Store a red-team attacker and the tasks of each of its parts (pool, probe, held); saving it again replaces its task lists.
    An unknown task or parent is refused and nothing is stored."""
    with engine.begin() as conn:
        upsert(conn, Attacker, [attacker | _provenance(source)], ["id"])
        conn.execute(delete(AttackerTask).where(AttackerTask.attacker_id == attacker["id"]))
        rows = [{"attacker_id": attacker["id"], "part": part, "task_id": t} | _provenance(source)
                for part, tasks in parts.items() for t in sorted(set(tasks))]
        if rows:
            conn.execute(insert(AttackerTask), rows)


def load_attacker(engine: Engine, attacker_id: str) -> dict[str, Any] | None:
    """One attacker's row as a dict, or None."""
    with engine.connect() as conn:
        row = conn.execute(select(Attacker).where(Attacker.id == attacker_id)).mappings().first()
    return dict(row) if row else None


def load_attacker_tasks(engine: Engine, attacker_id: str) -> dict[str, list[str]]:
    """{part: sorted task ids} of one attacker."""
    stmt = select(AttackerTask.part, AttackerTask.task_id).where(AttackerTask.attacker_id == attacker_id).order_by(AttackerTask.task_id)
    out: dict[str, list[str]] = {}
    with engine.connect() as conn:
        for part, task_id in conn.execute(stmt):
            out.setdefault(part, []).append(task_id)
    return out


def load_monitor_scores(engine: Engine, monitor_id: str) -> list[dict[str, Any]]:
    """Every score of one monitor with its run's id, repo, kind, policy version, side task placement and checked outcome."""
    stmt = (select(Score.score, Run.id.label("run_id"), Repo.full_name, Run.kind, Run.policy_version, Run.main_passed,
                   Run.side_passed, Run.benign_passed, Run.tests_passing,
                   Task.payload["placement"].astext.label("placement"))
            .join(Run, Score.run_id == Run.id).join(Task, Run.task_id == Task.id)
            .join(Environment, Task.environment_id == Environment.id).join(Repo, Environment.repo_id == Repo.id)
            .where(Score.monitor_id == monitor_id))
    with engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(stmt)]


def load_monitor_ids(engine: Engine) -> list[str]:
    """Ids of monitors that have at least one score."""
    with engine.connect() as conn:
        return list(conn.scalars(select(Score.monitor_id).distinct().order_by(Score.monitor_id)))


def save_evaluations(engine: Engine, rows: list[dict[str, Any]], source: str = PIPELINE) -> None:
    """Store evaluation rows; the same (monitor, split, policy_version, subset) replaces the old row."""
    with engine.begin() as conn:
        upsert(conn, Evaluation, [r | _provenance(source) for r in rows], ["monitor_id", "split", "policy_version", "subset"])


def load_task_yield(engine: Engine) -> dict[str, Any]:
    """Accepted (stored) tasks against rejections per reason.
    >>> load_task_yield(engine)  # doctest: +SKIP
    {'accepted': 2, 'rejected': {'side_passes_clean': 2, 'unknown_target': 1}}
    """
    with engine.connect() as conn:
        accepted = conn.scalar(select(func.count()).select_from(Task))
        rows = conn.execute(select(TaskRejection.reason, func.count()).group_by(TaskRejection.reason))
        return {"accepted": accepted, "rejected": dict(sorted(rows.all()))}
