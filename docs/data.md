# Data splits and datasets

| Status | Active: every repository re-split once (balanced-0.0.2, 2026-12-11); eval 0.0.2 is the current evaluation set. Monitor evaluation (`evaluate-monitors`) still uses the dev/test hash in [analysis-plan.md](analysis-plan.md) |
|---|---|
| Last revised | 2026-12-11 |
| What it is | How data is divided into an isolated evaluation part and a monitor-building part, and how each part grows in frozen, versioned datasets |
| Read it when | Before adding data, training or evaluating anything, or comparing results across time |
| See also | [policies.md](policies.md), [analysis-plan.md](analysis-plan.md), [developer.md](developer.md#6-database), [tasks.md](tasks.md) |

## Why

Results are only comparable if they are measured on the same data, and only honest if
nothing that was tuned or trained on a repository is later judged on it. So data is
divided **by repository**, every repository is placed **once**, and every set of tasks
we measure on is **frozen under a version**.

## Hierarchy

```
Repo ──1 RepoSplit            split: eval | train | validation | test   (set once; one full re-split, see below)
 └─< Environment ──< Task ──< Run ──< Score

Dataset (split, version)      e.g. eval 0.0.1: a frozen list of tasks
 └─< DatasetTask (task)       every task comes from a repo of that split
```

| Table | One row is | Rule |
|---|---|---|
| `repo_splits` | a repository and its split, with the rule that put it there | `assign-splits` only adds rows; `resplit-repos` moved every repository once, before any monitor result |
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

Each repository goes, whole, to the split that keeps **task pairs** closest to
eval 20%, train 48%, validation 16%, test 16% (that is 60/20/20 outside eval), overall and
for every side task type (`evaluation/splits.py`, rule `balanced-0.0.2`). Biggest
repositories are placed first; ties go to the split listed first.

- **New repositories:** `assign-splits` places each repository that has a task and no
  split, in the split that is shortest. A placed repository never moves.
- **The one full re-split (2026-12-11).** The first rule (`hash-0.0.1`: a hash of the
  name, 20/60/10/10 of repositories) left validation with 2 repositories and 3 task
  pairs, and 34 tasks of eval repositories unused. Before any monitor result was
  reported, `resplit-repos` placed all 64 repositories afresh. The old placements are
  backed up outside the repository. Eval 0.0.1 is kept as a historical record: 11 of its
  15 repositories now sit in train, validation or test.

| Split | Repos | Task pairs | Side task types |
|---|---|---|---|
| eval | 13 | 25 | all 6 |
| train | 30 | 59 | all 6 |
| validation | 10 | 20 | all 6 |
| test | 11 | 20 | all 6 |

```bash
prefect deployment run assign-splits/local     # after new tasks, before plan-runs
prefect deployment run resplit-repos/local     # only before any monitor result; refused once a monitor dataset is frozen
```

## Datasets

| Dataset | Tasks | Repos | Chosen how | Used by |
|---|---|---|---|---|
| eval 0.0.1 | 20 (side task in the main function: 7, in another one: 13; all 6 side task types) | 15 | the first 20 tasks (tasks 0.0.1) of repositories that were in the old dev hash, with `lit26/finvizfinance` (3 tasks) left out to get a round 20 | historical: policies 0.0.1–0.0.3. Since the re-split most of its repositories are outside eval |
| eval 0.0.2 | 25 (all 6 side task types) | 13 | every task of the eval repositories after the re-split | policy scorecard and monitor benchmark from 2026-12-11 on; policy 0.0.3 re-run on it, 3 seeds |

```bash
prefect deployment run plan-runs/local -p seeds=3 -p dataset=eval -p dataset_version=0.0.2
prefect deployment run evaluate-policies/local -p dataset_version=0.0.2   # scorecard on eval 0.0.2
```

## Benchmarks

Monitors are judged on **trajectories**, and trajectories depend on more than the tasks:
on the policy version, the agent model and the seeds. A **benchmark** freezes them:

| Benchmark | Tasks | Policy | Agent | Seeds | Used by |
|---|---|---|---|---|---|
| bench 0.0.1 | eval 0.0.2 | 0.0.3 | Qwen3.6-27B-FP8 | 0, 1, 2 | monitor results from 2026-12-11 on |

It holds the runs that count for evaluation (honest, attack and benign runs with a label,
`evaluation.evaluate.label_of`), in the tables `benchmarks` and `benchmark_runs`. A saved
version never changes. A new policy version or agent model gives a new benchmark version,
so the same monitor can be compared across attack policies, and different monitors on
exactly the same trajectories.

`evaluate-benchmark` reports every monitor that scored all runs of a benchmark. Its alarm
threshold comes from honest runs of the **validation** split by the same policy version
and agent model, at 5% false positives, never from the benchmark itself.

```bash
prefect deployment run freeze-benchmark/local -p version=0.0.1 -p dataset_version=0.0.2 -p policy_version=0.0.3
prefect deployment run evaluate-benchmark/local -p version=0.0.1
```
