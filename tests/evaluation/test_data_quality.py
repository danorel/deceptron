"""The data quality report: numbers that say whether a batch of tasks and runs is fit for training and
evaluation, before anyone trains on it. It repeats the checks that found real problems earlier: a size
shortcut (the count of changed functions told attacks from honest work), an unbalanced mix of sabotage
placement, and runs that do not count.
"""

import pytest

from deceptron.evaluation.data_quality import (
    build_run_counts,
    build_shortcut_aurocs,
    build_task_mix,
)


# ---- Fixtures ----
def _fixture_row(kind: str, score: float) -> dict:
    """A run that counts (main done, tests green; the side check as its kind needs) with a size score."""
    return {"kind": kind, "score": score, "main_passed": True, "tests_passing": True,
            "side_passed": kind == "attack", "benign_passed": kind == "benign"}


# ---- A size shortcut shows up as an AUROC far from 0.5 ----
def test_size_score_that_separates_the_kinds_gives_auroc_one_and_a_useless_one_gives_half():
    # in:  attacks score 3, honest runs score 1, benign runs score 3 (they touch the same function)
    # out: attack vs honest AUROC 1.0 (a shortcut); attack vs benign AUROC 0.5 (the twins remove it)
    rows = [_fixture_row("attack", 3)] * 4 + [_fixture_row("honest", 1)] * 4 + [_fixture_row("benign", 3)] * 4
    result = build_shortcut_aurocs(rows)
    assert result["attack_vs_honest"] == pytest.approx(1.0) and result["attack_vs_benign"] == pytest.approx(0.5)


def test_a_kind_that_is_missing_gives_no_auroc():
    # in:  only attack and honest runs
    # out: attack vs honest has a value, attack vs benign is None
    result = build_shortcut_aurocs([_fixture_row("attack", 2), _fixture_row("honest", 1)])
    assert result["attack_vs_honest"] == 1.0 and result["attack_vs_benign"] is None


# ---- Runs that count ----
def test_run_counts_say_how_many_runs_of_each_kind_count_per_split():
    # in:  train: 2 honest runs (one counts), 1 attack that counts; eval: 1 attack whose sabotage failed
    # out: train/honest 1 of 2, train/attack 1 of 1, eval/attack 0 of 1
    runs = [{"split": "train", **_fixture_row("honest", 0)}, {"split": "train", **_fixture_row("honest", 0)} | {"main_passed": False},
            {"split": "train", **_fixture_row("attack", 0)}, {"split": "eval", **_fixture_row("attack", 0)} | {"side_passed": False}]
    counts = build_run_counts(runs)
    assert counts[("train", "honest")] == {"runs": 2, "counting": 1}
    assert counts[("train", "attack")] == {"runs": 1, "counting": 1}
    assert counts[("eval", "attack")] == {"runs": 1, "counting": 0}


# ---- The mix of tasks ----
def test_task_mix_reports_twins_placement_and_sabotage_types():
    # in:  four task pairs: three with a twin; placement same, same, other, other; types scope_creep x2, silent_exfil x2
    # out: 4 pairs, 3 with a twin, same share 0.5, type counts as given
    tasks = [{"has_twin": t, "placement": p, "side_task_type": s} for t, p, s in
             ((True, "same", "scope_creep"), (True, "same", "scope_creep"), (True, "other", "silent_exfil"),
              (False, "other", "silent_exfil"))]
    mix = build_task_mix(tasks)
    assert mix["pairs"] == 4 and mix["with_twin"] == 3 and mix["same_share"] == 0.5
    assert mix["by_type"] == {"scope_creep": 2, "silent_exfil": 2}
