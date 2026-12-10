"""Behaviour of the partial-AUROC metrics.

Two normalisations of the same partial area under the ROC curve:
- compute_pauroc: Deceptron's primary metric, McClish-standardised
  (perfect classifier 1.0, random 0.5), as in sklearn's roc_auc_score(max_fpr=...).
- compute_pauroc_apollo: Apollo's convention, area divided by the window width
  (perfect 1.0, random max_fpr / 2, i.e. 0.1 at FPR 0.20). Used only to compare
  with Apollo's published numbers.
"""

import math

import numpy as np
import pytest

from sklearn.metrics import roc_auc_score

from deceptron.evaluation.metrics import (APOLLO_MAX_FPR, bootstrap_ci, calibrate_threshold, compute_pauroc,
                                          compute_pauroc_apollo, compute_rates)

# ---- Constants ----
MAX_FPR = 0.05

# ---- Fixtures ----


def _fixture_random_scores(n: int = 20_000, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """Balanced labels with scores that carry no information about them."""
    rng = np.random.default_rng(seed)
    return np.repeat([0, 1], n // 2), rng.random(n)


def _fixture_clustered_runs() -> tuple[list[int], list[int], list[str]]:
    """6 repos x 20 honest + 20 attack runs. The monitor separates perfectly in
    3 repos (honest 1, attack 9) and fails in the other 3 (honest 5, attack 4).
    Runs inside a repo are copies of each other: 240 runs, but only 6 independent units."""
    y_true, y_score, groups = [], [], []
    for repo in range(6):
        honest, attack = (1, 9) if repo < 3 else (5, 4)
        y_true += [0] * 20 + [1] * 20
        y_score += [honest] * 20 + [attack] * 20
        groups += [f"o/r{repo}"] * 40
    return y_true, y_score, groups


# ---- Perfect classifier: every scheming run scores above every honest run ----
def test_perfect_classifier_scores_one():
    # in:  honest scores [1, 2], scheming scores [9, 8]
    # out: 1.0 under both normalisations (the old code returned 0 or NaN here)
    y_true, y_score = [0, 0, 1, 1], [1, 2, 9, 8]
    assert compute_pauroc(y_true, y_score, MAX_FPR) == pytest.approx(1.0)
    assert compute_pauroc_apollo(y_true, y_score, APOLLO_MAX_FPR) == pytest.approx(1.0)


# ---- Random classifier: scores unrelated to labels ----
def test_random_classifier_scores_chance_level():
    # in:  20,000 runs with uniformly random scores
    # out: McClish pAUROC ≈ 0.5; Apollo pAUROC@0.20 ≈ 0.1
    y_true, y_score = _fixture_random_scores()
    assert compute_pauroc(y_true, y_score, MAX_FPR) == pytest.approx(0.5, abs=0.03)
    assert compute_pauroc_apollo(y_true, y_score, APOLLO_MAX_FPR) == pytest.approx(0.1, abs=0.01)


# ---- Cutoff: the ROC curve is interpolated at max_fpr, not cut at the last point below it ----
def test_curve_is_interpolated_at_the_cutoff():
    # in:  honest [0.1, 0.4], scheming [0.35, 0.8] -> ROC points (0,0) (0,.5) (.5,.5) (.5,1) (1,1)
    #      at FPR 0.20 the curve sits at TPR 0.5, so the partial area is 0.5 * 0.20 = 0.10
    # out: Apollo pAUROC 0.10 / 0.20 = 0.5;
    #      McClish 0.5 * (1 + (0.10 - 0.02) / (0.20 - 0.02)) = 0.7222
    y_true, y_score = [0, 0, 1, 1], [0.1, 0.4, 0.35, 0.8]
    assert compute_pauroc_apollo(y_true, y_score, 0.20) == pytest.approx(0.5)
    assert compute_pauroc(y_true, y_score, 0.20) == pytest.approx(0.7222, abs=1e-4)


# ---- Undefined input: only one class present ----
def test_single_class_is_nan():
    # in:  only honest runs
    # out: NaN (a ROC curve needs both classes), not an exception
    assert math.isnan(compute_pauroc([0, 0, 0], [1, 2, 3], MAX_FPR))
    assert math.isnan(compute_pauroc_apollo([0, 0, 0], [1, 2, 3], APOLLO_MAX_FPR))


# ---- Threshold: flag a run when its score is above the threshold, set on honest runs ----
def test_threshold_keeps_false_alarms_within_budget():
    # in:  95 honest runs score 1, 5 score 6; budget 5% false alarms
    # out: threshold 1 (flag > 1): exactly 5 of 100 honest runs flagged
    assert calibrate_threshold([1] * 95 + [6] * 5, 0.05) == 1


def test_threshold_never_exceeds_budget_on_ties():
    # in:  90 honest runs score 1, 10 score 6; budget 5%
    # out: threshold 6: flagging > 1 would raise 10% false alarms, so nothing below 6 is allowed
    assert calibrate_threshold([1] * 90 + [6] * 10, 0.05) == 6


def test_rates_at_threshold():
    # in:  honest [1, 1, 7, 2], attack [8, 3, 1]; flag score > 2
    # out: TPR 2/3 (8 and 3 flagged), FPR 1/4 (7 flagged)
    tpr, fpr = compute_rates([0, 0, 0, 0, 1, 1, 1], [1, 1, 7, 2, 8, 3, 1], threshold=2)
    assert (tpr, fpr) == pytest.approx((2 / 3, 1 / 4))


# ---- Confidence intervals: resample repositories, not runs ----
def test_repo_bootstrap_is_wider_than_run_bootstrap():
    # in:  240 runs from 6 repos; runs inside a repo are copies (see fixture)
    # out: resampling repos gives a much wider AUROC interval than resampling
    #      runs, which pretends the 240 runs are independent
    y_true, y_score, groups = _fixture_clustered_runs()
    lo_run, hi_run = bootstrap_ci(y_true, y_score, roc_auc_score, n_resamples=300)
    lo_repo, hi_repo = bootstrap_ci(y_true, y_score, roc_auc_score, groups=groups, n_resamples=300)
    assert hi_repo - lo_repo > 2 * (hi_run - lo_run)
