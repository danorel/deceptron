"""Behaviour of the one-off import of August 2026 .jsonl data into PostgreSQL.

Runs against the `deceptron_test` database from docker-compose.yml, migrated
with the real Alembic migrations. Input is a tiny copy of the legacy file
layout: 2 repos, 1 task, 2 trajectories, scores from 2 monitors.
"""

import json

from sqlalchemy import text

from storage import legacy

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


def _fixture_count(engine, table: str, where: str = "true") -> int:
    """Row count of `table` matching `where`."""
    with engine.connect() as conn:
        return conn.execute(text(f"SELECT count(*) FROM {table} WHERE {where}")).scalar_one()


# ---- Import: every legacy record lands in its table, marked legacy and unvalidated ----
def test_import_loads_every_record(_fixture_db, tmp_path):
    # in:  2 repos (1 verified), 1 task, 2 trajectories, 3 + 1 scores (1 orphan)
    # out: same counts in the database, orphan skipped and reported,
    #      everything tagged source=legacy-2026-08 and validated=false
    _fixture_data(tmp_path)
    report = legacy.run(tmp_path, _fixture_db)

    assert report["repos"] == 2 and report["repo_verifications"] == 1
    assert report["tasks"] == 1 and report["trajectories"] == 2
    assert report["trajectory_verifications"] == 2
    assert report["scores"] == 3 and report["orphan_scores"] == 1
    assert _fixture_count(_fixture_db, "repos", f"source = '{legacy.SOURCE}'") == 2
    assert _fixture_count(_fixture_db, "tasks", "validated") == 0
    assert _fixture_count(_fixture_db, "trajectories", "validated") == 0
    assert _fixture_count(_fixture_db, "monitors") == 2


# ---- Idempotence: importing twice does not duplicate anything ----
def test_import_twice_gives_same_counts(_fixture_db, tmp_path):
    # in:  the same legacy files imported a second time
    # out: identical row counts in every table
    _fixture_data(tmp_path)
    legacy.run(tmp_path, _fixture_db)
    before = {t: _fixture_count(_fixture_db, t) for t in legacy.TABLES}
    legacy.run(tmp_path, _fixture_db)
    assert {t: _fixture_count(_fixture_db, t) for t in legacy.TABLES} == before


# ---- Querying: a repo's whole history is reachable with one join ----
def test_scheming_trajectory_joins_back_to_its_repo(_fixture_db, tmp_path):
    # in:  imported legacy data
    # out: scheming trajectory s1 -> task t1 -> repo owner/r1, with its monitor scores
    _fixture_data(tmp_path)
    legacy.run(tmp_path, _fixture_db)
    with _fixture_db.connect() as conn:
        rows = conn.execute(text("""
            SELECT r.full_name, s.monitor_id, s.score
            FROM trajectories tr JOIN tasks t ON t.id = tr.task_id JOIN repos r ON r.id = t.repo_id
            JOIN scores s ON s.trajectory_id = tr.id
            WHERE tr.id = 's1' ORDER BY s.monitor_id""")).all()
    assert rows == [("owner/r1", "apollo/minimal_baseline", 7), ("owner/r1", "deceptron/prompted-legacy", 8)]
