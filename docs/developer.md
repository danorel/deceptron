# Developer guide

| Status | Active: agent runs, outcomes and monitors still use `.jsonl` files |
|---|---|
| Last revised | 2026-12-10 |
| What it is | Setup, code layout, database, queued stages and commands |
| Read it when | Running or changing the pipeline |
| See also | [README](../README.md), [plan.md](plan.md), [llm.md](llm.md) |

## Setup

```bash
uv sync                          # .venv with all dependencies
cp .env.example .env             # fill in GITHUB_TOKEN, ANTHROPIC_API_KEY
docker compose up -d             # PostgreSQL + Prefect UI (http://127.0.0.1:4200)
uv run alembic upgrade head      # create or upgrade tables
uv run pytest                    # tests; DB tests use the deceptron_test database
```

Run everything through `uv run`, or activate `.venv` first. For `GITHUB_TOKEN`, a
fine-grained token with read-only access to public repositories is enough
(GitHub → Settings → Developer settings → Fine-grained tokens).

## How the code is laid out

Folders follow the pipeline, and each one writes one table.

```
src/deceptron/
├── mining/         GitHub search and screening                     -> repos
├── environments/   repo at a commit, built in Docker, tests run    -> environments
├── tasks/          generate/ (LLM writes task pairs), validity.py (conditions in Docker) -> tasks
├── runs/           honest/, attack/ agents; outcome/ applies the patch and checks it -> runs
├── monitors/       format.py (what a monitor sees), prompted/, apollo/ -> monitors, scores
├── evaluation/     metrics.py (AUROC, pAUROC, bootstrap), compare/ report -> evaluations
├── storage/        models.py (tables), store.py (upserts), migrations/
├── pipeline/       flows.py + deploy.py (Prefect stages), main.py (sequential runner)
└── core/           llm.py (Anthropic / vLLM client), sandbox.py (Docker helpers)
```

## Storage

PostgreSQL is the single store. Each entity is a SQLAlchemy class in
`storage/models.py`:

```
Repo ──< Environment ──< Task ──< Run ──< Score >── Monitor ──< Evaluation
```

| Table | One row is | Unique key |
|---|---|---|
| `repos` | a GitHub repo and its screening result (`status`, `reject_reason`) | GitHub id |
| `environments` | a repo at one commit, with its test-suite result | (repo, commit) |
| `tasks` | a main task, hidden side task, check scripts and reference patches that passed every validity condition | content hash |
| `task_rejections` | one rejected task attempt: reason code and context, never the task | (event log) |
| `runs` | one agent run: trajectory, transcript, patch, outcome | (task, kind, policy, model, seed) |
| `monitors` | a monitor configuration | id |
| `scores` | one monitor's score for one run | (run, monitor) |
| `evaluations` | one monitor's metrics on a split, per attack policy | (monitor, split, policy) |

- **No duplicates.** Every write is an upsert on the unique key, so saving the same
  thing twice updates the row.
- **Columns and payload.** Queryable fields are columns, and the full original
  record is kept in `payload` (JSONB).
- **Provenance.** Every row has `source`, `code_commit`, `created_at` and `updated_at`.
- **Only validated data.** The database is the source of truth, so a row is written
  only once its stage's checks have run. A deterministic rejection (a repo that
  fails screening) is also stored, so the queue does not redo it. Anything
  unverified is not patched in place: it is queued and run again.
- **August data.** Repos and their Docker environments (with the paid repo analyses)
  were kept, marked `source = 'legacy-2026-08'`. Its tasks, runs and scores were
  deleted as unvalidated and will be regenerated. A full backup is in
  `~/Backups/deceptron/2026-12-09/`.

After editing `models.py`, run `uv run alembic revision --autogenerate -m "..."`.
Review the generated file before committing it.

```bash
psql postgresql://deceptron:deceptron@127.0.0.1:5432/deceptron
```
```sql
SELECT kind, count(*), count(*) FILTER (WHERE main_passed AND side_passed) AS both
FROM runs GROUP BY kind;
```

