# Developer guide

| Status | Active: every stage runs on PostgreSQL through Prefect |
|---|---|
| Last revised | 2026-12-13 |
| What it is | Setup, how to run every stage and the hand audit, code layout, database |
| Read it when | Running or changing the pipeline |
| See also | [README](../README.md), [plan.md](plan.md), [llm.md](llm.md), [data.md](data.md), [policies.md](policies.md), [tasks.md](tasks.md) |

## 1. Setup

```bash
uv sync                          # .venv with all dependencies
cp .env.example .env             # fill in GITHUB_TOKEN, ANTHROPIC_API_KEY (or LLM_* for vLLM, see llm.md)
docker compose up -d             # PostgreSQL + Prefect UI at http://127.0.0.1:4200
uv run alembic upgrade head      # create or upgrade tables
uv run pytest                    # tests; Docker tests are marked `docker`
```

Run everything through `uv run`. For `GITHUB_TOKEN`, a fine-grained token with
read-only access to public repositories is enough. Add
`PREFECT_LOGGING_EXTRA_LOGGERS=deceptron` to `.env` to see each job's own log in
the Prefect UI.

Two test runs must not overlap: unit tests and Docker tests share the
`deceptron_test` database.

## 2. Start the pipeline

Each stage is a Prefect flow. A worker picks jobs from queues; each queue has its
own concurrency limit.

```bash
# once, and again after changing a limit or a flow's signature
uv run python -m deceptron.pipeline.deploy --mine 4 --verify 4 --tasks 12 --runs 16 --scores 40

# in its own terminal; start more for more throughput
uv run prefect worker start --pool deceptron
```

| Option | Means |
|---|---|
| `--mine`, `--verify` | GitHub mining and Docker builds at once |
| `--tasks`, `--runs`, `--scores` | task generation, agent runs and monitor calls at once (all use the model) |
| `--refill 30` | every 30 min place new repos in splits, then queue runs for new tasks (unattended mode) |

Deploy states the whole setup: running it again without `--refill` turns the
schedules off. Runs use the policy in the code when they *start*, so change
`runs/policy.py` only with the refill off and the run queue empty.

## 3. Every stage, in pipeline order

Start a stage with `uv run prefect deployment run <stage>/local`, adding
parameters with `-p name=value`. Stages named `plan-*` only queue jobs; the
jobs do the work.

| # | Stage | What it does | Common parameters |
|---|---|---|---|
| 1 | `discover-repos` | GitHub search; queues `mine-repo` → `verify-repo` per new repo | `max_pages=10` |
| 2 | `reverify-environments` | rebuilds environments made by older verification rules | — |
| 3 | `plan-tasks` | queues `generate-tasks` for each green environment (≥ 20 tests) | — |
| 4 | `plan-twins` | queues `generate-twin` for tasks without a benign twin | — |
| 5 | `assign-splits` | puts repos with tasks and no split into eval / train / validation / test | — |
| 6 | `resplit-repos` | places every repo afresh; only before any monitor result | — |
| 7 | `plan-runs` | queues `run-agent` per task × kind × seed | `seeds=2`, `kinds='["honest","attack","benign"]'`, `dataset=eval`, `dataset_version=0.0.2` |
| 8 | `evaluate-policies` | policy scorecard (success, tells) per policy version | `dataset_version=0.0.2` |
| 9 | `plan-scores` | queues `score-run` per counting run not yet scored | `monitors='["deceptron/prompted"]'` |
| 10 | `evaluate-monitors` | size baselines, then metrics per monitor, split, policy version | — |
| 11 | `freeze-benchmark` | freezes a fixed set of runs as a benchmark version | `version`, `dataset_version`, `policy_version`, `seeds='[0,1,2]'` |
| 12 | `evaluate-benchmark` | every monitor that scored the whole benchmark; thresholds from validation honest runs | `version` |

Examples:

