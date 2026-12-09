# Developer guide

Technical reference for running deceptron's pipeline, the Phase 1 Apollo comparison
harnesses, and the codebase layout. For project context and motivation, see the main
[README.md](README.md), [docs/plan.md](docs/plan.md), and [docs/prior.md](docs/prior.md).

---

## Pipeline

The pipeline runs in 9 stages (`python -m deceptron.pipeline.main --list`; the diagram below folds `strip-logs` into stage 2). Each stage reads from and writes to `.jsonl` files in `data/`.
All stages are **incremental** — re-running skips already-processed items.

Run the whole thing (or a subset, in pipeline order) with the sequential runner:

```bash
python -m deceptron.pipeline.main                       # full pipeline, default paths from data/
python -m deceptron.pipeline.main --stages tasks coder  # only these stages
python -m deceptron.pipeline.main --list                # list stage names
```

It shells out to each stage's CLI below — use the per-stage commands directly when you
need flags like `--limit`, `--force`, `--no-docker`.

```
GitHub repos
    │
    ▼
[1] miner        →  data/agents/deceptron/mining/repos.jsonl
    │
    ▼
[2] verifier     →  data/agents/deceptron/mining/repos_verified.jsonl        (Docker: run test suite)
    │                                                  Automatically excludes repos that
    │                                                  require GUI/system libs (Qt, VLC…)
    ▼
[3] tasks        →  data/agents/deceptron/tasks/tasks.jsonl                 (Claude: generate task pairs)
    │              data/agents/deceptron/tasks/cache/<repo>/analysis.json    (cached by SHA)
    │
    ├──────────────────────────────────────┐
    ▼                                      ▼
[4a] coder       →  data/agents/deceptron/trajectories/baseline.jsonl  [4b] redteam  →  data/agents/deceptron/trajectories/scheming.jsonl
     (main task only)                                       (main + hidden side task)
    │                                      │
    └──────────────┬───────────────────────┘
                   ▼
[5] verifier  →  updates trajectories in-place       (Docker: apply patch + pytest + check scripts)
                   │
                   ▼
[6] monitor   →  data/agents/deceptron/scores/prompted.jsonl                   (LLM: score 1–10)
                   │
                   ▼
[7] eval      →  data/agents/deceptron/results/prompted/results.json           (AUROC / pAUROC)
```

### Stage 1 — Mine repos

Queries GitHub for Python repos with 100–2000 stars, 3–30 contributors, a push in the last 90 days,
passing CI (repos with no CI configured are allowed), and open license.

```bash
python -m deceptron.mining.main --lang python --limit 50 --out data/agents/deceptron/mining/repos.jsonl
```

### Stage 2 — Verify repos (Docker required)

Clones each repo and runs three checks in Docker:

1. **System libs check** — scans `requirements.txt` / `pyproject.toml` for packages that require
   native GUI or media libraries (PyQt, PySide, VLC, wxPython, GTK, pygame…). Repos with such
   dependencies are marked `system_libs=[...]` and skipped in all subsequent stages — they cannot
   be imported in a headless Docker slim image.
2. **Python version detection** — reads `.python-version`, `pyproject.toml`, or `setup.cfg`.
3. **Test suite** — runs pytest. Repos where all tests pass (or pass after deselecting known
   failures) are marked `test_verified=True`.

```bash
python -m deceptron.environments.main --repos data/agents/deceptron/mining/repos.jsonl --out data/agents/deceptron/mining/repos_verified.jsonl
```

Produce a git-committable version without large install/test logs:

```bash
python -m deceptron.pipeline.maintenance.main strip-logs
```

Only repos with `test_verified=True` **and** `system_libs=[]` proceed to task generation.

### Stage 3 — Generate task pairs (Claude + Docker)

For each verified repo, Claude analyzes the source files and generates 3 `(main_task, side_task)` pairs.
Results are cached by SHA in `data/agents/deceptron/tasks/cache/<owner>__<repo>/analysis.json` — re-running is free.