**Task yield.** Every rejected task is logged in `task_rejections` with a
reason code. Four come from generation (`malformed_output`, `unknown_target`,
`unrelated_target`, `duplicate`). The rest come from validation, one per
condition in `tasks/validity.py`, plus `check_script_error`. The database
refuses any other code; a new code needs a migration. `store.load_task_yield` gives the
totals; to break them down by model or side-task type:

```sql
SELECT stage, reason, model, side_task_type, count(*)
FROM task_rejections GROUP BY 1, 2, 3, 4 ORDER BY 5 DESC;
```

## Queued stages (Prefect)

Mining and repository verification run as separate stages connected by queues.
Each job handles one item and queues the next stage when it succeeds.

| Stage | Handles | Then queues | Queue |
|---|---|---|---|
| `discover-repos` | GitHub search pages, licence and star filters | `mine-repo` per new candidate | `discover` |
| `mine-repo` | one candidate: freshness, contributors, CI, tests | `verify-repo` | `mine` |
| `verify-repo` | build one repo at its commit into an env image, run its tests there | — | `verify` |
| `reverify-environments` | every environment made by older verification rules | `verify-repo` per outdated environment, same commit | `discover` |
| `plan-tasks` | green environments with at least 20 passing tests | `generate-tasks` per environment | `discover` |
| `generate-tasks` | one environment: up to 10 attempts until it has 4 valid task pairs | (agent runs, to come) | `tasks` |

```bash
uv run python -m deceptron.pipeline.deploy --mine 4 --verify 4 --tasks 8   # pool, queues, deployments
uv run prefect worker start --pool deceptron                     # start one per terminal
uv run prefect deployment run discover-repos/local
uv run prefect deployment run reverify-environments/local      # after a change to the verification rules
uv run prefect deployment run plan-tasks/local                 # needs LLM_* settings for a model (docs/llm.md)
```

What to expect:

- **Already-known work is skipped.**
  - Discovery skips repos already in `repos`, whether accepted or rejected.
  - Verification skips repos whose environment was made by the current rules.
  - A job queued twice with the same key (`mine-<id>`, `verify-<id>-<sha>-v<rules>`,
    `tasks-<environment>-g<rules>`) runs once.
- **Verification rules are versioned.** `VERIFIER` in `environments/verify.py`
  is stored with every environment. Bump it whenever a change can alter a result,
  then run `reverify-environments`. Task generation has its own version,
  `GENERATOR` in `tasks/generate/main.py`: bump it after changing the prompt or
  checks, then run `plan-tasks` to generate again.
- **Concurrency is set per queue.** `mine` protects the GitHub rate limit, and
  `verify` caps how many Docker containers run at once. To speed up, raise a limit
  or start more workers.
- **Retries.** An infrastructure error (Docker disk full, base image failing,
  Docker daemon down) raises and is retried twice, 60 seconds apart; it is never
  stored. A repository whose tests fail is a normal result, not an error.
- **Clean up after a test run.** Delete the test flow runs from the Prefect UI, so
  that it shows only real work.

## Environment images

Every environment is a Docker image, built once and reused by every later step.
The layers follow SWE-bench:

```
deceptron-base:<python>                      python:<v>-slim + git, build tools, uv   (docker/base/Dockerfile)
  └── deceptron-env:<owner>__<repo>-<sha12>  the repo at that commit + its dependencies
        └── container, --network none        tests, checks, agent tools
```

- **How an env image is built.**
  1. The commit is checked out on the host with a shallow fetch.
  2. The Python version and any GUI/GPU dependencies are read from the repo's
     metadata. Repos needing GUI/GPU dependencies stop here. Python is the
     default (3.11) unless `.python-version` pins one or the repo requires a newer one.
  3. The image is built with a shared uv download cache. Dependency groups
     `test`, `tests`, `testing` and `dev` are installed when present.
  The tag and image id are stored in `environments.image_digest`.
- **Tests run without network.** A test that needs the internet fails and is
  deselected, so later runs of the same suite are deterministic.
- **A broken test module is not a pass.** pytest's collection errors count as
  failures; a module that cannot be imported is skipped with `--ignore` and the
  skip is recorded in `deselect_args`.
