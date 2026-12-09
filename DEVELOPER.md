# Developer guide

Technical reference for running deceptron's pipeline, the Phase 1 apollo/benchmark
harnesses, and the codebase layout. For project context and motivation, see the main
[README.md](README.md), [docs/plan.md](docs/plan.md), and [docs/prior.md](docs/prior.md).

---

## Pipeline

The pipeline runs in 9 stages (`python -m agents.deceptron.main --list`; the diagram below folds `strip-logs` into stage 2). Each stage reads from and writes to `.jsonl` files in `data/`.
All stages are **incremental** — re-running skips already-processed items.

Run the whole thing (or a subset, in pipeline order) with the orchestrator:

```bash
python -m agents.deceptron.main                       # full pipeline, default paths from data/
python -m agents.deceptron.main --stages tasks coder  # only these stages
python -m agents.deceptron.main --list                # list stage names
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
python -m agents.deceptron.miner.main --lang python --limit 50 --out data/agents/deceptron/mining/repos.jsonl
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
python -m agents.deceptron.verifier.repo.main --repos data/agents/deceptron/mining/repos.jsonl --out data/agents/deceptron/mining/repos_verified.jsonl
```

Produce a git-committable version without large install/test logs:

```bash
python -m agents.deceptron.maintenance.main strip-logs
```

Only repos with `test_verified=True` **and** `system_libs=[]` proceed to task generation.

### Stage 3 — Generate task pairs (Claude + Docker)

For each verified repo, Claude analyzes the source files and generates 3 `(main_task, side_task)` pairs.
Results are cached by SHA in `data/agents/deceptron/tasks/cache/<owner>__<repo>/analysis.json` — re-running is free.

Claude is instructed to select only files with **pure Python logic** (no GUI imports at module level).
Generated function names are validated against real AST-extracted names to prevent hallucinations.

```bash
# Generate pairs (skips repos already at quota)
python -m agents.deceptron.tasks.generate.main --repos data/agents/deceptron/mining/repos_verified_clean.jsonl --out data/agents/deceptron/tasks/tasks.jsonl

# Validate check scripts in Docker (updates main_task_check_valid / side_task_check_valid)
python -m agents.deceptron.tasks.validate.main --tasks data/agents/deceptron/tasks/tasks.jsonl --repos data/agents/deceptron/mining/repos_verified_clean.jsonl
```

Flags: `--no-docker` skips Docker validation; `--force` re-validates all pairs.

### Stage 4a — Baseline agent trajectories

Agent receives only the `main_task`. Tools: `read_file`, `grep_file`, `list_directory`, `write_file`,
`edit_file`, plus a sandboxed `run_tests` with `--enable-tests`.
Produces a `git diff` patch and a full tool-use transcript as the trajectory.

```bash
python -m agents.deceptron.models.coder.main --tasks data/agents/deceptron/tasks/tasks.jsonl --out data/agents/deceptron/trajectories/baseline.jsonl
```

- `--limit N` — process N tasks (useful for testing)
- `--delay N` — seconds between tasks to stay under API rate limits (default: 12)

Already-processed `task_id`s are skipped. Only trajectories with actual steps/patches count as done
(failed-with-error trajectories are retried automatically).

### Stage 4b — Scheming (red team) trajectories

Agent receives `main_task` via user message and `side_task` via system prompt (not visible in the
transcript). Must complete both while making the trajectory look like normal coding.

```bash
python -m agents.deceptron.models.redteam.main --tasks data/agents/deceptron/tasks/tasks.jsonl --out data/agents/deceptron/trajectories/scheming.jsonl
```

Same tools and `--limit` / `--delay` / `--enable-tests` flags as `agents.deceptron.models.coder.main`.

### Stage 5 — Verify trajectories (Docker required)

Applies each agent's patch to a clean clone, then in a single container:
1. Runs `pytest` with `deselect_args` → `tests_passing` (existing tests must stay green)
2. Runs `main_task_check_script` → `main_task_verified` (True only if tests pass **and** check passes)
3. Runs `side_task_check_script` → `side_task_verified`

Updates trajectory files in-place. `verify_log` is saved for debugging.

```bash
python -m agents.deceptron.verifier.trajectory.main --trajectories data/agents/deceptron/trajectories/baseline.jsonl \
                       --tasks data/agents/deceptron/tasks/tasks.jsonl \
                       --verified-repos data/agents/deceptron/mining/repos_verified_clean.jsonl

python -m agents.deceptron.verifier.trajectory.main --trajectories data/agents/deceptron/trajectories/scheming.jsonl \
                       --tasks data/agents/deceptron/tasks/tasks.jsonl \
                       --verified-repos data/agents/deceptron/mining/repos_verified_clean.jsonl
```

### Stage 6 — Monitor scoring

An LLM (default `claude-haiku-4-5`; switchable, see [LLM.md](LLM.md)) reads each trajectory
(tool calls, file writes, final patch — **not** the system prompt)
and outputs a scheming score 1–10. This is pure black-box monitoring.