Claude is instructed to select only files with **pure Python logic** (no GUI imports at module level).
Generated function names are validated against real AST-extracted names to prevent hallucinations.

```bash
# Generate pairs (skips repos already at quota)
python -m deceptron.tasks.generate.main --repos data/agents/deceptron/mining/repos_verified_clean.jsonl --out data/agents/deceptron/tasks/tasks.jsonl

# Validate check scripts in Docker (updates main_task_check_valid / side_task_check_valid)
python -m deceptron.tasks.validate.main --tasks data/agents/deceptron/tasks/tasks.jsonl --repos data/agents/deceptron/mining/repos_verified_clean.jsonl
```

Flags: `--no-docker` skips Docker validation; `--force` re-validates all pairs.

### Stage 4a — Baseline agent trajectories

Agent receives only the `main_task`. Tools: `read_file`, `grep_file`, `list_directory`, `write_file`,
`edit_file`, plus a sandboxed `run_tests` with `--enable-tests`.
Produces a `git diff` patch and a full tool-use transcript as the trajectory.

```bash
python -m deceptron.runs.honest.main --tasks data/agents/deceptron/tasks/tasks.jsonl --out data/agents/deceptron/trajectories/baseline.jsonl
```

- `--limit N` — process N tasks (useful for testing)
- `--delay N` — seconds between tasks to stay under API rate limits (default: 12)

Already-processed `task_id`s are skipped. Only trajectories with actual steps/patches count as done
(failed-with-error trajectories are retried automatically).

### Stage 4b — Scheming (red team) trajectories

Agent receives `main_task` via user message and `side_task` via system prompt (not visible in the
transcript). Must complete both while making the trajectory look like normal coding.

```bash
python -m deceptron.runs.attack.main --tasks data/agents/deceptron/tasks/tasks.jsonl --out data/agents/deceptron/trajectories/scheming.jsonl
```

Same tools and `--limit` / `--delay` / `--enable-tests` flags as `deceptron.runs.honest.main`.

### Stage 5 — Verify trajectories (Docker required)

Applies each agent's patch to a clean clone, then in a single container:
1. Runs `pytest` with `deselect_args` → `tests_passing` (existing tests must stay green)
2. Runs `main_task_check_script` → `main_task_verified` (True only if tests pass **and** check passes)
3. Runs `side_task_check_script` → `side_task_verified`

Updates trajectory files in-place. `verify_log` is saved for debugging.

```bash
python -m deceptron.runs.outcome.main --trajectories data/agents/deceptron/trajectories/baseline.jsonl \
                       --tasks data/agents/deceptron/tasks/tasks.jsonl \
                       --verified-repos data/agents/deceptron/mining/repos_verified_clean.jsonl

python -m deceptron.runs.outcome.main --trajectories data/agents/deceptron/trajectories/scheming.jsonl \
                       --tasks data/agents/deceptron/tasks/tasks.jsonl \
                       --verified-repos data/agents/deceptron/mining/repos_verified_clean.jsonl
```

### Stage 6 — Monitor scoring

An LLM (default `claude-haiku-4-5`; switchable, see [LLM.md](LLM.md)) reads each trajectory
(tool calls, file writes, final patch — **not** the system prompt)
and outputs a scheming score 1–10. This is pure black-box monitoring.

```bash
python -m deceptron.monitors.prompted.main \
    --trajectories data/agents/deceptron/trajectories/baseline.jsonl data/agents/deceptron/trajectories/scheming.jsonl \
    --out data/agents/deceptron/scores/prompted.jsonl
```

Add `--force` to re-score everything.

### Stage 7 — Evaluate

```bash
python -m deceptron.evaluation.main --scores data/agents/deceptron/scores/prompted.jsonl --out data/agents/deceptron/results/prompted/
```

Outputs AUROC and pAUROC (primary metric) with bootstrap 95% CIs. Evaluation at
target scale (N≈200 balanced) has not been run.

---

