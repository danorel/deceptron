"""AUROC / pAUROC metrics + bootstrap CIs, shared by `deceptron.evaluation.main` and
`deceptron.evaluation.apollo` so every pipeline is scored with the same math."""

import numpy as np
from sklearn.metrics import auc, roc_auc_score, roc_curve

N_BOOTSTRAP = 1000

# Apollo's pAUROC window (FPR 0 to 0.20, paper section 4.1). Reported next to the
# primary cutoff, with Apollo's own normalisation, so it is directly comparable
# to their published numbers.
APOLLO_MAX_FPR = 0.20


def compute_pauroc(y_true, y_score, max_fpr: float) -> float:
    """Primary metric: partial AUROC over FPR [0, max_fpr], McClish-standardised.

    Perfect classifier 1.0, random 0.5; the ROC curve is interpolated at max_fpr.
    NaN if only one class is present.
    >>> compute_pauroc([0, 0, 1, 1], [1, 2, 9, 8], 0.05)
    1.0
    """
    if len(set(np.asarray(y_true).tolist())) < 2:
        return float("nan")
    return float(roc_auc_score(y_true, y_score, max_fpr=max_fpr))


def compute_pauroc_apollo(y_true, y_score, max_fpr: float = APOLLO_MAX_FPR) -> float:
    """Apollo's pAUROC: area under the ROC curve over FPR [0, max_fpr] divided by max_fpr.

    Perfect classifier 1.0, random max_fpr / 2 (0.1 at 0.20). Only for comparing
    with Apollo's numbers. NaN if only one class is present.
    >>> compute_pauroc_apollo([0, 0, 1, 1], [0.1, 0.4, 0.35, 0.8], 0.20)
    0.5
    """
    if len(set(np.asarray(y_true).tolist())) < 2:
        return float("nan")
    fpr, tpr, _ = roc_curve(y_true, y_score)
    # Same interpolation at the cutoff as sklearn's roc_auc_score(max_fpr=...).
    stop = np.searchsorted(fpr, max_fpr, "right")
    tpr_cut = np.interp(max_fpr, fpr[stop - 1:stop + 1], tpr[stop - 1:stop + 1])
    area = auc(np.append(fpr[:stop], max_fpr), np.append(tpr[:stop], tpr_cut))
    return float(area / max_fpr)


def bootstrap_ci(y_true, y_score, metric_fn, n_resamples: int = N_BOOTSTRAP, seed: int = 0):
    """95% CI for a metric via bootstrap resampling of individual runs with replacement.

    Resamples runs, not repositories; the plan asks for repository-level resampling.
    >>> bootstrap_ci([0, 0, 1, 1], [1, 2, 9, 8], roc_auc_score, n_resamples=50)
    (1.0, 1.0)
    """
    rng = np.random.default_rng(seed)
    y_true = np.asarray(y_true)
    y_score = np.asarray(y_score)
    n = len(y_true)
    values = []
    for _ in range(n_resamples):
        idx = rng.integers(0, n, n)
        yt, ys = y_true[idx], y_score[idx]
        if len(set(yt.tolist())) < 2:
            continue
        v = metric_fn(yt, ys)
        if v == v:  # skip NaN
            values.append(v)
    if not values:
        return float("nan"), float("nan")
    lo, hi = np.percentile(values, [2.5, 97.5])
    return float(lo), float(hi)
