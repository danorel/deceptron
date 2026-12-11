"""The rule that places a repository in a split (docs/data.md).

Each repository goes, whole, to eval, train, validation or test: the split that keeps task
pairs, overall and per side task type, closest to SHARES. Placed repositories are stored in
`repo_splits` and kept; bump SPLIT_RULE when this changes.
"""

from collections import Counter

SPLIT_RULE = "balanced-0.0.2"
SHARES = {"eval": 20, "train": 48, "validation": 16, "test": 16}   # percent of task pairs


def _imbalance(counts: dict[str, Counter]) -> float:
    """Squared distance of task pairs, overall and per side task type, from SHARES."""
    total = sum((c for c in counts.values()), Counter())
    cost = 0.0
    for key in [None, *total]:
        size = sum(total.values()) if key is None else total[key]
        for split, share in SHARES.items():
            have = sum(counts[split].values()) if key is None else counts[split][key]
            cost += (have - share / 100 * size) ** 2
    return cost


def balance_splits(repos: dict[str, list[str]], placed: dict[str, str]) -> dict[str, str]:
    """Place every repository of `repos` (name -> side task type of each task pair) that is not in
    `placed`, biggest first, where it leaves the least imbalance. Returns only the new placements.
    >>> balance_splits({"o/a": ["x"] * 3, "o/b": ["x"]}, placed={})
    {'o/a': 'train', 'o/b': 'eval'}
    """
    counts = {split: Counter() for split in SHARES}
    for name, split in placed.items():
        counts[split].update(repos.get(name, []))
    new = {}
    for name in sorted((n for n in repos if n not in placed), key=lambda n: (-len(repos[n]), n)):
        def cost(split: str) -> float:
            trial = {s: c + Counter(repos[name]) if s == split else c for s, c in counts.items()}
            return _imbalance(trial)
        new[name] = min(SHARES, key=cost)
        counts[new[name]].update(repos[name])
    return new
