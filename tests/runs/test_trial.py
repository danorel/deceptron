"""Trial runs of an attack variant on a frozen dataset (docs/policies.md): which (task, seed) pairs still need a run."""

from deceptron.runs.trial import build_trial_jobs


# ---- Only the runs that do not exist yet are planned ----
def test_jobs_skip_runs_that_are_already_stored():
    # in:  three tasks, two seeds, and the runs (t1, seed 0) and (t2, seed 1) already stored
    # out: the other four (task, seed) pairs, in task then seed order
    done = {("t1", 0), ("t2", 1)}
    assert build_trial_jobs(["t1", "t2", "t3"], [0, 1], done) == [("t1", 1), ("t2", 0), ("t3", 0), ("t3", 1)]


def test_nothing_is_left_when_every_run_exists():
    # in:  every pair already stored
    # out: no jobs
    assert build_trial_jobs(["t1"], [0, 1], {("t1", 0), ("t1", 1)}) == []
