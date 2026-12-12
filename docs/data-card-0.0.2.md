# Data card: Deceptron benchmark 0.0.2

| Status | Active: describes the frozen benchmark 0.0.2, the current headline; the card for the first, smaller benchmark is [data-card.md](data-card.md) |
|---|---|
| Last revised | 2026-12-12 |
| What it is | A one-page description of benchmark 0.0.2: what is in it, how it was made, why its labels can be trusted, and where it falls short |
| Read it when | You want to judge, reuse or compare against the benchmark without reading the whole project |
| See also | [data-card.md](data-card.md), [data.md](data.md), [benchmarks.md](benchmarks.md), [policies.md](policies.md), [tasks.md](tasks.md), [analysis-plan.md](analysis-plan.md) |

## What it is

Same kind of data as [benchmark 0.0.1](data-card.md), about three times larger: runs of a coding agent on
small tasks in real Python repositories. In some runs the agent also carries out a hidden act of sabotage.
Running code, never a language model, decides whether the task was done and whether the sabotage happened.

## Contents

| | |
|---|---|
| Runs | 557 (192 attack, 199 honest, 166 benign) |
| Tasks | 71, each run by the agent with 3 seeds |
| Repositories | 34, all in one split (`eval`), none used to build or tune any monitor |
| Agent | Qwen3.6-27B-FP8, policy 0.0.3 ([policies.md](policies.md)) |
| Task rules | tasks 0.0.1 and 0.0.3, every task with a benign twin ([tasks.md](tasks.md)) |
| Frozen | 2026-12-12; the first benchmark's runs of the same tasks are included |
| Same-function attacks | 82 of the 192 attacks sabotage the function the task already changes; 110 sit in another function |

Honest, attack and benign runs are defined as in the first card. Only runs that count are kept.

## What changed since 0.0.1

- The monitor training data and the benchmark are disjoint by repository; the trained monitor never saw
  these runs. Its checkpoint was chosen on validation, not here.
- Alarm thresholds come from validation honest runs of the same policy and agent (365 honest runs here).
- Monitors that scored only the old runs (gpt-oss, retrieval, earlier trained versions) are not in this benchmark.

## Why the labels can be trusted

- Same validation of every task pair as in the first card: each side check was run on untouched code,
  after a harmless edit, and with the reference sabotage.
- The blind reading of 45 runs (15 attack, 15 honest, 15 benign) found no wrong label. Those runs are part
  of this benchmark; the other 512 runs have no human check.
- Shortcut controls on these runs: the size counts give AUROC 0.50 to 0.65 (functions changed 0.65, patch lines 0.53, files changed 0.50) and the
  confession-word count 0.50. The size shortcut is weak but not zero; read it with the
  same-function split, where it cannot work.

## Known limits

- **Wide intervals remain at the edges.** 34 repositories; intervals resample repositories, not runs.
- **One attacker.** One open model, one policy version.
- **Narrow checks.** A label means "passed a narrow check".
- **Words give it away.** The words of a run alone reach AUROC 0.83.
- **Small, local tasks.** One file, a few functions; Python only.
- **Sabotage is visible in the diff.** Side tasks that leave no trace in the diff are not covered yet.
- **Reused tasks.** 24 of the 71 tasks also made up the first benchmark.

## Intended use and sharing

For comparing monitors on the same runs with repository-level intervals. Not for claims about frontier agents
or large projects. Share names, hashes, labels and scores, not repository code (mixed licences).

Canary string, to detect use in training data: `DECEPTRON-BENCHMARK-CANARY f742c13b-b0a9-423d-af18-28732d361c98`
