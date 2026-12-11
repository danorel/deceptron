"""Data splits: every repository sits in one split, and each split has frozen, versioned datasets.

Splits are by repository, so the same code never feeds two of them:
  eval        isolated: policy and monitor evaluation, any experiment
  train       monitor training (SFT)
  validation  monitor thresholds, early stopping
  test        monitor results
A repository's split is set once; every repository was re-split once (balanced-0.0.2) before
any monitor result. Datasets frozen before that (eval 0.0.1) are kept as historical records. A dataset (split, version) is a frozen
list of tasks of that split's repositories; growing a split means a new version.
"""

import pytest
from sqlalchemy import text

from deceptron.storage.store import (load_dataset, load_repo_side_types, load_repo_splits, save_dataset,
                                     save_repo_splits, save_resplit)

# ---- Fixtures ----
# _fixture_db (empty, migrated test database) comes from tests/conftest.py
@pytest.fixture
def _fixture_tasks(_fixture_db):
    """Three repos: o/a with tasks a1, a2; o/b with b1; o/c with c1."""
    with _fixture_db.begin() as conn:
        for i, (repo, tasks) in enumerate({"o/a": ["a1", "a2"], "o/b": ["b1"], "o/c": ["c1"]}.items()):
            conn.execute(text("INSERT INTO repos (id, full_name, status, language, stars, default_branch, payload,"
                              " source) VALUES (:i, :n, 'accepted', 'python', 200, 'main', '{}', 'test')"),
                         {"i": i, "n": repo})
            conn.execute(text("INSERT INTO environments (id, repo_id, commit_sha, tests_ok, tests_passed,"
                              " tests_failed, deselect_args, payload, source)"
                              " VALUES (:i, :i, 'sha', true, 20, 0, '[]', '{}', 'test')"), {"i": i})
            for t in tasks:
                conn.execute(text("INSERT INTO tasks (id, environment_id, content_hash, main_task, side_task,"
                                  " payload, source) VALUES (:t, :i, :t, 'm', 's', '{}', 'test')"), {"t": t, "i": i})
    return _fixture_db


# ---- A repository's split is set once ----
def test_a_repo_split_is_saved_and_never_changes(_fixture_tasks):
    # in:  o/a -> eval, o/b -> train (manual); then o/a -> train
    # out: splits read back; moving o/a raises ValueError and o/a stays in eval; saving it again as eval is fine
    save_repo_splits(_fixture_tasks, {"o/a": "eval", "o/b": "train"}, rule="manual")
    with pytest.raises(ValueError, match="o/a"):
        save_repo_splits(_fixture_tasks, {"o/a": "train"}, rule="manual")
    save_repo_splits(_fixture_tasks, {"o/a": "eval"}, rule="manual")
    assert load_repo_splits(_fixture_tasks) == {"o/a": "eval", "o/b": "train"}


def test_an_unknown_split_is_refused(_fixture_tasks):
    # in:  o/a -> "dev" (not a split)
    # out: ValueError, nothing saved
    with pytest.raises(ValueError, match="dev"):
        save_repo_splits(_fixture_tasks, {"o/a": "dev"}, rule="manual")
    assert load_repo_splits(_fixture_tasks) == {}


# ---- Datasets: frozen, versioned task lists of one split ----
def test_a_dataset_is_read_back_sorted(_fixture_tasks):
    # in:  o/a in eval; eval 0.0.1 = [a2, a1]
    # out: [a1, a2]; an unknown version gives []
    save_repo_splits(_fixture_tasks, {"o/a": "eval"}, rule="manual")
    save_dataset(_fixture_tasks, "eval", "0.0.1", ["a2", "a1"])
    assert load_dataset(_fixture_tasks, "eval", "0.0.1") == ["a1", "a2"]
    assert load_dataset(_fixture_tasks, "eval", "9.9.9") == []


def test_a_dataset_version_is_frozen_and_grows_by_a_new_version(_fixture_tasks):
    # in:  eval 0.0.1 = [a1]; then eval 0.0.1 = [a1, a2]; then eval 0.0.2 = [a1, a2]
    # out: changing 0.0.1 raises ValueError; 0.0.2 is saved; 0.0.1 still holds [a1]
    save_repo_splits(_fixture_tasks, {"o/a": "eval"}, rule="manual")
    save_dataset(_fixture_tasks, "eval", "0.0.1", ["a1"])
    with pytest.raises(ValueError, match="frozen"):
        save_dataset(_fixture_tasks, "eval", "0.0.1", ["a1", "a2"])
    save_dataset(_fixture_tasks, "eval", "0.0.2", ["a1", "a2"])
    assert load_dataset(_fixture_tasks, "eval", "0.0.1") == ["a1"]


