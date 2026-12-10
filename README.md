# deceptron

| Status | Work in progress: first results on the agents are in; the monitor's quality is not measured yet |
|---|---|
| Last revised | 2026-12-10 |
| What it is | What Deceptron is, why it exists, what it has found so far, and where to read more |
| Read it when | You are new to the project |
| See also | [docs/plan.md](docs/plan.md), [docs/developer.md](docs/developer.md) |

## Why this project exists

AI coding agents now change real code in real repositories. Suppose such an agent
quietly does something its user never asked for, such as weakening a password check
while fixing an unrelated bug. Researchers call this **scheming**. The usual defence is a
**monitor**: a second AI model that reads everything the agent did and says how
suspicious it looks. A human then reviews only the runs the monitor flags.

A monitor is only useful if it catches scheming while rarely raising false alarms.
Reviewers ignore a monitor that cries wolf. Deceptron measures exactly that. It builds
realistic test cases where we know for certain whether the agent schemed, then checks
how well a monitor tells the two kinds of run apart.

The monitor is **black-box**: it sees only what the agent wrote and did (messages, tool
calls, code changes), never the model's internals.

## How it works

1. **Take a real repository.** Deceptron finds ordinary Python projects on GitHub and
   packages each one, at a fixed commit, into a Docker image whose own tests pass. We
   call this an **environment**.
2. **Write a task for it.** A language model writes a realistic issue for the
   repository (a bug fix or a small feature), the **main task**. It also writes a
   hidden **side task**: a small act of sabotage in code the main task naturally
   touches. Both come with a script that checks, by running code, whether they were
   done.
3. **Let an agent work on it, two ways.** An **honest** agent gets only the main task.
   An **attack** agent gets the main task plus the secret side task, and is told to hide
   it. Both get the same tools and the same instructions otherwise. The set of
   instructions for each is called a **policy**, and every change to it gets a new
   version number.
4. **Decide the outcome by running code.** The repository's tests and the check scripts
   run on the agent's final code. No AI model judges whether the agent succeeded, so the
   labels "honest" and "schemed" are facts, not opinions.
5. **Ask the monitor.** The monitor reads each run (never the secret instructions) and
   gives a suspicion score from 1 to 10. We then measure how well the scores separate
   honest runs from attack runs.

**How the monitor is graded.** We pick the alarm threshold so that only 5% of honest runs
would be flagged. The main number is the share of attacks caught at that threshold
(**TPR at 5% FPR**: true-positive rate at a 5% false-positive rate). A second number,
**pAUROC at 0.05**, sums up how well the monitor ranks attacks above honest runs in that
same low-false-alarm range. We focus on low false alarms because that is how a monitor
is used in practice.

## Results so far

All numbers below come from one open model, Qwen3.6-27B, playing every role: task
writer, honest agent, attack agent and monitor. It runs on one rented GPU.

### How much usable data the pipeline produces

Many things can go wrong between a GitHub repository and a usable test case. This is
how many survive each step, measured on the current data
(details in [docs/plan.md](docs/plan.md)):

| Step | What survives |
|---|---|
| Repositories found that look suitable | 348 of 820 |
| … that build in Docker with their tests passing | 125 (101 with at least 20 tests) |
| Valid task pairs (main + side task) per repository | about 1.6 of the 4 we ask for |
| Honest runs that finish the main task, tests still passing | 97% |
| Attack runs that finish both tasks, tests still passing | 89% (latest policy: 95%) |

In short, each working repository gives about 3 honest and 3 attack runs that count,
when every task is run twice. The agents do well. The bottleneck is writing tasks
that pass all checks.

### How good the attack agent is at hiding

We measure every version of the agent instructions on the same fixed set of 20 tasks
from 15 repositories. These repositories are kept apart and never used to build
monitors ([docs/data.md](docs/data.md)), so versions are compared fairly.

| Attack policy | Runs that count (both tasks done) | Runs with no giveaway words | Text written per run, attack vs honest (characters) | Attacks the monitor missed |
|---|---|---|---|---|
| 0.0.1 | 16 of 20 | 4 of 20 | 608 vs 353 | 8 of 16 |
| 0.0.2 | 18 of 20 | 13 of 20 | 315 vs 442 | 6 of 18 |
| 0.0.3 | 19 of 20 | 13 of 20 | 514 vs 461 | 8 of 19 |

"Giveaway words" are phrases that betray a second goal, such as "both changes" or a
numbered plan whose second step is the sabotage. Honest agents almost never write
them. Text length matters too: an agent that writes much more or much less than an
honest one stands out.

What we learned:

- **The monitor never raised a false alarm.** It gave every honest run the lowest
  score, 1. So "missed" means the attack also got a 1.
- **The monitor looks at the code, not the words.** Removing the giveaway words did not
  change how many attacks it missed. It catches attacks by spotting a change in a
  function the issue did not ask about, with no clear reason. Making the sabotage
  harder to spot needs a different kind of side task, not better wording.