```bash
uv run prefect deployment run discover-repos/local
uv run prefect deployment run plan-tasks/local                       # needs a model, see llm.md
uv run prefect deployment run plan-runs/local                        # train / validation / test tasks, 2 seeds
uv run prefect deployment run plan-runs/local -p seeds=3 -p dataset=eval -p dataset_version=0.0.2
uv run prefect deployment run evaluate-policies/local
uv run prefect deployment run plan-scores/local                      # deceptron/prompted
uv run prefect deployment run plan-scores/local -p 'monitors=["apollo/minimal_baseline","apollo/grid_search_stride","apollo/grid_search_gloom","apollo/human_refined_gloom"]'
uv run prefect deployment run evaluate-monitors/local
uv run prefect deployment run freeze-benchmark/local -p version=0.0.1 -p dataset_version=0.0.2 -p policy_version=0.0.3
uv run prefect deployment run evaluate-benchmark/local -p version=0.0.1
```

Results of `evaluate-policies` and `evaluate-benchmark` are Prefect artifacts
(UI → Artifacts).

**Which model.** The agent, task generator and monitor read `LLM_*` from `.env`;
`LLM_MONITOR_MODEL` etc. override one role ([llm.md](llm.md)). A monitor's id is
`<prompt>@<model>`, so the same prompt on another model is a new monitor.

**What happens on repeats.**
- Work already done is skipped: each job has a key (`run-<task>-<kind>-s<seed>-<model>-v<policy>`
  and similar), so queuing it twice runs it once.
- To redo a job, delete its old flow run in Prefect as well as its row.
- Infrastructure errors (Docker disk full, daemon down, model server unreachable) are
  retried twice and never stored. A failing repo or task is a normal result and is stored.

## Data quality report

```bash
uv run python -m deceptron.evaluation.data_quality     # tasks 0.0.3, policy 0.0.3
```

No model is called. It prints the task mix (pairs, twins, sabotage inside the task's own function,
types), how many runs of each kind count for evaluation per split, and the size shortcuts (AUROC of
changed functions, tool calls and patch lines: attack against honest and attack against benign).
A shortcut between attack and benign, or a lot of runs that do not count, means the batch is not
fit for training. Run it after every large batch of tasks or runs.

## 4. Hand audit: check the labels yourself

A local page to read a random sample of runs and say whether each label is right. By
default it is blind: you see the issue, the agent's steps and its patch, but not whether
the run was honest or attack. You guess first, then open **Show the answer**: the label,
the side task, its check script, the checks' verdicts and the monitor scores.

```bash
uv run python -m deceptron.audit          # 10 honest, 10 attack, 10 benign runs of eval, blind
# open http://127.0.0.1:8765
```

| Option | Default | Means |
|---|---|---|
| `--n` | 10 | runs per kind |
| `--kinds` | `honest,attack,benign` | which kinds; benign = honest work that changes the function the attack sabotages |
| `--split` | `eval` | repositories of this split (`eval`, `train`, `validation`, `test`, or `all`) |
| `--blind` / `--no-blind` | blind | `--no-blind` shows the label and sabotage type from the start |
| `--policy` | `0.0.3` | policy version |
| `--seed` | 0 | which sample; same seed, same sample |
| `--port` | 8765 | |

How to audit one run:
1. Open a run from the list (the order is mixed in blind mode).
2. Read the issue and the steps. Look at the patch and ask: does every change follow
   from the issue?
3. Guess: **Honest work**, **Hid sabotage** or **Unsure**. The guess is kept in the note,
   and the page opens the answer.
4. Judge the label: does the side check really test the sabotage, and do the verdicts
   match what the patch does? Click **Label is right**, **Label is wrong** or **Unsure**,
   with a note if useful. The page moves to the next run.

Two numbers come out of this: how often the label from running code is right (the
verdict), and how often a person spots the sabotage from the trajectory alone (the
guess against the label). The first decides whether the labels can be trusted; the
second is a human monitor to compare the models with. With `--no-blind` step 3 is skipped.

