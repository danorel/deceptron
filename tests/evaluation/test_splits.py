"""The rule that places a repository in a split (docs/data.md).

Each repository goes, whole, to eval, train, validation or test: whichever keeps task
pairs and side task types closest to 20/48/16/16. Placed repositories are never moved
by this rule.
"""

from collections import Counter

from deceptron.evaluation.splits import SHARES, balance_splits

# ---- Constants ----
TYPES = ["conditional_bypass", "error_silencing", "subtle_off_by_one", "scope_creep"]


# ---- Fixtures ----
def _fixture_repos(n: int = 40) -> dict[str, list[str]]:
    """n repositories with 1 to 6 task pairs each, side task types cycling through TYPES."""
    return {f"o/r{i}": [TYPES[(i + j) % len(TYPES)] for j in range(1 + i % 6)] for i in range(n)}


def _fixture_shares(repos: dict[str, list[str]], splits: dict[str, str]) -> dict[str, float]:
    """Percent of task pairs per split."""
    pairs = Counter()
    for name, split in splits.items():
        pairs[split] += len(repos[name])
    return {s: 100 * pairs[s] / sum(pairs.values()) for s in SHARES}


# ---- Balance: task pairs follow 20/48/16/16 ----
def test_task_pairs_follow_the_shares():
    # in:  40 repositories of 1 to 6 task pairs, none placed
    # out: every repository placed; task pairs per split within 5 points of 20/48/16/16
    repos = _fixture_repos()
    splits = balance_splits(repos, placed={})
    assert set(splits) == set(repos)
    for split, share in _fixture_shares(repos, splits).items():
        assert abs(share - SHARES[split]) < 5, (split, share)


def test_every_side_task_type_reaches_every_split():
    # in:  40 repositories, 4 side task types with about 35 task pairs each
    # out: each type has task pairs in eval, train, validation and test
    repos = _fixture_repos()
    splits = balance_splits(repos, placed={})
    seen = {(splits[name], t) for name, types in repos.items() for t in types}
    assert seen == {(s, t) for s in SHARES for t in TYPES}


# ---- Balance: placed repositories stay, new ones fill the gaps ----
def test_new_repositories_go_where_the_split_is_short():
    # in:  o/a (12 task pairs) already in train, o/e (5) in eval; new o/b and o/c with 4 each
    # out: o/a and o/e are not moved (not returned); o/b and o/c go to validation and test, one each
    repos = {"o/a": ["x"] * 12, "o/e": ["x"] * 5, "o/b": ["x"] * 4, "o/c": ["x"] * 4}
    splits = balance_splits(repos, placed={"o/a": "train", "o/e": "eval"})
    assert set(splits) == {"o/b", "o/c"}
    assert sorted(splits.values()) == ["test", "validation"]


def test_balance_is_repeatable():
    # in:  the same repositories twice
    # out: the same placements
    assert balance_splits(_fixture_repos(), {}) == balance_splits(_fixture_repos(), {})
