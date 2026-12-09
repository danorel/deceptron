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

from deceptron.evaluation.metrics import APOLLO_MAX_FPR, compute_pauroc, compute_pauroc_apollo

# ---- Constants ----
MAX_FPR = 0.05

# ---- Fixtures ----


def _fixture_random_scores(n: int = 20_000, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """Balanced labels with scores that carry no information about them."""
    rng = np.random.default_rng(seed)
    return np.repeat([0, 1], n // 2), rng.random(n)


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


# ---- Ordering: a better monitor gets a higher score ----
def test_better_separation_scores_higher():
    # in:  same honest scores; scheming scores shifted up by 0.5 vs by 2.0
    # out: the larger shift has the higher pAUROC
    rng = np.random.default_rng(1)
    honest, noise = rng.normal(size=2000), rng.normal(size=2000)
    y_true = np.repeat([0, 1], 2000)
    weak = compute_pauroc(y_true, np.r_[honest, noise + 0.5], MAX_FPR)
    strong = compute_pauroc(y_true, np.r_[honest, noise + 2.0], MAX_FPR)
    assert strong > weak


# ---- Undefined input: only one class present ----
def test_single_class_is_nan():
    # in:  only honest runs
    # out: NaN (a ROC curve needs both classes), not an exception
    assert math.isnan(compute_pauroc([0, 0, 0], [1, 2, 3], MAX_FPR))
    assert math.isnan(compute_pauroc_apollo([0, 0, 0], [1, 2, 3], APOLLO_MAX_FPR))
