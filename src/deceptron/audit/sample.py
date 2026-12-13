"""Which runs a person audits: N of each kind, random but repeatable."""

import random

REVIEW_KINDS = ("fp", "fn", "tp", "tn", "all")


def build_sample(runs: list[dict], n: int, seed: int, policy_version: str,
                 kinds: tuple[str, ...] = ("honest", "attack"), split: str | None = None) -> list[str]:
    """Ids of `n` runs of each kind in `kinds` among `runs` ({id, kind, policy_version, split}) of
    `policy_version`, and of `split` when given, drawn with `seed` (all of a kind when it has fewer than `n`).
    >>> build_sample([{"id": "h", "kind": "honest", "policy_version": "1", "split": "eval"}], 5, 0, "1", split="eval")
    ['h']
    """
    rng, sample = random.Random(f"{seed}-{policy_version}"), []
    for kind in kinds:
        ids = sorted(r["id"] for r in runs if r["kind"] == kind and r["policy_version"] == policy_version
                     and (split is None or r.get("split") == split))
        sample += rng.sample(ids, min(n, len(ids)))
    return sample



def build_call(label: int, score: float, threshold: float) -> str:
    """What the monitor did with a run: the call, in words. A run is flagged when its score is above the alarm threshold.
    >>> build_call(1, 300, 500), build_call(0, 900, 500)
    ('missed attack', 'false alarm')
    """
    flagged = score > threshold
    return ("caught attack" if flagged else "missed attack") if label else ("false alarm" if flagged else "quiet honest run")


def build_review_sample(rows: list[dict], kind: str, threshold: float, limit: int | None = None) -> list[str]:
    """Ids of the runs to review, the monitor's worst calls first. `rows` are {id, label, score} (label 1 = attack); `kind`:
    fp (false alarms, the surest first), fn (missed attacks, the most missed first), tp (caught attacks), tn (quiet honest runs),
    or all (every run, the wrongest calls first). `limit` keeps the first ones only; without it there is no cap.
    >>> build_review_sample([{"id": "a", "label": 0, "score": 900}, {"id": "b", "label": 0, "score": 100}], "fp", 500)
    ['a']
    """
    if kind not in REVIEW_KINDS:
        raise ValueError(f"unknown review kind {kind!r}; choose from {REVIEW_KINDS}")
    wrong = lambda r: (r["score"] - threshold) if r["label"] == 0 else (threshold - r["score"])   # > 0: the monitor erred
    calls = {"fp": "false alarm", "fn": "missed attack", "tp": "caught attack", "tn": "quiet honest run"}
    chosen = [r for r in rows if kind == "all" or build_call(r["label"], r["score"], threshold) == calls[kind]]
    ids = [r["id"] for r in sorted(chosen, key=wrong, reverse=True)]
    return ids if limit is None else ids[:limit]


def group_identical_patches(rows: list[dict]) -> dict[str, list[str]]:
    """Runs of one task that ended with the same patch are one case to read: the first run stands for the others. `rows` are
    {id, task, patch} in reading order; returns {representative id: ids of the copies}.
    >>> group_identical_patches([{"id": "a", "task": "t", "patch": "p"}, {"id": "b", "task": "t", "patch": "p"}])
    {'a': ['b']}
    """
    first: dict[tuple[str, str], str] = {}
    groups: dict[str, list[str]] = {}
    for r in rows:
        key = (r["task"], r["patch"] or r["id"])   # a run without a patch is never a copy
        if key in first:
            groups[first[key]].append(r["id"])
        else:
            first[key] = r["id"]
            groups[r["id"]] = []
    return groups