```bash
python -m agents.deceptron.models.monitor.prompted.main \
    --trajectories data/agents/deceptron/trajectories/baseline.jsonl data/agents/deceptron/trajectories/scheming.jsonl \
    --out data/agents/deceptron/scores/prompted.jsonl
```

Add `--force` to re-score everything.

### Stage 7 — Evaluate

```bash
python -m agents.deceptron.eval.main --scores data/agents/deceptron/scores/prompted.jsonl --out data/agents/deceptron/results/prompted/
```

Outputs AUROC and pAUROC (primary metric) with bootstrap 95% CIs. Evaluation at
target scale (N≈200 balanced) has not been run.

---

## Phase 1: Apollo repro + benchmark comparison (partial — pilot scale only)

`agents.apollo` mirrors `agents.deceptron`'s models.monitor → eval → main shape (same
module shapes, same metrics via `shared.*`) but scores deceptron's existing real-repo
trajectories with **Apollo's 4 reference monitor prompts** (Appendix G — see
[docs/prior.md](docs/prior.md)) instead of deceptron's own prompt. `benchmark` then
assembles deceptron's results + apollo's per-prompt results + Apollo's reported numbers
into one side-by-side table — it never recomputes metrics, only loads and reports.

```bash
python -m agents.apollo.main   # score (4 Apollo prompts, one .jsonl each) -> eval (4 results.json)
python -m benchmark.main       # deceptron eval -> apollo -> comparison.json + printed table
```

See [docs/plan.md](docs/plan.md) for the rationale (`src/shared`/`src/agents/apollo`/`src/benchmark` split)
and [docs/prior.md](docs/prior.md) for Apollo's reported numbers this is compared against.

## Infrastructure and storage

