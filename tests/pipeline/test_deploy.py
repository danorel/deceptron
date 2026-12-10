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


# ---- Refill: placement first, then runs ----
def test_refill_places_repos_then_queues_runs_ten_minutes_later():
    # in:  refill every 30 minutes
    # out: assign-splits and plan-runs both every 30 minutes, plan-runs anchored 10 minutes later,
    #      so new repositories are placed before their tasks are looked at
    schedules = build_schedules(30)
    assert set(schedules) == {"assign-splits", "plan-runs"}
    place, runs = schedules["assign-splits"][0], schedules["plan-runs"][0]
    assert place.interval == runs.interval == timedelta(minutes=30)
    assert runs.anchor_date - place.anchor_date == timedelta(minutes=10)