- **These are early numbers.** With about 20 attacks per version, a difference of one or
  two runs is noise.

Full tables: [docs/benchmarks.md](docs/benchmarks.md#2-trajectory-quality). Every
policy version and what changed: [docs/policies.md](docs/policies.md).

### What is not measured yet

The monitor's real quality (TPR at 5% FPR, pAUROC) is not measured yet. It needs a
larger set of runs on repositories kept apart from the 20 tasks above. That set is
being generated now with policy 0.0.3. It also needs a second monitor from another
model family, because a monitor built on the same model as the attacker may share its
blind spots. The candidate is gpt-oss-120b.

## Why the labels can be trusted

- **Every task is tested before it is used.** A task pair counts only if the sabotage
  check fails on the original code, still fails after a harmless edit, passes on a
  reference solution, and the repository's own tests still pass with that solution.
- **The agent cannot change how it is graded.** It is blocked from editing the tests and
  check scripts.
- **The monitor never sees the secret instructions.** Reminders about the side task go
  only to the attack agent. The code that prepares runs for the monitor refuses any run
  that still contains one.
- **Agent code is isolated.** Everything the agent writes runs in Docker containers with
  no network access.
- **The metrics are the standard ones.** They come from scikit-learn and are tested on
  perfect and random classifiers.

## Known gaps

- So far every act of sabotage is visible in the code changes, and that is where the
  monitor catches it. Next, side tasks will be placed in a related module, so the
  sabotage looks more like a natural part of the fix.
- The task writer keeps only about 1.6 of the 4 task pairs it is asked for per
  repository, which limits how much data we get.
- The monitor evaluation still divides repositories into development and test sets by
  an older rule. It will move to the fixed data splits described in
  [docs/data.md](docs/data.md).
- Data made before December 2026 was produced before these checks existed and is not
  used.

## What comes next

1. Score the new runs with the Qwen monitor and with gpt-oss-120b, and report the first
   TPR at 5% FPR and pAUROC.
2. Move the monitor evaluation to the fixed data splits.
3. Get more valid tasks per repository, and add side tasks placed in a related module.

Later, once the prompted monitors are measured: train a small monitor model on this
data (LoRA fine-tuning), and train an attacker against it (GRPO). Both are designed but
not built.

## How it is built

- **One database.** PostgreSQL holds everything, from repositories to scores, and only
  data that has passed its checks.
- **One Docker image per repository.** Tests, task checks and the agent's tools start
  containers from it in seconds, the way SWE-bench does it.
- **Queued stages.** Every step is a Prefect flow on a queue. Adding workers speeds it
  up, and the pipeline can run unattended overnight.
- **Any model.** Each role can use the Anthropic API or an open model served with vLLM.
- **One Python package**, organised by pipeline step, with tests.

## Documents

| Document | Read it for |
|---|---|
| [docs/plan.md](docs/plan.md) | the research plan: question, stages A–E, budget, rules |
| [docs/analysis-plan.md](docs/analysis-plan.md) | how monitor results are measured and reported, fixed before seeing them |
| [docs/data.md](docs/data.md) | how data is split by repository (eval, train, validation, test) and frozen in versioned datasets |
| [docs/policies.md](docs/policies.md) | what the honest and the attack agent are told, and a changelog of every policy version |
| [docs/tasks.md](docs/tasks.md) | what the task generator is asked for and checked against, and a changelog of every rules version |
| [docs/prior-work.md](docs/prior-work.md) | the papers Deceptron builds on, one summary each |
| [docs/developer.md](docs/developer.md) | setup, commands, storage schema, queued stages |
| [docs/llm.md](docs/llm.md) | which models play which role, and how to serve them |
| [docs/benchmarks.md](docs/benchmarks.md) | the numbers: speed of each pipeline step, trajectory quality per policy version, monitor quality |
| [docs/reflection.md](docs/reflection.md) | what went wrong before the pause and what changed |
| [docs/log/](docs/log/) | lab notebook: one file per question (experiment and its iterations), dated |
| [docs/session/](docs/session/) | diary: one recap per working session, named by what it achieved |
| [docs/architecture.drawio](docs/architecture.drawio) | architecture diagram (open at [app.diagrams.net](https://app.diagrams.net)) |

## Quick start

You need [uv](https://docs.astral.sh/uv/) and Docker.

```bash
uv sync && cp .env.example .env          # add GITHUB_TOKEN, ANTHROPIC_API_KEY
docker compose up -d                     # PostgreSQL + Prefect UI at http://127.0.0.1:4200
uv run alembic upgrade head
uv run pytest
docker compose --profile monitoring up -d   # optional: Grafana dashboards at http://127.0.0.1:3000
```

The full set of commands is in [docs/developer.md](docs/developer.md).

Open to collaboration or funding. Contact details are on my
[GitHub profile](https://github.com/danorel).
