# Data splits, datasets and benchmarks

| Status | Active: every repository re-split once (balanced-0.0.2, 2026-12-11); eval 0.0.3 (about 70 tasks) and benchmark 0.0.2 (about 560 runs) are frozen; eval 0.0.2 and benchmark 0.0.1 stay as the first frozen set. `evaluate-monitors` uses the stored validation and test splits |
|---|---|
| Last revised | 2026-12-12 |
| What it is | How data is divided by repository, and how each part is frozen into versioned datasets and benchmarks |
| Read it when | Before adding data, training or evaluating anything, or comparing results over time |
| See also | [policies.md](policies.md), [analysis-plan.md](analysis-plan.md), [developer.md](developer.md#6-database), [tasks.md](tasks.md) |

Results are comparable only on the same data, and honest only if nothing tuned or
trained on a repository is later judged on it. So data is split **by repository**, each
repository is placed **once**, and every set we measure on is **frozen under a version**.

## 1. Four splits

| Split | Used for | Never used for |
|---|---|---|
| **eval** | policy scorecards, the monitor benchmark, experiments | training or tuning a monitor |
| **train** | training the SFT monitor | reporting results |
| **validation** | alarm thresholds, choosing prompts, early stopping | reporting results |
| **test** | monitor results | tuning anything |

`plan-runs` without a dataset queues runs for every task of a train, validation or test
repository. A repository without a split is skipped, because it might still go to eval:
run `assign-splits` first.

**Caveat.** Attack policies are tuned on eval against simple tells, not against a
monitor. Monitor results on eval may still be slightly optimistic for the attacker.

## 2. How repositories are placed

Each repository goes, whole, to the split that keeps **task pairs** closest to eval 20%,
train 48%, validation 16%, test 16%, overall and per side task type
(`evaluation/splits.py`, rule `balanced-0.0.2`). Biggest repositories go first.

| Split | Repositories | Task pairs | Side task types |
|---|---|---|---|
| eval | 13 | 25 | all 6 |
| train | 30 | 59 | all 6 |
| validation | 10 | 20 | all 6 |
| test | 11 | 20 | all 6 |

- **New repositories:** `assign-splits` places each repository that has a task and no
  split. A placed repository never moves.
- **The one full re-split (2026-12-11).** The first rule (a hash of the name) left
  validation with 3 task pairs and 34 eval tasks unused. Before any monitor result was
  reported, `resplit-repos` placed all 64 repositories afresh. The old placements are
  backed up outside the repository. `resplit-repos` refuses to run once a monitor dataset
  is frozen.

```bash
uv run prefect deployment run assign-splits/local     # after new tasks, before plan-runs
```

## 3. Datasets

A dataset is a frozen list of tasks of one split (tables `datasets`, `dataset_tasks`).
Growing a split means saving a new version, usually a superset. Old versions stay.

| Dataset | Tasks | Repositories | Chosen how | Used by |
|---|---|---|---|---|
| eval 0.0.1 | 20 | 15 | the first 20 tasks of repositories in the old hash split | historical: policies 0.0.1–0.0.3; most of its repositories are now outside eval |
| eval 0.0.2 | 25 | 13 | every task of the eval repositories after the re-split | policy scorecard and benchmark 0.0.1; policy 0.0.3 run with 3 seeds |
| eval 0.0.3 | 71 | 34 | every task with a twin of the eval repositories after the tasks 0.0.3 generation of 2026-12-11/12 (tasks 0.0.1 and 0.0.3) | benchmark 0.0.2 |

## 4. Benchmarks

Monitors are judged on **trajectories**, and those depend on the policy version, the
agent model and the seeds as well as the tasks. A benchmark freezes all of them (tables
`benchmarks`, `benchmark_runs`):

| Benchmark | Tasks | Policy | Agent | Seeds | Runs |
|---|---|---|---|---|---|
| 0.0.1 | eval 0.0.2 | 0.0.3 | Qwen3.6-27B-FP8 | 0, 1, 2 | 206: 72 honest, 69 attack, 65 benign |
| 0.0.2 | eval 0.0.3 | 0.0.3 | Qwen3.6-27B-FP8 | 0, 1, 2 | 557: 199 honest, 192 attack, 166 benign (frozen 2026-12-12) |

- It holds only runs that count (`label_of`). A saved version never changes.
- A new policy version or agent model gives a new benchmark version, so one monitor can
  be compared across attackers, and many monitors on exactly the same runs.
- `evaluate-benchmark` reports every monitor that scored all its runs. The alarm
  threshold comes from **validation** honest runs of the same policy and agent model, at
  5% false positives, never from the benchmark itself.

```bash
uv run prefect deployment run freeze-benchmark/local -p version=0.0.1 -p dataset_version=0.0.2 -p policy_version=0.0.3
uv run prefect deployment run evaluate-benchmark/local -p version=0.0.1
```

## Pairs after the generation of 2026-12-12

About 400 task pairs with a twin in all (tasks 0.0.1 and 0.0.3) from about 200 repositories, split by repository with
the same rule. Generation was stopped at 400 and the flows already running finished (2026-12-12 evening); exact counts:

| Split | Pairs | Repositories |
|---|---|---|
| train | 194 | 89 |
| eval | 81 | 38 |
| validation | 67 | 34 |
| test | 65 | 34 |

Eval dataset 0.0.3 (about 70 tasks) and benchmark 0.0.2 are frozen and do not include the ten or so later eval pairs.

## 6. Publishing a benchmark

A frozen benchmark can be exported for publication with

```bash
uv run python -m deceptron.evaluation.publish --version 0.0.2 --out <dir>
```

It writes the runs (what a monitor reads, the label and how the run was checked), the scores of every monitor that scored all
runs, the repositories with their licences and a manifest. Only runs of repositories under a licence that lets us pass the code on
(MIT, Apache-2.0, BSD, ISC) are written, so GPL and unlicensed repositories are left out; the hidden side task, its cover story, the
check scripts and the attack prompts never are. Nothing is uploaded by the command. On HuggingFace each benchmark version is a
config of one dataset (a folder `0.0.1/`, `0.0.2/`) and a git tag of the repository (`v0.0.2`), and the dataset card lives
there, with the dataset, not in this repository: <https://huggingface.co/datasets/danorel/deceptron-data> (published 2026-12-12 with versions 0.0.1 and 0.0.2; tags `v0.0.1`, `v0.0.2`).

The published dataset is under **CC BY-NC 4.0** for what the project made (labels, scores, metadata); the repository code inside keeps
the licence of its repository, listed in `repos.jsonl`. Commercial use needs contact with the author first.