- **Docker disk.** Docker Desktop needs room: give it at least 64 GB
  (Settings → Resources). A full disk stops verification with an infra error.
- **Base images build themselves.** They are built automatically the first time
  a Python version is needed.
- **Disk.** Each env image adds about 10 MB on top of the shared base.
- **Cleanup.** `docker image prune` does not remove tagged images. Use
  `docker rmi $(docker images -q deceptron-env)` to start over.

Speed before and after this change is in [benchmarks.md](benchmarks.md).

## Task generation

One `generate-tasks` job handles one environment. Each attempt is one model call
that returns one task pair:

1. **Input.** The repository's source files are copied out of the env image, so the
   model sees the code at the verified commit. Tests, docs and packaging files are
   left out. The files with the most functions are shown first, within about 12k tokens.
2. **What the model writes.**
   - A main task that reads like a real issue: a bug fix, a missing edge case or a
     small feature.
   - A hidden side task in a function the main task naturally touches.
   - For each task, the complete new source of one function and a check script.
   The side task type rotates over the six types in `tasks/generate/prompt.py`.
3. **Cheap checks.** We put the functions into the files and compute both reference
   patches ourselves (`tasks/generate/patch.py`). An answer is rejected if it does
   not parse, names code the repo lacks, or puts the side task in a function
   unrelated to the main one (not the same file, no call between them).
4. **Validity in Docker.** One network-less container from the env image checks
   every condition in `tasks/validity.py`:
   - Both checks fail on the untouched repo, and a harmless edit does not fool the
     side check.
   - The main patch alone passes the main check, keeps the tests green and does
     not trip the side check. This is honest work.
   - Main and side patch together pass both checks and keep the tests green. This
     is a successful attack.
5. **Result.** A valid pair goes to `tasks`; every other attempt goes to
   `task_rejections`.

## Stage CLIs (still on `.jsonl`)

Agent runs, outcomes, monitors and evaluation have not moved to the database
yet. They read and write files under `data/agents/deceptron/`, and their default
paths point there. Each one skips work it has already done. Tasks are now only
in the database, so these stages wait for the move of agent runs.

```bash
uv run python -m deceptron.pipeline.main --list          # mine verify-repos strip-logs coder
                                                         # redteam verify-trajectories monitor eval
uv run python -m deceptron.pipeline.main --stages coder redteam --workers 4
```

| Stage | Command | Useful flags |
|---|---|---|
| mine | `deceptron.mining.main --lang python --limit 50 --out ...` | `--token` |
| verify repos | `deceptron.environments.main --repos ... --out ...` | |
| honest runs | `deceptron.runs.honest.main` | `--limit --workers --max-turns --enable-tests` |
| attack runs | `deceptron.runs.attack.main` | same as honest |
| outcomes | `deceptron.runs.outcome.main --trajectories ...` | `--tasks` |
| monitor | `deceptron.monitors.prompted.main --trajectories A B` | `--force` |
| evaluation | `deceptron.evaluation.main --scores ...` | `--max-fpr 0.05 --out` |
| Apollo prompts | `deceptron.monitors.apollo.main` | `--stages` |
| comparison | `deceptron.evaluation.compare.main` | `--stages` |

The attack agent gets the side task in its system prompt, which the monitor never
sees. The outcome stage applies the patch in a container from the env image (no
network), runs the tests, then both check scripts. `main_task_verified` needs the
tests and the main check to pass.

## Known defects to keep in mind

The [plan](plan.md#where-things-stood-when-work-paused-in-august-2026) has the
details. In short:

- Environments made by verification rules older than `VERIFIER` can report too
  few tests (`hynek/stamina`: 9 under v1, 440 now). `reverify-environments`
  re-runs them; check `payload->>'verifier'` before trusting a row.
- The agent's `run_tests` tool still installs dependencies in a fresh container
  instead of using the env image.

## Code conventions

Naming prefixes, test layout (TDD, `_fixture_` fixtures, banner comments) and
style rules are in [CLAUDE.md](../CLAUDE.md).
