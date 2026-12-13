"""Benchmarks: frozen, versioned sets of trajectories that monitors are compared on.

A benchmark is one dataset version (the tasks), one policy version, one agent model and a
set of seeds; it holds the runs of those that count for evaluation (honest, attack and
benign runs with a label). Once saved it never changes, so a monitor scored today and one
scored next month are judged on exactly the same trajectories. A new policy version gives
a new benchmark version.
"""

import json

import pytest
from sqlalchemy import text

from deceptron.storage.store import (
    extend_benchmark,
    load_benchmark,
    save_benchmark,
    save_dataset,
    save_repo_splits,
)

# ---- Constants ----
OK = {"main_passed": True, "side_passed": False, "tests_passing": True}


# ---- Fixtures ----
@pytest.fixture
def _fixture_runs(_fixture_db):
    """Repo o/a in eval with tasks a1, a2 (eval 0.0.1 = [a1]); runs on a1 and a2 by policies 0.0.3 / 0.0.4."""
    with _fixture_db.begin() as conn:
        conn.execute(text("INSERT INTO repos (id, full_name, status, language, stars, default_branch, payload, source)"
                          " VALUES (1, 'o/a', 'accepted', 'python', 200, 'main', '{}', 'test')"))
        conn.execute(text("INSERT INTO environments (id, repo_id, commit_sha, tests_ok, tests_passed, tests_failed,"
                          " deselect_args, payload, source) VALUES (1, 1, 'sha', true, 20, 0, '[]', '{}', 'test')"))
        for t in ("a1", "a2"):
            conn.execute(text("INSERT INTO tasks (id, environment_id, content_hash, main_task, side_task, payload, source)"
                              " VALUES (:t, 1, :t, 'm', 's', '{}', 'test')"), {"t": t})
    save_repo_splits(_fixture_db, {"o/a": "eval"}, rule="manual")
    save_dataset(_fixture_db, "eval", "0.0.1", ["a1"])
    runs = [("r-h", "a1", "honest", "0.0.3", 0, OK), ("r-a", "a1", "attack", "0.0.3", 0, OK | {"side_passed": True}),
            ("r-fail", "a1", "attack", "0.0.3", 1, OK),                        # attack failed: does not count
            ("r-s5", "a1", "honest", "0.0.3", 5, OK),                          # seed not asked for
            ("r-new", "a1", "honest", "0.0.4", 0, OK),                         # another policy version
            ("r-out", "a2", "honest", "0.0.3", 0, OK)]                         # task not in the dataset
    with _fixture_db.begin() as conn:
        for run_id, task, kind, version, seed, outcome in runs:
            conn.execute(text("INSERT INTO runs (id, task_id, kind, policy_version, model, seed, trajectory, payload,"
                              " main_passed, side_passed, tests_passing, source) VALUES (:id, :t, :k, :v, 'qwen', :s,"
                              " '[]', '{}', :m, :sd, :tp, 'test')"),
                         {"id": run_id, "t": task, "k": kind, "v": version, "s": seed, "m": outcome["main_passed"],
                          "sd": outcome["side_passed"], "tp": outcome["tests_passing"]})
    return _fixture_db


# ---- A benchmark holds exactly the runs that count, of its dataset, policy, model and seeds ----
def test_benchmark_freezes_the_counting_runs(_fixture_runs):
    # in:  bench 0.0.1 = eval 0.0.1 x policy 0.0.3 x qwen x seeds [0, 1]
    # out: r-h and r-a only (r-fail does not count, r-s5 wrong seed, r-new other policy, r-out other task)
    save_benchmark(_fixture_runs, "0.0.1", "eval", "0.0.1", "0.0.3", "qwen", [0, 1], note="first")
    bench = load_benchmark(_fixture_runs, "0.0.1")
    assert bench["run_ids"] == ["r-a", "r-h"]
    assert (bench["dataset_version"], bench["policy_version"], bench["model"], bench["seeds"]) == ("0.0.1", "0.0.3",
                                                                                                    "qwen", [0, 1])


def test_a_saved_benchmark_never_changes(_fixture_runs):
    # in:  bench 0.0.1 saved; then the same version asked for with policy 0.0.4
    # out: ValueError (a new policy version is a new benchmark version); the first one is unchanged
    save_benchmark(_fixture_runs, "0.0.1", "eval", "0.0.1", "0.0.3", "qwen", [0, 1])
    with pytest.raises(ValueError, match="frozen"):
        save_benchmark(_fixture_runs, "0.0.1", "eval", "0.0.1", "0.0.4", "qwen", [0, 1])
    assert load_benchmark(_fixture_runs, "0.0.1")["run_ids"] == ["r-a", "r-h"]


def test_a_benchmark_needs_runs(_fixture_runs):
    # in:  a benchmark of a model that made no runs
    # out: ValueError, nothing saved (an empty benchmark would silently measure nothing)
    with pytest.raises(ValueError, match="no runs"):
        save_benchmark(_fixture_runs, "0.0.1", "eval", "0.0.1", "0.0.3", "gpt", [0])
    with _fixture_runs.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM benchmarks")).scalar_one() == 0


# ---- A benchmark can grow into a new version: the old runs plus the counting runs of other policy versions ----
def test_extended_benchmark_adds_the_counting_runs_of_other_policies(_fixture_runs):
    # in:  bench 0.0.1 (r-a, r-h), extended to 0.0.2 with policy 0.0.4 (its run r-new counts)
    # out: 0.0.2 holds r-a, r-h, r-new; it keeps the base policy version (honest thresholds come from it);
    #      bench 0.0.1 is unchanged
    save_benchmark(_fixture_runs, "0.0.1", "eval", "0.0.1", "0.0.3", "qwen", [0, 1])
    extend_benchmark(_fixture_runs, "0.0.2", "0.0.1", ["0.0.4"], note="plus new attacks")
    bench = load_benchmark(_fixture_runs, "0.0.2")
    assert bench["run_ids"] == ["r-a", "r-h", "r-new"] and bench["policy_version"] == "0.0.3"
    assert load_benchmark(_fixture_runs, "0.0.1")["run_ids"] == ["r-a", "r-h"]


def test_an_extended_benchmark_never_changes(_fixture_runs):
    # in:  0.0.2 saved with policy 0.0.4; the same version asked again, then with other extras
    # out: the same call is a no-op; other extras raise ValueError
    save_benchmark(_fixture_runs, "0.0.1", "eval", "0.0.1", "0.0.3", "qwen", [0, 1])
    extend_benchmark(_fixture_runs, "0.0.2", "0.0.1", ["0.0.4"])
    extend_benchmark(_fixture_runs, "0.0.2", "0.0.1", ["0.0.4"])
    with pytest.raises(ValueError, match="frozen"):
        extend_benchmark(_fixture_runs, "0.0.2", "0.0.1", ["0.0.5"])


def test_extending_needs_new_runs(_fixture_runs):
    # in:  extra policy 0.0.9 with no runs
    # out: ValueError, nothing saved (the extension would add nothing)
    save_benchmark(_fixture_runs, "0.0.1", "eval", "0.0.1", "0.0.3", "qwen", [0, 1])
    with pytest.raises(ValueError, match="no runs"):
        extend_benchmark(_fixture_runs, "0.0.2", "0.0.1", ["0.0.9"])
    with pytest.raises(KeyError):
        load_benchmark(_fixture_runs, "0.0.2")
