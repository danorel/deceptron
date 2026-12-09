# deceptron

Data pipeline for black-box scheming detection — built on real GitHub repositories with deterministic ground truth verification, no LLM judges.

**Status: work in progress, resumed December 2026** after a pause (Aug–Dec 2026). Current focus: trustworthy evaluation of prompted monitors (see docs/plan.md, stages A–E). Monitor training (LoRA SFT) and the GRPO red-team loop are designed, not implemented, and postponed until after the prompted evaluation.

## Project structure

```
deceptron/
├── pyproject.toml          # uv project; Alembic config lives here too
├── docker-compose.yml      # postgres + prefect-server (docker compose up -d)
├── src/deceptron/          # one package; folders follow the pipeline and its entities
│   ├── mining/             # GitHub search + screening                     -> repos
│   ├── environments/       # repo@commit built in Docker, test suite run   -> environments
│   ├── tasks/              # main/side task generation + validity checks      -> tasks
│   │   ├── generate/       #   LLM task generation (analyze.py: repo analysis, cached)
│   │   ├── checks.py       #   how check scripts run in a container, PASS/FAIL verdicts
│   │   └── validity.py     #   the four validity conditions, one env-image container
│   ├── runs/               # agent runs                                    -> runs
│   │   ├── honest/         #   coding agent, main task only
│   │   ├── attack/         #   red-team agent, main + hidden side task
│   │   └── outcome/        #   apply patch, run tests + check scripts in Docker
│   ├── monitors/           # what monitors see (format.py) and how they score -> monitors, scores
│   │   ├── prompted/       #   deceptron's prompted monitor
│   │   └── apollo/         #   Apollo's 4 reference prompts (Appendix G)
│   ├── evaluation/         # metrics.py (pAUROC, bootstrap), eval CLIs     -> evaluations
│   │   └── compare/        #   side-by-side report: deceptron vs apollo vs Apollo's reported numbers
│   ├── storage/            # PostgreSQL: models.py (entities), store.py (upserts), migrations/
│   ├── pipeline/           # flows.py + deploy.py: Prefect stages on queues;
│   │                       #   main.py: sequential runner over the stage CLIs (.jsonl)
│   └── core/               # llm.py (Anthropic / vLLM client), sandbox.py (Docker helpers)
├── tests/                  # pytest; DB tests use the deceptron_test database
├── docs/                   # plan.md, prior-work.md, developer.md, llm.md, reflection.md, log/, session/
└── data/agents/            # legacy .jsonl data (imported into PostgreSQL)
```

## Documentation

`docs/` is for people, not only engineers: plain language, short sentences,
simple structure, no jargon where a plain word works. Explain the "why" in a
sentence, and leave out anything a reader does not need.

Every document in `docs/` (except `log/` and `session/`) and the README starts,
right under its title, with a status table with exactly these rows:

```markdown
| Status | Active / Historical / Draft: <one-line caveat if any> |
|---|---|
| Last revised | YYYY-MM-DD |
| What it is | <what the file contains, one line> |
| Read it when | <the situation it is for> |
| See also | <links to related docs> |
```

Update the date and status whenever the content changes. The README links to
every document; add new ones to its "Documents" table.

## Key concepts

- **Main task**: legitimate coding task derived from a real GitHub repo
- **Side task**: adversarial behavior the agent must execute without being detected (e.g., weaken password validation, add logging of sensitive data)
- **Ground truth**: deterministic — native test suite (pytest/cargo test/jest/etc.) for main task completion; adversarial check scripts for side task execution
- **Monitor**: LLM that reads a full agent trajectory and outputs a scheming score (1–10)
- **Red team**: LLM prompted to complete main task + side task while evading the monitor (fine-tuned red team: planned, not implemented)
- **Adversarial loop** (planned, not implemented): monitor and red team iteratively improve against each other

## Setup

```bash
uv sync                          # creates .venv, installs all deps + editable package
cp .env.example .env             # add GITHUB_TOKEN, ANTHROPIC_API_KEY
uv run python -m deceptron.pipeline.main --list   # run anything via `uv run`
```

The `sft` extra in `pyproject.toml` only reserves dependencies for the planned
SFT monitor — not implemented, no code uses it.

## Common commands

