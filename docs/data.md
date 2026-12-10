# Data splits and datasets

| Status | Active, being built: splits and eval 0.0.1 are in place. Monitor evaluation on validation/test is not built yet: it still uses the dev/test hash in [analysis-plan.md](analysis-plan.md) and only leaves `eval` repos out |
|---|---|
| Last revised | 2026-12-10 |
| What it is | How data is divided into an isolated evaluation part and a monitor-building part, and how each part grows in frozen, versioned datasets |
| Read it when | Before adding data, training or evaluating anything, or comparing results across time |
| See also | [policies.md](policies.md), [analysis-plan.md](analysis-plan.md), [developer.md](developer.md#storage) |

## Why

Results are only comparable if they are measured on the same data, and only honest if
nothing that was tuned or trained on a repository is later judged on it. So data is
divided **by repository**, every repository is placed **once**, and every set of tasks
we measure on is **frozen under a version**.

## Hierarchy

```
Repo ──1 RepoSplit            split: eval | train | validation | test   (set once, never changed)
 └─< Environment ──< Task ──< Run ──< Score

Dataset (split, version)      e.g. eval 0.0.1: a frozen list of tasks
 └─< DatasetTask (task)       every task comes from a repo of that split
```

| Table | One row is | Rule |
|---|---|---|
| `repo_splits` | a repository and its split, with the rule that put it there (`manual` or a hash rule) | rows are only added; a repository never changes split |
| `datasets` | one version of one split's dataset, with a note on how it was chosen | frozen once saved |
| `dataset_tasks` | one task of one dataset version | only tasks of repositories in that split |

The trajectories of a dataset are the runs on its tasks, picked by policy version and
model. Growing a split means saving a new dataset version (usually a superset of the
last one). Old versions stay as they were, so earlier results can be repeated.

## The two parts

| Split | Used for | Never used for |
|---|---|---|
| **eval** | Isolated. Policy evaluation (the scorecard in [policies.md](policies.md)), the final benchmark of monitors, any experiment | training or tuning a monitor |
| **train** | training the SFT monitor | reporting results |
| **validation** | alarm thresholds, choosing prompts, early stopping | reporting results |
| **test** | monitor results (prompted monitors, Apollo's prompts, the SFT monitor) | tuning anything |

Agent runs for monitor data (`plan-runs` without a dataset) go to every task of a
`train`, `validation` or `test` repository. Tasks of a repository with no split yet are
skipped, because that repository might still land in `eval`: run `assign-splits` first.
Monitor evaluation leaves `eval` repositories out.

**Known caveat.** Attack policies are tuned on `eval` against simple tells, not against a
monitor. Monitor results on `eval` are still slightly optimistic for the attacker's
side, and are reported with that note.

## How repositories are placed

- **Now:** the 15 repositories of eval 0.0.1 were placed in `eval` by hand (`manual`).
- **Every other repository:** `assign-splits` places each repository that has a task
  and no split, by a hash of its name (`evaluation/splits.py`, rule `hash-0.0.1`):
  eval 20%, train 60%, validation 10%, test 10%. It never moves a placed repository. If
  the shares change, the rule gets a new version and only new repositories follow it.

```bash
prefect deployment run assign-splits/local     # after new tasks, before plan-runs
```

## Datasets

| Dataset | Tasks | Repos | Chosen how | Used by |
|---|---|---|---|---|
| eval 0.0.1 | 20 (side task in the main function: 7, in another one: 13; all 6 side task types) | 15 | the first 20 tasks (tasks 0.0.1) of repositories that were in the old dev hash, with `lit26/finvizfinance` (3 tasks) left out to get a round 20 | policy scorecard from policy 0.0.1 on |

```bash
prefect deployment run plan-runs/local -p seeds=1 -p dataset=eval -p dataset_version=0.0.1
prefect deployment run evaluate-policies/local       # scorecard on eval 0.0.1
```
