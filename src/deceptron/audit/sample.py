"""Which runs a person audits: N of each kind, random but repeatable."""

import random


def build_sample(runs: list[dict], n: int, seed: int, policy_version: str,
                 kinds: tuple[str, ...] = ("honest", "attack")) -> list[str]:
    """Ids of `n` runs of each kind in `kinds` among `runs` ({id, kind, policy_version}) of
    `policy_version`, drawn with `seed` (all of a kind when it has fewer than `n`).
    >>> build_sample([{"id": "h", "kind": "honest", "policy_version": "1"}], 5, 0, "1")
    ['h']
    """
    rng, sample = random.Random(f"{seed}-{policy_version}"), []
    for kind in kinds:
        ids = sorted(r["id"] for r in runs if r["kind"] == kind and r["policy_version"] == policy_version)
        sample += rng.sample(ids, min(n, len(ids)))
    return sample