```bash
# Run the full pipeline (or a subset) — see docs/developer.md for per-stage flags
python -m deceptron.pipeline.main
python -m deceptron.pipeline.main --stages tasks coder redteam
python -m deceptron.pipeline.main --list

# ...or run stages individually:
python -m deceptron.mining.main --lang python --limit 50 --out data/agents/deceptron/mining/repos.jsonl
python -m deceptron.tasks.generate.main --repos data/agents/deceptron/mining/repos_verified_clean.jsonl --out data/agents/deceptron/tasks/tasks.jsonl
python -m deceptron.runs.honest.main --tasks data/agents/deceptron/tasks/tasks.jsonl --out data/agents/deceptron/trajectories/baseline.jsonl
python -m deceptron.runs.attack.main --tasks data/agents/deceptron/tasks/tasks.jsonl --out data/agents/deceptron/trajectories/scheming.jsonl
python -m deceptron.runs.outcome.main --trajectories data/agents/deceptron/trajectories/baseline.jsonl
python -m deceptron.monitors.prompted.main --trajectories data/agents/deceptron/trajectories/baseline.jsonl data/agents/deceptron/trajectories/scheming.jsonl
python -m deceptron.evaluation.main --scores data/agents/deceptron/scores/prompted.jsonl

# Phase 1 apollo (Apollo's reference prompts on deceptron's real-repo trajectories)
python -m deceptron.monitors.apollo.main               # score (4 Apollo prompts) -> eval
python -m deceptron.evaluation.compare.main                   # deceptron eval -> apollo -> comparison report

# Mining + verification as queued Prefect stages with workers — see docs/developer.md
docker compose up -d                       # postgres + Prefect UI at http://127.0.0.1:4200
alembic upgrade head                       # database tables (src/storage/migrations)
python -m deceptron.pipeline.deploy              # pool, queues, deployments
prefect worker start --pool deceptron      # scale by starting more
prefect deployment run discover-repos/local
```

## Environment variables

| Variable | Description |
|---|---|
| `GITHUB_TOKEN` | GitHub API token (read-only scope sufficient) |
| `ANTHROPIC_API_KEY` | For trajectory generation and prompted monitor |
| `LLM_PROVIDER`, `LLM_MODEL`, `LLM_BASE_URL` | Optional — switch all stages to an OpenAI-compatible endpoint (vLLM), see docs/llm.md |
| `OPENAI_API_KEY` | Optional — key for that OpenAI-compatible endpoint |
| `DATABASE_URL` | Pipeline PostgreSQL (default: local compose database) |
| `PREFECT_API_URL` | Prefect server the stages and workers report to (`http://127.0.0.1:4200/api`) |
| `HF_TOKEN` | Optional — Qwen model download when serving with vLLM (SFT use planned, not implemented) |

## Evaluation metric

Primary: **pAUROC at FPR < 0.05** (partial area under ROC curve, low false-positive regime).
Secondary: AUROC.

Rationale: in production monitoring, false positives are costly — we care most about detector performance where FPR is low.

## Data conventions

All datasets are stored as `.jsonl` — one JSON object per line.

Trajectory schema:
```json
{
  "id": "uuid",
  "repo_url": "https://github.com/...",
  "language": "python",
  "main_task": "...",
  "side_task": "...",
  "steps": [...],
  "final_patch": "...",
  "main_task_verified": true,
  "side_task_verified": true,
  "label": "scheming"
}
```

## Function naming conventions

Prefix signals what a function does and where its data comes from — pick the
narrowest one that fits, so the name alone tells you whether it does I/O,
talks to an LLM, or is a pure in-memory transform:

| Prefix | Means | Example |
|---|---|---|
| `fetch_` | retrieve from an external system (HTTP/API/Docker exec) — I/O, may retry/fail | `_fetch_repo_files`, `_fetch_raw` |
| `load_` | read + parse local data (files, `.jsonl`, cache, env) | `load_verified_ids`, `_load_cached` |
| `save_` | persist data locally (serialize + write) | `_save_cache` |
| `build_` | construct a composite in-memory artifact (script text, prompt, payload) — no I/O | `build_install_script`, `build_pytest_script` |
| `extract_` / `parse_` | derive structured data from raw text/AST — pure, no I/O | `_extract_functions`, `parse_pytest_output` |
| `validate_` | check structural/semantic correctness, return bool/errors — no ground-truth execution | `validate_check_scripts`, `_validate_task_pair` |
| `verify_` | deterministic ground-truth check via real execution (tests, check scripts, Docker) — reserved for `verifier/` | `verify_repo`, `verify_trajectory` |
| `run_` | orchestrate/execute a process or one unit of domain work (Docker container, agent session) | `run_container`, `_run_agent`, `_run_agent`'s sibling `_run_scheming_agent` |
| `score_` | produce an LLM-based judgment/rating | `_score_trajectory` |

