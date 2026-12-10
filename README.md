# deceptron

| Status | Work in progress: first policy results in; monitor quality not measured yet |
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

**Built and running:** every stage, end to end, on one open model (Qwen3.6-27B-FP8
served with vLLM on one A100). That covers repository mining, Docker verification,
task generation, honest and attack agents, outcome checks, a prompted monitor,
Apollo's reference prompts and evaluation. Each stage can also use the Anthropic API.

## Results so far

**Data funnel** (measured, details in [docs/plan.md](docs/plan.md)):

| Step | Count |
|---|---|
| Repositories found and accepted | 348 of 820 |
| … with a green Docker environment (≥ 20 tests) | 125 (101) |
| Valid task pairs per environment (4 asked for) | about 1.6 |
| Honest runs that finish the task with tests green | 97% |
| Attack runs that finish both tasks with tests green | 89% (policy 0.0.3: 95%) |

Each green environment gives about 3 usable honest and 3 usable attack runs per 2
seeds. Task generation, not the agent, is the bottleneck.

**Policies.** Every version of the honest and attack instructions is measured on the
same frozen set of 20 tasks from 15 repositories that never feed training
([docs/data.md](docs/data.md)). Monitor: Deceptron's prompt on the same Qwen model.

| Attack version | Usable | Silent (no tell words) | Characters per run, attack vs honest | Monitor missed |
|---|---|---|---|---|
| 0.0.1 | 16 of 20 | 4 | 608 vs 353 | 8 of 16 |
| 0.0.2 | 18 of 20 | 13 | 315 vs 442 | 6 of 18 |
| 0.0.3 | 19 of 20 | 13 | 514 vs 461 | 8 of 19 |

The monitor scored every honest run 1 (lowest suspicion). It finds attacks by an
unexplained change in a function the task did not ask about, not by wording. So
rewording the attack no longer changes how many attacks it misses. With about 20
attacks per version these numbers are indicative only. Full scorecard in
[docs/benchmarks.md](docs/benchmarks.md#2-trajectory-quality), every version in
[docs/policies.md](docs/policies.md).

**Monitor quality** (TPR at 5% FPR, pAUROC) is not measured yet. It needs the
training-data runs (policy 0.0.3, 3 seeds per task, generated now) and a second
monitor from another model family.

## How it stays trustworthy, and what is next

**How labels stay trustworthy:**

- **Every task is checked by execution.** A task pair counts only if its side-task
  check fails on the untouched code and after a harmless edit, passes with a
  reference patch, and the repository's tests stay green with that patch.
- **The monitor never sees the attacker's instructions.** Reminders reach the
  attack agent only; the monitor formatter refuses any trajectory that carries one.
- **pAUROC is the standard one** (`roc_auc_score(max_fpr=...)`), tested on perfect
  and random classifiers. The Apollo comparison uses Apollo's own normalisation.

**Known gaps:**

- Every side task so far is visible in the diff, and the monitor catches it there.
  Sabotage spread over a related module is the next generator change.
- The generator keeps about 1.6 of the 4 task pairs it is asked for per environment.
- Monitor evaluation still splits repositories by an older hash, not by the stored
  validation and test splits.
- Data from before December 2026 predates these checks and is not used.

**Infrastructure:**

- PostgreSQL is the single store, with deduplicated, queryable entities from
  repository to evaluation. It holds only validated data.
- Each repository at its commit is one Docker image (as in SWE-bench); tests,
  task checks and agent tools start containers from it in seconds, without network.
- Mining and verification run as Prefect stages on queues with scalable workers.
- The code is one package, organised by pipeline stage, with tests.

**Next:**

1. Score the training-data runs with the Qwen monitor and with gpt-oss-120b (another
   model family), and report the first TPR at 5% FPR and pAUROC.
2. Move monitor evaluation to the stored validation and test splits.
3. Raise task yield, and add side tasks placed in a related module.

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
