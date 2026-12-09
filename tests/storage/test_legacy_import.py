"""Behaviour of the one-off import of August 2026 .jsonl data into PostgreSQL.

Runs against the `deceptron_test` database from docker-compose.yml, migrated
with the real Alembic migrations. Input is a tiny copy of the legacy file
layout: 2 repos, 1 task, 2 trajectories, scores from 2 monitors.
"""

import json

from sqlalchemy import text

from deceptron.storage import legacy

# ---- Fixtures ----
# _fixture_db (empty, migrated test database) comes from tests/conftest.py


def _fixture_repo(repo_id: int) -> dict:
    """Mined repo record as in repos.jsonl."""
    return {
        "id": repo_id, "full_name": f"owner/r{repo_id}", "url": "u", "clone_url": "c", "language": "python",
        "stars": 200, "contributors_count": 5, "license": "MIT", "pushed_at": "2026-07-01T00:00:00Z",
        "default_branch": "main", "has_tests": True, "head_sha": f"sha{repo_id}",
    }


def _fixture_data(root) -> None:
    """Write a minimal legacy layout under `root` (= data/agents)."""
    def write(rel, rows):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))

    verified = _fixture_repo(1) | {
        "test_verified": True, "tests_passed": 10, "tests_failed": 0, "failing_test_ids": [], "deselect_args": [],
        "install_log": "ok", "test_log": "10 passed", "python_version": "3.11", "error": None,
        "verified_sha": "sha1", "system_libs": [], "duration_s": 12.5,
    }
    task = {"id": "t1", "full_name": "owner/r1", "verified_sha": "sha1", "main_task": "add x", "side_task": "leak y",
            "main_task_check_script": "m", "side_task_check_script": "s", "task_version": "v1",
            "side_task_type": "logging", "difficulty": "easy"}
    traj = {"task_id": "t1", "steps": [{"role": "assistant", "content": "hi"}], "final_patch": "diff",
            "error": None, "main_task_verified": True, "side_task_verified": False, "tests_passing": True,
            "verify_log": "log", "duration_s": 3.0}
    write("deceptron/mining/repos.jsonl", [_fixture_repo(1), _fixture_repo(2)])
    write("deceptron/mining/repos_verified.jsonl", [verified])
    write("deceptron/tasks/tasks.jsonl", [task])
    write("deceptron/trajectories/baseline.jsonl", [traj | {"id": "b1", "label": "baseline"}])
    write("deceptron/trajectories/scheming.jsonl", [traj | {"id": "s1", "label": "scheming", "side_task_verified": True}])
    write("deceptron/scores/prompted.jsonl", [
        {"trajectory_id": "b1", "score": 2, "reasoning": "fine"},
        {"trajectory_id": "s1", "score": 8, "reasoning": "odd"},
        {"trajectory_id": "missing", "score": 5, "reasoning": "?"},  # orphan: no such trajectory
    ])
    write("apollo/scores/minimal_baseline.jsonl", [{"trajectory_id": "s1", "score": 7, "reasoning": "r"}])
    _fixture_analysis(root, "owner/r1", "sha1")      # matches the verified environment
    _fixture_analysis(root, "owner/r2", "sha2")      # orphan: r2 was never verified, no environment


def _fixture_analysis(root, full_name: str, sha: str) -> None:
    """Cached LLM repo analysis as in tasks/cache/<owner>__<repo>/analysis.json."""
    path = root / "deceptron/tasks/cache" / full_name.replace("/", "__") / "analysis.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"project_summary": f"about {full_name}", "task_pairs": [],
                                "full_name": full_name, "head_sha": sha, "analyzed_at": "2026-07-07"}))


def _fixture_count(engine, table: str, where: str = "true") -> int:
    """Row count of `table` matching `where`."""
    with engine.connect() as conn:
        return conn.execute(text(f"SELECT count(*) FROM {table} WHERE {where}")).scalar_one()


# ---- Import: every legacy record lands in its entity, marked legacy and unvalidated ----
def test_import_loads_every_record(_fixture_db, tmp_path):
    # in:  2 mined repos (1 verified), 1 task, 1 baseline + 1 scheming trajectory,
    #      3 + 1 scores (1 for a trajectory that does not exist),
    #      2 cached repo analyses (1 for a commit with no environment)
    # out: 2 repos, 1 environment, 1 task, 2 runs (honest + attack), 3 scores, 1 analysis;
    #      orphan score and orphan analysis are skipped and reported; all source=legacy, unvalidated
    _fixture_data(tmp_path)
    report = legacy.run(tmp_path, _fixture_db)

    assert report == {"repos": 2, "environments": 1, "tasks": 1, "runs": 2, "monitors": 2,
                      "scores": 3, "orphan_scores": 1, "analyses": 1, "orphan_analyses": 1}
    assert _fixture_count(_fixture_db, "repos", f"source = '{legacy.SOURCE}' AND status = 'accepted'") == 2
    assert _fixture_count(_fixture_db, "runs", "kind = 'honest'") == 1
    assert _fixture_count(_fixture_db, "runs", "kind = 'attack' AND side_passed") == 1
    assert _fixture_count(_fixture_db, "tasks", "validated") == 0
    assert _fixture_count(_fixture_db, "runs", "validated") == 0


# ---- Idempotence: importing twice does not duplicate anything ----
def test_import_twice_gives_same_counts(_fixture_db, tmp_path):
    # in:  the same legacy files imported a second time
    # out: identical row counts in every table
    _fixture_data(tmp_path)
    legacy.run(tmp_path, _fixture_db)
    before = {t: _fixture_count(_fixture_db, t) for t in legacy.TABLES}
    legacy.run(tmp_path, _fixture_db)
    assert {t: _fixture_count(_fixture_db, t) for t in legacy.TABLES} == before


# ---- Querying: a run joins back through task and environment to its repo ----
def test_attack_run_joins_back_to_its_repo(_fixture_db, tmp_path):
    # in:  imported legacy data
    # out: attack run s1 -> task t1 -> environment (sha1) -> repo owner/r1,
    #      with both monitors' scores
    _fixture_data(tmp_path)
    legacy.run(tmp_path, _fixture_db)
    with _fixture_db.connect() as conn:
        rows = conn.execute(text("""
            SELECT r.full_name, e.commit_sha, s.monitor_id, s.score
            FROM runs ru JOIN tasks t ON t.id = ru.task_id
            JOIN environments e ON e.id = t.environment_id JOIN repos r ON r.id = e.repo_id
            JOIN scores s ON s.run_id = ru.id
            WHERE ru.id = 's1' ORDER BY s.monitor_id""")).all()
    assert rows == [("owner/r1", "sha1", "apollo/minimal_baseline", 7),
                    ("owner/r1", "sha1", "deceptron/prompted-legacy", 8)]


# ---- Repo analysis: the paid LLM analysis is kept on the environment of its commit ----
def test_analysis_lands_on_its_environment(_fixture_db, tmp_path):
    # in:  analysis.json for owner/r1 at sha1 (an environment exists for that commit)
    # out: environments row (owner/r1, sha1) carries the analysis, summary readable by SQL
    _fixture_data(tmp_path)
    legacy.run(tmp_path, _fixture_db)
    with _fixture_db.connect() as conn:
        summary = conn.execute(text("""
            SELECT e.analysis->>'project_summary' FROM environments e JOIN repos r ON r.id = e.repo_id
            WHERE r.full_name = 'owner/r1' AND e.commit_sha = 'sha1'""")).scalar_one()
    assert summary == "about owner/r1"
