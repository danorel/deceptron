"""The rule that places a new repository in a split (docs/data.md).

A hash of the repository name picks the split, so a name always lands in the same one
and adding repositories never moves old ones. Placed repositories are stored in
`repo_splits` and never changed; this rule only places repositories that have none.
Bump SPLIT_RULE when SHARES change: already placed repositories keep their split.
"""

import hashlib

SPLIT_RULE = "hash-0.0.1"
SHARES = {"eval": 20, "train": 60, "validation": 10, "test": 10}   # percent of repositories


def assign_split(full_name: str) -> str:
    """The split the hash rule gives `full_name`.
    >>> assign_split("owner/repo-7") in SHARES
    True
    """
    bucket = int(hashlib.sha256(f"split:{full_name}".encode()).hexdigest(), 16) % 100
    for split, share in SHARES.items():
        if bucket < share:
            return split
        bucket -= share
    raise AssertionError("SHARES must add up to 100")
