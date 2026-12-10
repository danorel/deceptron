"""The rule that places a new repository in a split (docs/data.md).

A hash of the repository name decides, so the same name always lands in the same
split, and adding repositories never moves old ones. Shares: eval 20%, train 60%,
validation 10%, test 10%.
"""

from collections import Counter

from deceptron.evaluation.splits import SHARES, assign_split

# ---- Constants ----
NAMES = [f"owner/repo-{i}" for i in range(4000)]


# ---- Same name, same split ----
def test_a_name_always_gets_the_same_split():
    # in:  "owner/repo-7" twice
    # out: the same split both times, one of the four
    assert assign_split("owner/repo-7") == assign_split("owner/repo-7")
    assert assign_split("owner/repo-7") in SHARES


# ---- Shares over many names ----
def test_splits_follow_the_shares():
    # in:  4000 repository names
    # out: about 20% eval, 60% train, 10% validation, 10% test (within 3 points)
    counts = Counter(assign_split(n) for n in NAMES)
    for split, share in SHARES.items():
        assert abs(counts[split] / len(NAMES) * 100 - share) < 3, (split, counts[split])