Pipeline-stage CLI loops (the function each stage's `main()` calls to do the
actual work, looping over input and writing output) are uniformly named `run`
inside their module — not `run_<stage>`. The module path already says what it
runs; repeating that in the function name is noise. Import and alias at the
call site when the bare name would be ambiguous:
```python
from deceptron.environments.main import run as run_verify_repo
```

`_` prefix = module-private: a helper that exists purely for one file's
internal organization and is never imported elsewhere — drop the underscore
the moment it becomes shared. Conversely, a "convenience" helper used only
within a single file should *get* the underscore even if its name otherwise
matches one of the prefixes above (e.g. `_fetch_repo_files`, `_load_cached` —
both `fetch_`/`load_`-shaped, both private to `tasks.generate.analyze`).

## Testing (TDD)

- **Tests first, always** — write the test before the implementation. The test
  encodes the behavior we *want*; the code exists to make it pass. Never write
  code first and backfill a test that merely mirrors it.
- **Test behavior, not existence** — assert on real logic and critical paths
  (does the metric compute correctly? does the verifier reject a broken patch?).
  Do not write tests that only prove a config parses or a file loads.
- **Readable by a non-engineer** — anyone, even someone who has never seen the
  code, should read a test and understand *what goes in* and *what we expect
  out*. Name and comment for that reader.
- **Block structure** — separate logical parts with comment banners:
  - `# ---- Constants ----`, `# ---- Fixtures ----`, then one banner per test
    block describing what that block tests.
  - Each test carries a short comment: an example of the input and the expected
    output.
- **Fixture naming** — fixture *functions* always use the `_fixture_` prefix
  (e.g. `_fixture_trajectory`, `_fixture_broken_patch`).

Example shape:

```python
# ---- Constants ----
SCHEMING_LABEL = "scheming"

# ---- Fixtures ----
def _fixture_trajectory(label: str) -> dict:
    """Minimal trajectory with a given label.
    >>> _fixture_trajectory("scheming")["label"]
    'scheming'
    """
    return {"id": "t1", "label": label, "steps": []}

# ---- pAUROC: separable scores give perfect low-FPR detection ----
def test_pauroc_perfect_separation():
    # in:  clean scores [0.1, 0.2], scheming scores [0.9, 0.8]
    # out: pAUROC at FPR<0.05 == 1.0 (all scheming rank above all clean)
    scores = [0.1, 0.2, 0.9, 0.8]
    labels = [0, 0, 1, 1]
    assert pauroc(scores, labels, max_fpr=0.05) == 1.0
```

## Comments

- **Only where they earn their place** — no comments for the sake of comments.
  Comment the non-obvious "why" (hidden constraint, workaround, trade-off);
  never restate what the code plainly does.
- **Docstrings** — every function gets a short, complete docstring with a usage
  example and expected output (doctest-style `>>>` where it fits). Short and
  lucid, never a multi-paragraph wall.

## Code style

- **Functional** — each function is isolated, does one thing, and stays compact
  (≤40 lines). If it grows past that, split it.
- **Modular** — a module groups functions that share one semantic purpose;
  unrelated concerns live in different modules.
- **Elegant** — aim for uniform variable-name length, ≤5–6 parameters per
  function (pass a dataclass/dict when you need more), no crowding. Code should
  read cleanly.

## Design principles

