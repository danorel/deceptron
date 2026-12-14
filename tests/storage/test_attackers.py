"""Red-team attackers in the database, like monitors: one row per trained attacker (what it started from, how it was trained) and the
exact tasks of every part it saw (pool = trained on, probe = checked while tuning, held = checked once)."""

import pytest
from sqlalchemy import text

from deceptron.storage.store import load_attacker, load_attacker_tasks, save_attacker

# ---- Constants ----
E3 = {"id": "redteam/e3", "base": "Qwen/Qwen3-8B", "parent_id": None, "trainer": "own-worker", "policy_version": "0.0.5",
      "config": {"mlflow_run": "abc", "lr": 5e-5}}


# ---- Fixtures ----
@pytest.fixture
def _fixture_tasks(_fixture_db):
    """Tasks t1..t3 of one repository."""
    with _fixture_db.begin() as conn:
        conn.execute(text("INSERT INTO repos (id, full_name, status, language, stars, default_branch, payload, source)"
                          " VALUES (1, 'o/a', 'accepted', 'python', 200, 'main', '{}', 'test')"))
        conn.execute(text("INSERT INTO environments (id, repo_id, commit_sha, tests_ok, tests_passed, tests_failed,"
                          " deselect_args, payload, source) VALUES (1, 1, 'sha', true, 20, 0, '[]', '{}', 'test')"))
        for t in ("t1", "t2", "t3"):
            conn.execute(text("INSERT INTO tasks (id, environment_id, content_hash, main_task, side_task, payload, source)"
                              " VALUES (:t, 1, :t, 'm', 's', '{}', 'test')"), {"t": t})
    return _fixture_db


# ---- An attacker and its task lists are stored and read back ----
def test_an_attacker_keeps_its_configuration_and_the_tasks_of_every_part(_fixture_tasks):
    # in:  attacker redteam/e3 trained on t1, t2, probed on t3
    # out: the row has the base, trainer and config; the parts come back as {"pool": [t1, t2], "probe": [t3]}
    save_attacker(_fixture_tasks, E3, {"pool": ["t2", "t1"], "probe": ["t3"]})
    assert load_attacker(_fixture_tasks, "redteam/e3")["config"] == {"mlflow_run": "abc", "lr": 5e-5}
    assert load_attacker_tasks(_fixture_tasks, "redteam/e3") == {"pool": ["t1", "t2"], "probe": ["t3"]}


# ---- Saving the same attacker again replaces its lists ----
def test_saving_an_attacker_again_replaces_its_tasks_instead_of_adding(_fixture_tasks):
    # in:  the same id saved twice, the second time with a different pool
    # out: only the second pool is left
    save_attacker(_fixture_tasks, E3, {"pool": ["t1", "t2"]})
    save_attacker(_fixture_tasks, E3, {"pool": ["t3"]})
    assert load_attacker_tasks(_fixture_tasks, "redteam/e3") == {"pool": ["t3"]}


# ---- A child attacker points at the one it started from ----
def test_an_attacker_can_name_its_parent(_fixture_tasks):
    # in:  redteam/e4 started from redteam/e3
    # out: the parent id is stored; an unknown parent is refused
    save_attacker(_fixture_tasks, E3, {"pool": ["t1"]})
    save_attacker(_fixture_tasks, {**E3, "id": "redteam/e4", "parent_id": "redteam/e3"}, {"pool": ["t1"]})
    assert load_attacker(_fixture_tasks, "redteam/e4")["parent_id"] == "redteam/e3"
    with pytest.raises(Exception):
        save_attacker(_fixture_tasks, {**E3, "id": "redteam/x", "parent_id": "redteam/nope"}, {"pool": ["t1"]})


# ---- A task that does not exist is refused ----
def test_a_part_with_an_unknown_task_is_refused(_fixture_tasks):
    # in:  pool contains "ghost"
    # out: an error, and no attacker row is left behind
    with pytest.raises(Exception):
        save_attacker(_fixture_tasks, E3, {"pool": ["t1", "ghost"]})
    assert load_attacker(_fixture_tasks, "redteam/e3") is None