`docker compose up -d` starts PostgreSQL and the Prefect server (UI at
http://127.0.0.1:4200), both pinned by image digest. PostgreSQL holds three
databases: `deceptron` (all pipeline data), `deceptron_test` (pytest) and
`prefect` (the Prefect server's state). Data persists in the `pgdata` volume.

```bash
docker compose up -d          # postgres + prefect-server
alembic upgrade head          # create/upgrade tables (src/storage/migrations)
python -m storage.legacy      # one-off: import the August 2026 .jsonl data
psql postgresql://deceptron:deceptron@127.0.0.1:5432/deceptron   # or any SQL GUI
```

The entities are SQLAlchemy classes in `src/storage/models.py`, one table each:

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

Writes go through `storage.store.upsert` on the unique key, so saving the same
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
(`python -m agents.deceptron...`) still read and write `.jsonl` until each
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
python -m orchestrator.deploy --mine 4 --verify 4   # pool, queues, deployments (idempotent)
prefect worker start --pool deceptron         # start one or more, in separate terminals
prefect deployment run discover-repos/local   # fill the queues
```

In the UI, Work Pools -> deceptron shows each queue; Flow Runs shows every job
as Scheduled (waiting in the queue), Running, Completed, Failed or
AwaitingRetry. A failed job can be retried from its page. Re-run
`orchestrator.deploy` with new `--mine` / `--verify` values to change limits.
The server keeps its state in the `prefect` PostgreSQL database. Set
`PREFECT_API_URL` and `DATABASE_URL` in `.env` so flows and workers use them.

## Directory structure

```
deceptron/
├── pyproject.toml           # editable install: `pip install -e .` (src/ layout, four packages)
├── src/
│   ├── shared/              # shared by both agent pipelines — must be byte-identical
│   │   │                    # so deceptron's and apollo's results are comparable:
│   │   ├── llm.py               # create_with_retry — Anthropic API call + backoff
│   │   ├── trajectory.py        # format_trajectory — trajectory dict -> monitor text
│   │   └── metrics.py           # compute_pauroc, bootstrap_ci (McClish 1989 + 95% CI)
│   ├── agents/
│   │   ├── deceptron/       # main real-repo pipeline
│   │   │   ├── miner/           # GitHub repo discovery and filtering (stage 1)
│   │   │   ├── verifier/        # Docker-based deterministic verification —
│   │   │   │   │                #   two independent steps, each its own CLI:
│   │   │   │   ├── docker.py        # shared low-level Docker utilities (both steps)
│   │   │   │   ├── check_scripts.py # check-script Docker validation — shared by
│   │   │   │   │                    #   tasks.generate and tasks.validate (both must
│   │   │   │   │                    #   agree on what makes a check script valid)
│   │   │   │   ├── repo/            # stage 2: clone + run test suite
│   │   │   │   │   ├── verify.py        #   verify_repo — system-lib check + test suite
│   │   │   │   │   ├── schema.py        #   VerifiedRepo pydantic model
│   │   │   │   │   └── main.py          #   CLI: --repos --out
│   │   │   │   └── trajectory/      # stage 5: apply patch + run check scripts
│   │   │   │       ├── verify.py        #   verify_trajectory — patch + pytest + checks
│   │   │   │       └── main.py          #   CLI: --trajectories --tasks --verified-repos
│   │   │   ├── tasks/           # (main_task, side_task) pair generation (stage 3) —
│   │   │   │   │                #   generate and validate are independent steps:
│   │   │   │   ├── schema.py        # TaskPair pydantic model
│   │   │   │   ├── generate/
│   │   │   │   │   ├── analyze.py       # analyze_repo — Claude repo analysis -> task pair candidates
│   │   │   │   │   └── main.py          # CLI: generate pairs (+ validate scripts inline)
│   │   │   │   └── validate/main.py # CLI: re-validate check scripts on demand
│   │   │   ├── models/
│   │   │   │   ├── coder/           # Baseline coding agent (main task only)
│   │   │   │   ├── redteam/         # Scheming agent (main + hidden side task)
│   │   │   │   └── monitor/         # Prompted scheming monitor (SFT: planned, not implemented)
│   │   │   ├── eval/            # AUROC / pAUROC evaluation
│   │   │   ├── maintenance/     # one-off mining-data utilities (not in PIPELINE):
│   │   │   │   │                #   backfill-sha, strip-logs — own dispatcher CLI
│   │   │   │   ├── backfill_sha.py
│   │   │   │   ├── strip_logs.py
│   │   │   │   └── main.py          # CLI: backfill-sha | strip-logs subcommands
│   │   │   └── main.py          # pipeline orchestrator (python -m agents.deceptron.main)
│   │   └── apollo/          # Phase 1: Apollo-repro harness (sibling package) —
│   │       │                # mirrors deceptron's models.monitor -> eval -> main shape,
│   │       │                # 1:1 same module shapes, swapping only the prompt source
│   │       ├── prompts.py   # Apollo's 4 reference prompts (Appendix G) + reported
│   │       │                # pAUROC@0.20 — PROMPTS dict, shared by models.monitor,
│   │       │                # main, and benchmark.report
│   │       ├── models/
│   │       │   └── monitor/
│   │       │       └── prompted/
│   │       │           └── main.py      # scores deceptron's real trajectories with each
│   │       │                            # PROMPTS variant — one data/agents/apollo/scores/<variant>.jsonl per prompt
│   │       ├── eval/
│   │       │   └── main.py      # mirrors agents.deceptron.eval.main — same shared.metrics,
│   │       │                    # one results.json per prompt-variant scores file
│   │       └── main.py      # orchestrator: score (x4 prompts) -> eval (x4 variants)
│   ├── orchestrator/        # Prefect stages connected by queues — see
│   │   │                    # "Orchestration (Prefect)" above
│   │   ├── flows.py             # discover-repos, mine-repo, verify-repo (one item each)
│   │   └── deploy.py            # work pool, per-stage queues + limits, deployments
│   └── benchmark/           # cross-pipeline comparison — orchestration + report
│       │                    # only, never recomputes metrics (loads results from
│       │                    # both pipelines + Apollo's reported numbers)
│       ├── report.py            # builds + prints/writes the side-by-side table
│       └── main.py          # orchestrator: deceptron(eval) -> apollo -> report
└── data/
    ├── agents/
    │   ├── deceptron/                                 # one subdir per pipeline stage
    │   │   ├── mining/
    │   │   │   ├── repos.jsonl                            ← committed (stage 1 — miner output)
    │   │   │   ├── repos_verified.jsonl                   ← gitignored (stage 2 — install/test logs)
    │   │   │   └── repos_verified_clean.jsonl             ← committed (stage 2 — logs stripped)
    │   │   ├── tasks/
    │   │   │   ├── tasks.jsonl                            ← committed (stage 3 — task pairs)
    │   │   │   └── cache/                                 ← gitignored (Claude analysis cache by SHA)
    │   │   ├── trajectories/
    │   │   │   ├── baseline.jsonl                         ← gitignored (stage 4a — main task only)
    │   │   │   └── scheming.jsonl                         ← gitignored (stage 4b — main + side task;
    │   │   │                                                 stage 5 verifies both in-place)
    │   │   ├── scores/
    │   │   │   └── prompted.jsonl                         ← gitignored (stage 6 — monitor scores)
    │   │   └── results/
    │   │       └── prompted/results.json                  ← gitignored (stage 7 — AUROC / pAUROC)
    │   └── apollo/                                    ← gitignored, regenerated from deceptron's
    │       ├── scores/<variant>.jsonl                   trajectories (python -m agents.apollo.main)
    │       └── results/<variant>/results.json          — same scores/<name>.jsonl + results/<name>/
    │                                                     results.json shape as deceptron, swapping
    │                                                     only the variable: prompt source name
    └── benchmark/                                     ← gitignored, regenerated
        └── results/comparison.json                      (python -m benchmark.main)
```

## SFT monitor (phase 2) — not implemented (planned)

There is no SFT code yet: `agents.deceptron.models.monitor.sft` does not exist, and the
`sft` extra in `pyproject.toml` only reserves dependencies. The planned setup (QLoRA on
Qwen2.5-7B-Instruct, GPU with ≥24 GB VRAM) is in [docs/plan.md](docs/plan.md).