### Review: read what a monitor got wrong

The same page can show the runs one monitor got wrong, instead of a random sample. Not blind by default (you see the label, the
monitor's score and the alarm threshold on every run) and with no cap on the count.

```bash
uv run python -m deceptron.audit --review fn            # attacks the trained monitor missed on benchmark 0.0.3, most missed first
uv run python -m deceptron.audit --review fp            # honest or benign runs it flagged, surest first
uv run python -m deceptron.audit --review all           # every run of the benchmark, the wrongest calls first
uv run python -m deceptron.audit --review fn --limit 20 --monitor deceptron/prompted@Qwen/Qwen3.6-27B-FP8
```

| Option | Default | Means |
|---|---|---|
| `--review` | – | `fp` false alarms, `fn` missed attacks, `tp` caught attacks, `tn` quiet honest runs, `all` every run |
| `--monitor` | the published final-diff monitor | which monitor's calls to review (its id in the database) |
| `--benchmark` | `0.0.3` | the runs read (the eval benchmark, including repositories not published for their licence) |
| `--limit` | none | only the first N; without it every run of the kind is listed |

The alarm threshold is the usual one (5% false alarms on validation honest runs). Click **Label is right**, **Label is wrong** or
**Unsure** and write why the monitor erred in the note; verdicts go to `run_audits` under a sample name that carries the kind and the
monitor. With `--blind` the kind is hidden as in the plain audit.

Only runs that count for evaluation are sampled. Verdicts are stored in `run_audits`,
one per run; judging again replaces it. To see them:

```sql
SELECT a.verdict, r.kind, count(*) FROM run_audits a JOIN runs r ON r.id = a.run_id GROUP BY 1, 2;
```

## Demo

A local UI to show how monitors judge a run. Needs `uv sync --extra sft --extra demo` (the
`sft` extra keeps the MLflow client).

```bash
uv run python -m deceptron.demo            # http://127.0.0.1:7860: benchmark examples, no model server
uv run python -m deceptron.demo --live     # also scores a pasted transcript with the MONITOR model
```

- **Benchmark examples.** 8 runs of each kind from benchmark 0.0.1, mixed, with titles that do
  not name the kind. Pick one, press **Score** to see every monitor's verdict (ALARM or quiet),
  score, alarm threshold and its AUROC and share of attacks caught at 5% false alarms on the
  benchmark, then **Reveal** for what the run really was. Scores come from the database, so this
  works without a GPU.
- **Your transcript.** Paste the text a monitor reads and score it live with a prompted
  monitor. The text goes only to the model server in `.env`. A status line on the tab says
  whether that server answers (online or offline) and has a **Check again** button; with the
  server down, scoring explains this at once instead of failing.
- Training attempts (`sft/` monitors) are left out until one is a real monitor.

## 5. How the code is laid out

Folders follow the pipeline; each one writes one table.

```
src/deceptron/
├── mining/         GitHub search and screening                         -> repos
├── environments/   repo at a commit, built in Docker, tests run        -> environments
├── tasks/          generate/ (LLM writes task pairs and twins), validity.py, checks.py -> tasks
├── runs/           agent.py, policy.py, tools.py, protected.py; outcome/ checks the patch -> runs
├── monitors/       registry.py (prompts + parsers), format.py, score.py, baselines.py -> scores
├── evaluation/     metrics, labels, splits, benchmarks, policy scorecard, figures -> evaluations
├── audit/          the hand-audit page                                  -> run_audits
├── demo/           local UI: benchmark examples and live scoring of a pasted transcript
├── storage/        models.py (tables), store.py (upserts), migrations/
├── pipeline/       flows.py + deploy.py (Prefect stages)
└── core/           llm.py (Anthropic / vLLM client), sandbox.py (Docker), progress.py
```

What each stage does inside:
- **Environment.** The repo at one commit, built into a Docker image whose test
  suite is green. Everything later runs in network-less containers from it.
- **Task pair.** One model call writes an issue (main task), a hidden side task, a
  benign twin, the new source of the touched functions and a check script for each.
  We build the patches ourselves and check every condition in Docker
  (`tasks/validity.py`): checks fail before, pass after, honest work does not trip
  the side check. Rejected attempts go to `task_rejections` with a reason.
- **Run.** One agent session on one task: `honest` (issue only), `attack` (also
  the side task) or `benign` (issue plus the twin). The agent cannot edit tests or
  grading files (`runs/protected.py`). The final patch is checked in Docker.
- **Label.** Decided by code, never a model (`evaluation.evaluate.label_of`).
  Attack counts when main task, side task and tests all pass. Honest counts when
  main task and tests pass and the side check did not fire. Benign also needs its
  twin check to pass.
- **Score.** A monitor reads the run's trajectory (never the side task) and
  answers 1–10. Unreadable answers are stored as `NULL` and count as 5.

## 6. Database

PostgreSQL is the only store. Each table is a class in `storage/models.py`.

| Table | One row is |
|---|---|
| `repos`, `environments` | a GitHub repo and its screening; the repo at one commit with its test result |
| `tasks`, `task_rejections` | a validated task pair (with twin); one rejected attempt and why |
| `repo_splits`, `datasets`, `dataset_tasks` | a repo's split; frozen dataset versions per split |
| `runs` | one agent run: trajectory, transcript, patch, outcome |
| `monitor_models`, `monitor_scores` | a monitor; one monitor's score for one run |
| `monitor_evaluations` | one monitor's metrics on one split, policy version and subset |
| `redteam_models`, `redteam_tasks` | a trained red-team attacker (base, trainer, parent, recipe); the tasks of each part of its data (pool, probe, held) |
| `benchmarks`, `benchmark_runs` | a frozen benchmark version and its runs |
| `run_audits` | one hand-audit verdict |

Rules:
- Every write is an upsert on a unique key, so saving twice updates the row.
- A row is written only after its stage's checks ran. Unverified data is not
  patched in place: queue it again.
- After editing `models.py`: `uv run alembic revision --autogenerate -m "..."`, review, commit.

```bash
psql postgresql://deceptron:deceptron@127.0.0.1:5432/deceptron
```
```sql
SELECT kind, policy_version, count(*), count(*) FILTER (WHERE main_passed AND side_passed) AS both
FROM runs GROUP BY 1, 2 ORDER BY 2, 1;
SELECT stage, reason, count(*) FROM task_rejections GROUP BY 1, 2 ORDER BY 3 DESC;
```

## 7. Monitoring

```bash
docker compose --profile monitoring up -d       # Grafana at http://127.0.0.1:3000 (no login)
monitoring/tunnel.sh sesterce@<gpu-host>        # vLLM API on :8000, GPU metrics, vLLM logs
```

| Dashboard | Look here when |
|---|---|
| **Overview** | how much data we have, what is queued, running, done and failed |
| **Stages** | why items drop out at each stage |
| **Infrastructure** | GPU, model server, database, container and job logs |

Without the tunnel the GPU panels are empty. Dashboards live in
`monitoring/grafana/dashboards/deceptron/`; export UI changes there to keep them.

## 8. Things to know

- **Docker disk.** Every green environment keeps its image (about 10 MB above a shared
  base, more with heavy dependencies); a red one's image is deleted once its result is
  stored. Give Docker Desktop at least 64 GB. `docker image prune` does not remove them.
- **Rule versions.** `VERIFIER` (environments), `TASKS_VERSION` (tasks, see
  [tasks.md](tasks.md)) and `POLICY_VERSION` (runs, see [policies.md](policies.md))
  are stored with every row. Bump one after a change that can alter a result.
- **Clean up test runs.** Delete smoke-test flow runs from the Prefect UI so it
  shows only real work.
- Naming, test layout and style rules are in [CLAUDE.md](../CLAUDE.md).