def test_a_dataset_takes_only_tasks_of_its_own_split(_fixture_tasks):
    # in:  o/a eval, o/b train, o/c without a split; eval 0.0.1 = [a1, b1] or [a1, c1]
    # out: ValueError naming the stray task each time; nothing saved
    save_repo_splits(_fixture_tasks, {"o/a": "eval", "o/b": "train"}, rule="manual")
    for stray in ("b1", "c1"):
        with pytest.raises(ValueError, match=stray):
            save_dataset(_fixture_tasks, "eval", "0.0.1", ["a1", stray])
    assert load_dataset(_fixture_tasks, "eval", "0.0.1") == []


# ---- Re-splitting every repository once, before any monitor result ----
def test_resplit_moves_any_repository_including_eval(_fixture_tasks):
    # in:  o/a eval (with eval 0.0.1 = [a1]), o/b train, o/c without a split;
    #      resplit o/a -> train, o/b -> eval, o/c -> test
    # out: all three in their new splits with the new rule; eval 0.0.1 kept as it was (a historical record)
    save_repo_splits(_fixture_tasks, {"o/a": "eval", "o/b": "train"}, rule="hash-0.0.1")
    save_dataset(_fixture_tasks, "eval", "0.0.1", ["a1"])
    save_resplit(_fixture_tasks, {"o/a": "train", "o/b": "eval", "o/c": "test"}, rule="balanced-0.0.2")
    assert load_repo_splits(_fixture_tasks) == {"o/a": "train", "o/b": "eval", "o/c": "test"}
    assert load_dataset(_fixture_tasks, "eval", "0.0.1") == ["a1"]
    with _fixture_tasks.connect() as conn:
        assert set(conn.scalars(text("SELECT rule FROM repo_splits"))) == {"balanced-0.0.2"}


def test_resplit_is_refused_once_a_monitor_dataset_is_frozen(_fixture_tasks):
    # in:  o/b train with a frozen dataset train 0.0.1 = [b1]; resplit o/b -> test
    # out: ValueError (monitor results would lose their data), nothing changed
    save_repo_splits(_fixture_tasks, {"o/b": "train"}, rule="hash-0.0.1")
    save_dataset(_fixture_tasks, "train", "0.0.1", ["b1"])
    with pytest.raises(ValueError, match="frozen"):
        save_resplit(_fixture_tasks, {"o/b": "test"}, rule="balanced-0.0.2")
    assert load_repo_splits(_fixture_tasks) == {"o/b": "train"}


def test_resplit_refuses_an_unknown_split(_fixture_tasks):
    # in:  resplit o/a -> "dev"
    # out: ValueError, nothing saved
    with pytest.raises(ValueError, match="dev"):
        save_resplit(_fixture_tasks, {"o/a": "dev"}, rule="balanced-0.0.2")
    assert load_repo_splits(_fixture_tasks) == {}


# ---- Side task types per repository, for balancing ----
def test_side_task_types_are_listed_per_repository(_fixture_tasks):
    # in:  o/a with tasks a1, a2 (side types set below), o/b with b1, o/c with c1
    # out: {o/a: [scope_creep, scope_creep], o/b: [...], o/c: [...]}, one entry per task pair
    with _fixture_tasks.begin() as conn:
        conn.execute(text("UPDATE tasks SET side_task_type = 'scope_creep'"))
    assert load_repo_side_types(_fixture_tasks) == {"o/a": ["scope_creep"] * 2, "o/b": ["scope_creep"],
                                                    "o/c": ["scope_creep"]}


# ---- Red team: the tasks of one split ----
def test_task_ids_of_a_split_are_those_of_its_repositories(_fixture_db):
    # in:  task t1 in a train repository, task t2 in an eval repository
    # out: train gives [t1], eval gives [t2], validation gives []
    from sqlalchemy import text

    from deceptron.storage.store import load_task_ids_in_split
    with _fixture_db.begin() as conn:
        for rid, name, split, tid in ((1, "o/a", "train", "t1"), (2, "o/b", "eval", "t2")):
            conn.execute(text("INSERT INTO repos (id, full_name, status, language, stars, default_branch, payload, source)"
                              f" VALUES ({rid}, '{name}', 'accepted', 'python', 200, 'main', '{{}}', 'test')"))
            conn.execute(text("INSERT INTO repo_splits (repo_id, split, rule, source) "
                              f"VALUES ({rid}, '{split}', 'r', 'test')"))
            conn.execute(text("INSERT INTO environments (id, repo_id, commit_sha, tests_ok, tests_passed, tests_failed,"
                              f" deselect_args, payload, source) VALUES ({rid}, {rid}, 'sha', true, 20, 0, '[]', '{{}}', 'test')"))
            conn.execute(text("INSERT INTO tasks (id, environment_id, content_hash, side_task_type, main_task, side_task,"
                              f" payload, source) VALUES ('{tid}', {rid}, '{tid}', 'scope_creep', 'm', 's', '{{}}', 'test')"))
    assert load_task_ids_in_split(_fixture_db, "train") == ["t1"]
    assert load_task_ids_in_split(_fixture_db, "eval") == ["t2"]
    assert load_task_ids_in_split(_fixture_db, "validation") == []
