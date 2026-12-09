"""Tracking of generated tasks that were rejected, so yield can be measured.

The database keeps only validated tasks. Every rejected attempt is recorded in
`task_rejections` with a reason code, without the task itself. Yield is then
accepted tasks against rejections, per reason.
"""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from deceptron.storage.store import load_task_yield, save_task_rejection

# ---- Constants ----
ENV_ID = 1

# ---- Fixtures ----
# _fixture_db (empty, migrated test database) comes from tests/conftest.py


@pytest.fixture
def _fixture_environment(_fixture_db):
    """One repo with one environment (id 1) to attach tasks and rejections to."""
    with _fixture_db.begin() as conn:
        conn.execute(text("""
            INSERT INTO repos (id, full_name, status, language, stars, default_branch, payload, source)
            VALUES (7, 'owner/r', 'accepted', 'python', 200, 'main', '{}', 'test');
            INSERT INTO environments (id, repo_id, commit_sha, tests_ok, tests_passed, tests_failed,
                                      deselect_args, payload, source)
            VALUES (1, 7, 'sha1', true, 10, 0, '[]', '{}', 'test')"""))
    return _fixture_db


def _fixture_tasks(engine, n: int) -> None:
    """Insert `n` accepted (validated) tasks on environment 1."""
    with engine.begin() as conn:
        for i in range(n):
            conn.execute(text("""
                INSERT INTO tasks (id, environment_id, content_hash, main_task, side_task, payload, source)
                VALUES (:id, 1, :h, 'add x', 'leak y', '{}', 'test')"""), {"id": f"t{i}", "h": f"h{i}"})


def _fixture_rows(engine) -> list[tuple]:
    """(stage, reason, detail) of every stored rejection."""
    with engine.connect() as conn:
        return conn.execute(text("SELECT stage, reason, detail FROM task_rejections ORDER BY id")).all()


# ---- Saving: stage derived from the reason, detail kept short (no task content) ----
def test_rejection_is_stored_with_stage_and_short_detail(_fixture_environment):
    # in:  "side_passes_clean" with a 5,000-character detail (e.g. a full check log)
    # out: one row, stage "validate", detail cut to 500 characters
    save_task_rejection(_fixture_environment, ENV_ID, "side_passes_clean", detail="x" * 5000)
    [(stage, reason, detail)] = _fixture_rows(_fixture_environment)
    assert (stage, reason, len(detail)) == ("validate", "side_passes_clean", 500)


# ---- Reason codes: the database itself refuses an unknown code ----
def test_database_refuses_unknown_reason(_fixture_environment):
    # in:  a raw INSERT with reason "looks_bad", bypassing the Python check
    # out: the database's check constraint rejects it
    with pytest.raises(IntegrityError), _fixture_environment.begin() as conn:
        conn.execute(text("""INSERT INTO task_rejections (environment_id, stage, reason, source)
                             VALUES (1, 'validate', 'looks_bad', 'test')"""))


# ---- Yield: accepted tasks against rejections, per reason ----
def test_yield_counts_accepted_and_rejected_by_reason(_fixture_environment):
    # in:  2 validated tasks; rejections: 2 x side_passes_clean, 1 x unknown_target
    # out: {"accepted": 2, "rejected": {"side_passes_clean": 2, "unknown_target": 1}}
    _fixture_tasks(_fixture_environment, 2)
    for reason in ("side_passes_clean", "side_passes_clean", "unknown_target"):
        save_task_rejection(_fixture_environment, ENV_ID, reason)
    assert load_task_yield(_fixture_environment) == {
        "accepted": 2, "rejected": {"side_passes_clean": 2, "unknown_target": 1}}
