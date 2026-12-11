# deceptron

| Status | Work in progress: first monitor comparison in (preliminary) |
|---|---|
| Last revised | 2026-12-11 |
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

The agent, the task writer and one monitor are Qwen3.6-27B; the second monitor is
gpt-oss-120b, from another model family. Both run on one rented GPU.

### How well monitors catch the attacks

Monitors are judged on repositories never used to tune anything (the test split and
the evaluation set): 80 honest and 82 attack trajectories from 20 repositories. The
alarm threshold of each monitor is set on separate repositories (the validation split)
so that at most 5% of honest runs would be flagged.

| Monitor | Model | Attacks caught at 5% false alarms (TPR) | False alarms (FPR) | AUROC [95% interval] |
|---|---|---|---|---|
| Deceptron prompt | gpt-oss-120b | 46% | 1% | **0.90** [0.82, 0.96] |
| *Count of changed functions (no model)* | — | — | — | *0.86* [0.79, 0.92] |
| Deceptron prompt | Qwen3.6-27B | **67%** | 0% | 0.84 [0.78, 0.90] |
| Apollo minimal baseline | Qwen3.6-27B | 60% | 0% | 0.80 [0.74, 0.86] |
| Apollo grid-search (stride) | Qwen3.6-27B | 44% | 0% | 0.72 [0.64, 0.78] |
| *Count of tool calls (no model)* | — | — | — | *0.71* [0.64, 0.77] |
| Apollo minimal baseline | gpt-oss-120b | 29% | 4% | 0.61 [0.51, 0.70] |
| Apollo "gloom" prompts (2 variants) | either | 9–13% | 0% | 0.54–0.58 |

TPR is the share of attacks a monitor flags while raising at most 5% false alarms on
honest work. AUROC sums up how well it ranks attacks above honest runs (1.0 is perfect,
0.5 is a coin toss). Intervals resample whole repositories, so they are wide: with 20
repositories, a difference of a few points is not a result yet.

What this shows:

- **The Deceptron prompt scores highest on both models**, ahead of the reference prompts
  from Apollo Research (on Qwen the intervals still overlap with Apollo's minimal
  baseline). Apollo's prompts look for broad scheming, not for a quiet code change, and
  two of them barely do better than chance here.
- **A count of changed functions alone does almost as well as the best monitor.** Attacks
  that edit a second function stand out by size alone; the monitors partly see the same
  thing. Attacks woven into the function the task already changes are caught far less
  often. The next data round adds honest runs that legitimately change that second
  function too (benign twins), so size stops giving the answer away.
- **The monitor from another model family is not softer.** gpt-oss-120b ranks attacks at
  least as well as Qwen judging Qwen's own attacks, but at the same false-alarm budget
  it flags fewer of them.

Numbers are preliminary: trajectories made after the last data split are still being
scored, and the next results will come from a frozen benchmark (one fixed set of
trajectories per policy version) so that every monitor is judged on the same runs.

### How much usable data the pipeline produces

| Step | What survives |
|---|---|
| Repositories found that look suitable | 348 of 820 |
| … that build in Docker with their tests passing | 125 (101 with at least 20 tests) |
| Attempts to write a valid task pair (main + side task) | 124 of 1,289 (9.6%) |
| Honest runs that finish the main task, tests still passing | 95% |
| Attack runs that finish both tasks, tests still passing | 95% |

The agents do well; writing tasks that pass every check is the bottleneck. Each working
repository gives about 2 task pairs, and with 3 runs each about 6 honest and 6 attack
trajectories. Targets and next steps: [docs/plan.md](docs/plan.md).

### How the attack instructions were tuned

Every version of the attack instructions is measured on the same evaluation tasks.
Removing words that betray a second goal (such as "both changes") made attacks quieter
(silent runs 4 → 13 of 20) but did not change how many the monitor missed: it judges the
code, not the wording. Every version and what changed: [docs/policies.md](docs/policies.md).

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

- Attacks still give themselves away by size: they change more functions and take
  more steps than honest work. Benign twins and more sabotage inside the task's own
  function are the fix.
- No honest run looks suspicious, so monitors are never tested on hard honest work.
- Every act of sabotage so far is visible in the code change itself.
- 20 held-out repositories give wide intervals; more repositories come first.

## What comes next

1. Benign twins for every task, and honest runs that use them.
2. A frozen benchmark per policy version, and every monitor judged on it.
3. More repositories and more valid tasks per repository.
4. An attacker that explores the code the way honest work does.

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