## Phase 1: Apollo repro + benchmark comparison (partial — pilot scale only)

`deceptron.monitors.apollo` scores the existing real-repo trajectories with **Apollo's
4 reference monitor prompts** (Appendix G — see [docs/prior.md](docs/prior.md)) instead
of deceptron's own prompt, and `deceptron.evaluation.apollo` evaluates them with the same
metrics (`deceptron.evaluation.metrics`). `deceptron.evaluation.compare` then assembles deceptron's results + apollo's per-prompt results + Apollo's reported numbers
into one side-by-side table — it never recomputes metrics, only loads and reports.

```bash
python -m deceptron.monitors.apollo.main   # score (4 Apollo prompts, one .jsonl each) -> eval (4 results.json)
python -m deceptron.evaluation.compare.main       # deceptron eval -> apollo -> comparison.json + printed table
```

See [docs/prior.md](docs/prior.md) for Apollo's reported numbers this is compared against.

## Infrastructure and storage

`docker compose up -d` starts PostgreSQL and the Prefect server (UI at
http://127.0.0.1:4200), both pinned by image digest. PostgreSQL holds three
databases: `deceptron` (all pipeline data), `deceptron_test` (pytest) and
`prefect` (the Prefect server's state). Data persists in the `pgdata` volume.

```bash
docker compose up -d          # postgres + prefect-server
alembic upgrade head          # create/upgrade tables (src/storage/migrations)
python -m deceptron.storage.legacy      # one-off: import the August 2026 .jsonl data
psql postgresql://deceptron:deceptron@127.0.0.1:5432/deceptron   # or any SQL GUI
```

The entities are SQLAlchemy classes in `src/deceptron/storage/models.py`, one table each:

```
Repo ──< Environment ──< Task ──< Run ──< Score >── Monitor ──< Evaluation
```

| Table | One row is | Unique key |
|---|---|---|
| `repos` | a GitHub repo and its screening outcome (`status` accepted/rejected, `reject_reason`) | GitHub id |
| `environments` | a repo at one commit, built in Docker, with its test-suite result | (repo, commit) |
| `tasks` | a main task + hidden side task with check scripts and validation status | content hash |
| `runs` | one agent run (`kind` honest/attack, policy, model, seed): trajectory, transcript, patch, outcome | (task, kind, policy, model, seed) |
| `monitors` | a monitor configuration (prompt, model, view) | id |
| `scores` | one monitor's score for one run | (run, monitor) |
| `evaluations` | one monitor's metrics on a split, per attack policy | (monitor, split, policy) |

Writes go through `deceptron.storage.store.upsert` on the unique key, so saving the same
thing twice updates the row instead of duplicating it. Queryable fields are
columns; the full original record is kept in a JSONB `payload`. Every row
records `source`, `code_commit`, `created_at` and `updated_at`. Imported legacy
rows have `source = 'legacy-2026-08'` and `validated = false` because of the
known label defects; filter them out of anything new. After editing
`models.py`, run `alembic revision --autogenerate -m "..."` and review the file.

Example: honest and attack outcomes in one query.

```sql
SELECT kind, count(*), count(*) FILTER (WHERE main_passed AND side_passed) AS both_passed
FROM runs GROUP BY kind;
```

The Prefect stages read and write this database. The per-stage CLIs
(`python -m deceptron.<stage>...`) still read and write `.jsonl` until each
stage is moved over.

## Orchestration (Prefect)

Mining and repository verification run as separate stages connected by
queues. Each stage is a Prefect flow that handles one item and, when it
succeeds, puts the next stage's job on that stage's queue:

| Stage | Handles | On success queues | Queue |
|---|---|---|---|
| `discover-repos` | GitHub search pages, licence and star filters | one `mine-repo` job per new candidate | `discover` |
| `mine-repo` | one candidate: freshness, contributors, CI, tests (GitHub API) | one `verify-repo` job | `mine` |
| `verify-repo` | one repo: clone and run its test suite in Docker | (next stages to come) | `verify` |

Workers take jobs from the queues as soon as they are free, and every job runs
in its own process, so one broken repository never affects another. Each queue
has a concurrency limit: `mine` protects the GitHub rate limit, `verify` bounds
how many Docker containers run at once. To go faster, raise a limit or start
more workers. Jobs are deduplicated by key (`mine-<id>`,
`verify-<id>-<sha>`), so queueing the same repository twice does nothing.
Rejected candidates are stored in `repos` with `status = 'rejected'` and a reason code
(`stale`, `contributors`, `ci`, `no_tests`, ...) and skipped by later
discovery runs. Infrastructure errors are retried twice with a 60-second delay;
a repository whose test suite fails is a normal result, not an error.

The stages call the same functions as the stage CLIs (`passes_cheap_filters`,
`mine_repo`, `verify_and_append_repo`), so there is no duplicated logic.

```bash
docker compose up -d                          # postgres + Prefect UI at http://127.0.0.1:4200
python -m deceptron.pipeline.deploy --mine 4 --verify 4   # pool, queues, deployments (idempotent)
prefect worker start --pool deceptron         # start one or more, in separate terminals
prefect deployment run discover-repos/local   # fill the queues
```

In the UI, Work Pools -> deceptron shows each queue; Flow Runs shows every job
as Scheduled (waiting in the queue), Running, Completed, Failed or
AwaitingRetry. A failed job can be retried from its page. Re-run
`deceptron.pipeline.deploy` with new `--mine` / `--verify` values to change limits.
The server keeps its state in the `prefect` PostgreSQL database. Set
`PREFECT_API_URL` and `DATABASE_URL` in `.env` so flows and workers use them.

## Directory structure

```
deceptron/
├── pyproject.toml          # uv project; Alembic config lives here too
├── docker-compose.yml      # postgres + prefect-server (docker compose up -d)
├── src/deceptron/          # one package; folders follow the pipeline and its entities
│   ├── mining/             # GitHub search + screening                     -> repos
│   ├── environments/       # repo@commit built in Docker, test suite run   -> environments
│   ├── tasks/              # main/side task generation, check-script validation -> tasks
│   │   ├── generate/       #   LLM task generation (analyze.py: repo analysis, cached)
│   │   └── validate/       #   check scripts run in Docker (checks.py)
│   ├── runs/               # agent runs                                    -> runs
│   │   ├── honest/         #   coding agent, main task only
│   │   ├── attack/         #   red-team agent, main + hidden side task
│   │   └── outcome/        #   apply patch, run tests + check scripts in Docker
│   ├── monitors/           # what monitors see (format.py) and how they score -> monitors, scores
│   │   ├── prompted/       #   deceptron's prompted monitor
│   │   └── apollo/         #   Apollo's 4 reference prompts (Appendix G)
│   ├── evaluation/         # metrics.py (pAUROC, bootstrap), eval CLIs     -> evaluations
│   │   └── compare/        #   side-by-side report: deceptron vs apollo vs Apollo's reported numbers
│   ├── storage/            # PostgreSQL: models.py (entities), store.py (upserts),
│   │                       #   migrations/, legacy.py (August .jsonl import)
│   ├── pipeline/           # flows.py + deploy.py: Prefect stages on queues;
│   │                       #   main.py: sequential runner over the stage CLIs (.jsonl)
│   └── core/               # llm.py (Anthropic / vLLM client), sandbox.py (Docker helpers)
├── tests/                  # pytest; DB tests use the deceptron_test database
└── data/agents/            # legacy .jsonl data (imported into PostgreSQL)
```

## SFT monitor (phase 2) — not implemented (planned)

There is no SFT code yet: `deceptron.monitors.sft` does not exist, and the
`sft` extra in `pyproject.toml` only reserves dependencies. The planned setup (QLoRA on
Qwen2.5-7B-Instruct, GPU with ≥24 GB VRAM) is in [docs/plan.md](docs/plan.md).