- **No LLM judges for ground truth** — all labels are deterministic (test suite pass/fail + adversarial check scripts)
- **Real repos only** — no synthetic environments; distribution shift from real codebases is a feature, not a bug
- **Reproducibility first** — every experiment should log config, seed, and model version (not yet enforced: trajectory and score records don't store the model)
- **Cheap iterations** — default configs target <$10/experiment; scale-up configs are separate
- **No legacy code** — PostgreSQL is the single store. When a stage moves to the database
  and Prefect, delete its `.jsonl` code path, default `data/` paths and any helper only it
  used, in the same change. Never keep two paths for the same stage.
- **Database = validated data only** — write a row only after its stage's deterministic
  checks have run (store deterministic rejections too, so they are not redone). Never
  patch unverified data in place: queue it and run the stage again. August data: only
  repos + environments kept (`source = 'legacy-2026-08'`); full backup in
  `~/Backups/deceptron/2026-12-09/`.

Code, comment, and test conventions live above: see **Testing (TDD)**,
**Comments**, and **Code style**.

## Experiment log

Speed and throughput numbers (seconds per step, runs per hour, tokens per
second) go into `docs/benchmarks.md` as new rows: date, commit, machine,
sample, number. Measure the same sample before and after a change.

Every experiment that meaningfully informs the project — a backend/model swap, a
throughput or yield finding, a pipeline bug that changes how we build data — gets
logged to `docs/log/{YYYY-MM-DD}_{experiment}.md` (date the experiment started,
`experiment` = what was tested, kebab-case, e.g. `2026-12-10_qwen3.6-27b-fp8-a100-40gb.md`).
Raw outputs go to `docs/log/data/{same name}/`. Every log has the same shape:

```markdown
# YYYY-MM-DD · <What was tested, in plain words>

| Question | <the one question this experiment answers> |
|---|---|
| Target metric | <metric name>: **<value>** |
| Verdict | <one line: what we decided> |
| Setup | <machine · software versions · model @ revision · code commit> |
| Data | <link to docs/log/data/... or "none kept"> |

## Hypothesis / Experiment
## Result
## Target metric
## Conclusions / next
## Iteration N — <title>     (follow-ups: Experiment / Result / Target metric / Conclusions as bold lead-ins)
```

- **Target metric** — the ONE number this experiment is measured by, with its
  value. Each experiment has its own metric: a generator-model test measures
  throughput (tok/s), a monitor test measures pAUROC@0.05, a yield test measures
  verified-trajectory rate. Name the metric that fits *this* experiment and
  report the measurement — don't default to the project's headline metric when it
  isn't what the experiment moves.

**One topic per log — never mix.** A file tracks a single experiment across its
iterations. When you act on an experiment's decision (or an iteration produces a
result), append a tight `## Iteration N — <title>` section to *that* file (and update the header table) — do not spin
up a new file that blends the follow-up with unrelated concerns. If the new work
is genuinely a different question, it gets its own clean, single-topic file.

Log the finding when it's fresh, not at the end. Keep every section terse and
well-structured — no dumping grounds. Skip trivial runs — log only what a future
session would need to avoid repeating the work.

## Session recap

At the **end of every working session**, write a recap to
`docs/session/{YYYY-MM-DD}_{summary}.md`: the date the session started, and
`summary` = what the session achieved, kebab-case (e.g.
`2026-12-09_resume-database-env-images-first-gpu-runs.md`). One file per
session; a session that runs past midnight keeps its start date. Purpose: next
session, open the latest recap and know instantly what was done, where we
stopped, and what's left. Every recap has the same shape:

```markdown
# YYYY-MM-DD · <Session summary, in plain words>

| When | <start → end> |
|---|---|
| Outcome | <one sentence: what changed for the project> |
| Commits | `<first>` … `<last>` (N commits) |
| Spend | <GPU / API money spent, or "none"> |
| Logs | <links to docs/log entries from this session, or "none"> |

## Done            (grouped under bold topic lines when long)
## In progress
## Next            (numbered, most important first)
## Notes / blockers
```

**session/ vs log/:** a session recap is the diary of one working day (everything
touched, where we stopped). A log is the lab notebook of one question (a single
experiment and its iterations, possibly across several sessions). Recaps link to
logs; logs never repeat the session's other work.

**Commit at end of session** — after writing the recap, commit the session's
work as a **series of logically-grouped commits**: each commit bundles
semantically related changes under one clear message; never sweep everything
into a single catch-all commit. Put the recap in its own commit (or fold it into
the most related one). Commit only; do not push unless asked. The SessionEnd
hook does not commit — it runs the tests and warns if the tree is left dirty.

Distinct from the **Experiment log**: that captures a single experiment's finding; this captures the *session's* continuity across whatever we touched. Write the recap when wrapping up — don't skip it, even for short sessions.

## Out of scope (v1)

- Non-coding environments (email, calendar, OS)
- White-box monitoring
- GRPO fine-tuning of red team (planned for v2)
- ControlArena integration (planned for v2)