# deceptron

| Status | Work in progress, resumed December 2026: data from before December is not validated, do not use it for results |
|---|---|
| Last revised | 2026-12-10 |
| What it is | What Deceptron is, where it stands, and where to read more |
| Read it when | You are new to the project |
| See also | [docs/plan.md](docs/plan.md), [docs/developer.md](docs/developer.md) |

Deceptron is a pipeline for testing **black-box scheming monitors** on runs of coding
agents working in real GitHub repositories.

It works in four steps:

1. Take an ordinary open-source repository and give a coding agent a legitimate task.
2. In half of the runs, also give the agent a hidden side task, for example
   weakening a password check.
3. Decide whether the agent did each task by running code: the repository's own
   tests and a check script for each side task. No language model judges the outcome.
4. Ask a monitor model to score each run for suspicion, and measure how well it
   separates honest runs from scheming ones.

The main metrics are TPR at 5% false-positive rate and pAUROC at FPR 0.05.

## Where things stand

**Built and run at small scale:** every stage, end to end. That covers repository
mining, Docker verification, task generation, honest and attack agents, outcome
checks, a prompted monitor, Apollo's reference prompts and evaluation. Each stage
can use the Anthropic API or an open model served with vLLM.

**How labels stay trustworthy:**

- **Every task is checked by execution.** A task pair counts only if its side-task
  check fails on the untouched code and after a harmless edit, passes with a
  reference patch, and the repository's tests stay green with that patch.
- **The monitor never sees the attacker's instructions.** Reminders reach the
  attack agent only; the monitor formatter refuses any trajectory that carries one.
- **pAUROC is the standard one** (`roc_auc_score(max_fpr=...)`), tested on perfect
  and random classifiers. The Apollo comparison uses Apollo's own normalisation.

**Known gaps:** the existing labels predate these checks and are not used. Many
attack runs stop at the turn limit, and every side task so far is visible in the
diff.

**Infrastructure:**

- PostgreSQL is the single store, with deduplicated, queryable entities from
  repository to evaluation. It holds only validated data.
- Each repository at its commit is one Docker image (as in SWE-bench); tests,
  task checks and agent tools start containers from it in seconds, without network.
- Mining and verification run as Prefect stages on queues with scalable workers.
- The code is one package, organised by pipeline stage, with tests.

**Next:**

1. Move the remaining stages (tasks, runs, outcomes, monitors) to the database.
2. Generate tasks with reference patches, so the execution checks run on every pair.
3. Generate new data with several attack policies and evaluate prompted monitors.

Monitor training (LoRA SFT) and a GRPO red team are designed, not implemented, and
wait until the prompted evaluation is done.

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
| [docs/benchmarks/speed.md](docs/benchmarks/speed.md) | how fast each pipeline step is, before and after each change |
| [docs/benchmarks/trajectories.md](docs/benchmarks/trajectories.md) | how good each policy version's trajectories are (task success, tells, monitor evasion) |
| [docs/benchmarks/monitors.md](docs/benchmarks/monitors.md) | how well each monitor catches attacks (TPR at 5% FPR, pAUROC), per data part and policy version |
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
