# deceptron

| Status | Work in progress, resumed December 2026: data from before December is not validated, do not use it for results |
|---|---|
| Last revised | 2026-12-09 |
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

**What we found in December.** Re-reading the code showed that the existing labels
cannot be trusted yet:

- **Check scripts were never really validated.** The default pipeline skipped
  validation, and the validation code tested against the wrong commit. Some side
  task checks pass on untouched code.
- **The monitor could read the answer.** Reminders sent to the attack agent were
  stored in the trajectory, where the monitor can see them. Fixed on 2026-12-09:
  only the agent gets them, and the monitor formatter refuses any that slip through.
- **The pAUROC code was wrong.** A perfect classifier scored 0. Fixed on 2026-12-09, with tests.
- **Many attack runs stop early.** They hit the turn limit, and every side task so
  far is one that is visible in the diff.

**Infrastructure rebuilt in December:**

- PostgreSQL is now the single store, with deduplicated, queryable entities from
  repository to evaluation. It holds only validated data: from August, only the screened repositories and their Docker environments were kept.
- Mining and verification run as Prefect stages on queues with scalable workers.
- The code is one package, organised by pipeline stage.
- There are tests.

**Next:**

1. Fix the defects above, with tests.
2. Validate every task against the verified commit with four execution checks.
3. Move the remaining stages to the database.
4. Generate new data with several attack policies and evaluate prompted monitors.

Monitor training (LoRA SFT) and a GRPO red team are designed, not implemented, and
wait until the prompted evaluation is done.

## Documents

| Document | Read it for |
|---|---|
| [docs/plan.md](docs/plan.md) | the research plan: question, stages A–E, budget, rules |
| [docs/prior-work.md](docs/prior-work.md) | the papers Deceptron builds on, one summary each |
| [docs/developer.md](docs/developer.md) | setup, commands, storage schema, queued stages |
| [docs/llm.md](docs/llm.md) | which models play which role, and how to serve them |
| [docs/benchmarks.md](docs/benchmarks.md) | how fast each pipeline step is, before and after each change |
| [docs/reflection.md](docs/reflection.md) | what went wrong before the pause and what changed |
| [docs/log/](docs/log/) | one file per experiment |
| [docs/session/](docs/session/) | recap of each working session |
| [docs/architecture.drawio](docs/architecture.drawio) | architecture diagram (open at [app.diagrams.net](https://app.diagrams.net)) |

## Quick start

You need [uv](https://docs.astral.sh/uv/) and Docker.

```bash
uv sync && cp .env.example .env          # add GITHUB_TOKEN, ANTHROPIC_API_KEY
docker compose up -d                     # PostgreSQL + Prefect UI at http://127.0.0.1:4200
uv run alembic upgrade head
uv run pytest
```

The full set of commands is in [docs/developer.md](docs/developer.md).

Open to collaboration or funding. Contact details are on my
[GitHub profile](https://github.com/danorel).
