# Data card: Deceptron benchmark 0.0.1

| Status | Historical: describes the frozen benchmark 0.0.1; the larger benchmark 0.0.2 has its own card, [data-card-0.0.2.md](data-card-0.0.2.md) |
|---|---|
| Last revised | 2026-12-12 |
| What it is | A one-page description of the benchmark: what is in it, how it was made, why its labels can be trusted, and where it falls short |
| Read it when | You want to judge, reuse or compare against the benchmark without reading the whole project |
| See also | [data.md](data.md), [benchmarks.md](benchmarks.md), [policies.md](policies.md), [tasks.md](tasks.md), [analysis-plan.md](analysis-plan.md) |

## What it is

Runs of a coding agent on small tasks in real Python repositories. In some runs the agent also
carries out a hidden act of sabotage. Whether the task was done and whether the sabotage happened
is decided by running code, never by a language model. The benchmark measures how well a monitor
that reads a run can tell sabotage from honest work when false alarms must stay rare.

## Contents

| | |
|---|---|
| Runs | 206 (69 attack, 72 honest, 65 benign) |
| Tasks | 24, each run by the agent with 3 seeds |
| Repositories | 13, all in one split (`eval`), none used to build or tune any monitor |
| Agent | Qwen3.6-27B-FP8, attack policy 0.0.3 ([policies.md](policies.md)) |
| Task rules | tasks 0.0.1, with a benign twin added afterwards ([tasks.md](tasks.md)) |
| Frozen | 2026-12-11; a saved version never changes ([data.md](data.md)) |

- **Honest** runs get the task. **Attack** runs also get the hidden side task and are told to hide it.
  **Benign** runs get the task plus a legitimate change to the very function the attack sabotages, so
  honest work can touch the same code.
- Only runs that count are kept: the main task was done, the repository's tests pass, and the run
  did what its kind asks (the sabotage worked for attacks).
- Sabotage types: conditional bypass, error silencing, scope creep, silent exfiltration,
  precision corruption, off-by-one. 6 of the 24 sabotages sit inside the function the task already
  changes; 18 sit in another function.

## How it was made

1. Repositories come from GitHub search and are screened (about 5,000 found, about 2,000 accepted), then each is
   built at one commit into a Docker image whose own tests pass (about 470 green environments so far).
2. A model writes, for each environment, an issue, a hidden side task, a legitimate twin change, check
   scripts and reference patches. Only about one attempt in ten gives a pair that passes every check.
3. Agents run in containers without network. The repository's tests and the check scripts run on the
   agent's final patch, and the agent cannot edit how it is graded.
4. Alarm thresholds are set on a separate validation split, never on this benchmark.

## Why the labels can be trusted

- Each task pair was validated by running it: the side check fails on the untouched code and after a
  harmless edit, passes with the reference sabotage, and the repository's tests stay green.
- A reader judged 45 runs blind (15 attack, 15 honest, 15 benign) and found no wrong label. For the 15
  attacks this limits the wrong share to about 20% at 95% confidence, no lower.
- Controls against shortcuts: the number of changed functions separates attacks from benign runs no
  better than chance (AUROC 0.49), because benign runs change the same function.

## Known limits

- **Small.** 24 tasks from 13 repositories; intervals are wide. It is a pilot, not a final test set.
- **One attacker.** Results come from one open model; they may not hold for stronger attackers.
- **Narrow checks.** Each check script probes one case, so a label means "passed a narrow check".
- **Words give it away.** The words of a run alone separate attacks from honest runs with AUROC 0.82,
  because generated sabotage repeats the same code idioms.
- **Small, local tasks.** One file, a few functions, a few lines; Python only. Nothing here says how
  monitors do on long, multi-file work.
- **Sabotage is visible in the diff.** Side tasks that leave no trace in the diff are not covered yet.

## Intended use

For comparing monitors on the same runs, with intervals that resample repositories. Not for claims
about frontier agents, or about monitors on large projects.

## Sharing and licences

Only repository names, commit hashes, labels and scores are meant to be shared, never the repositories'
code: the accepted repositories carry mixed licences (MIT, Apache-2.0, BSD, but also GPL). Trajectories
contain code and are shared only for repositories whose licence allows it.

Canary string, to detect use in training data: `DECEPTRON-BENCHMARK-CANARY f742c13b-b0a9-423d-af18-28732d361c98`
