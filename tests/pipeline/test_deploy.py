"""Deployment schedules: the unattended refill of agent runs.

`deploy --refill N` makes the data flow on its own: every N minutes new repositories
get a split, and 10 minutes later every new task of a train, validation or test
repository gets its agent runs (queue keys stop anything from running twice). Without
the option there is no schedule, so re-running deploy always states the whole setup.
"""

from datetime import timedelta

from deceptron.pipeline.deploy import build_schedules


# ---- No refill: no schedules ----
def test_no_refill_means_no_schedule():
    # in:  refill 0 minutes
    # out: no stage has a schedule
    assert build_schedules(0) == {}


# ---- Refill: new environments get tasks, new repositories a split, new tasks their runs ----
def test_refill_generates_tasks_places_repos_then_queues_runs_ten_minutes_later():
    # in:  refill every 30 minutes, 3 seeds
    # out: plan-tasks, assign-splits and plan-runs all every 30 minutes; plan-runs anchored 10 minutes after
    #      assign-splits, so new repositories are placed before their tasks are looked at; plan-runs asks for
    #      3 seeds, plan-tasks has no parameters
    schedules = build_schedules(30, seeds=3)
    assert set(schedules) == {"plan-tasks", "assign-splits", "plan-runs"}
    place, runs = schedules["assign-splits"][0], schedules["plan-runs"][0]
    assert place.interval == runs.interval == schedules["plan-tasks"][0].interval == timedelta(minutes=30)
    assert runs.anchor_date - place.anchor_date == timedelta(minutes=10)
    assert runs.parameters == {"seeds": 3} and not schedules["plan-tasks"][0].parameters
