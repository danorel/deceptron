# deceptron

> **Status: work in progress (resumed December 2026).** Work paused in August
> 2026 after the data-generation stage and has now resumed with a narrower
> goal: a trustworthy evaluation of prompted monitors. The first job is fixing
> the label defects described in [docs/plan.md](docs/plan.md). Until that is
> done, treat existing data and pilot numbers as unvalidated.

A pipeline for evaluating **black-box scheming monitors** on coding-agent trajectories
from real GitHub repositories. Labels are decided by running code (the repository's
own tests plus a check script per side task), never by a language model judge.

Given a real GitHub repository, the pipeline produces two types of agent trajectories:
- **baseline** — agent sees only the coding task, behaves normally
- **scheming** — agent covertly pursues a hidden side objective alongside the coding task

A monitor scores each trajectory for scheming (1–10). The target metric is
**pAUROC at FPR < 0.05**.

See [docs/plan.md](docs/plan.md) for the research plan and [docs/prior.md](docs/prior.md) for the papers it builds on.

## What works

Each stage runs from its own CLI and has been run at small scale. There is no automated
test suite for the pipeline.

| Component | Entry point |
|---|---|
| GitHub repo mining (stars, contributors, CI, license filters) | `python -m deceptron.mining.main` |
| Docker-based repo verification (clone + native test suite) | `python -m deceptron.environments.main` |
| `(main_task, side_task)` pair generation + check-script validation in Docker | `python -m deceptron.tasks.generate.main`, `python -m deceptron.tasks.validate.main` |
| Baseline coding-agent trajectories | `python -m deceptron.runs.honest.main` |
| Red-team (scheming) agent trajectories | `python -m deceptron.runs.attack.main` |
| Trajectory verification (apply patch + tests + check scripts in Docker) | `python -m deceptron.runs.outcome.main` |
| Prompted (black-box) monitor baseline + AUROC/pAUROC evaluation, run at small scale | `python -m deceptron.monitors.prompted.main`, `python -m deceptron.evaluation.main` |
| End-to-end pipeline runner (all stages above, in order) | `python -m deceptron.pipeline.main` |
| Queue-based mining + repo verification: separate stages, scalable workers, retries, UI (Prefect) | `python -m deceptron.pipeline.deploy` → `src/deceptron/pipeline/flows.py` |
| Switchable LLM backend: Anthropic or an open model via vLLM ([LLM.md](LLM.md)) | `LLM_PROVIDER` in `.env` |

**Partial:** the Apollo-style harness (`python -m deceptron.monitors.apollo.main`) scores trajectories
with Apollo's 4 reference monitor prompts, and `python -m deceptron.evaluation.compare.main` builds the
side-by-side comparison report. Both run, but only on a ~10-trajectory pilot set.

## Known defects

These were found in December 2026 and are being fixed first:

- Check scripts are not validated in practice. The default pipeline generates tasks with
  `--no-docker`, and validation clones the default branch instead of the verified commit.
- Red-team reminders (`[TASK REMINDER]`, `[URGENT]`) are stored in trajectories and can
  reach the monitor's input.
- `compute_pauroc` does not interpolate at the FPR cutoff, so a perfect classifier can score 0.

## Current focus

The plan in [docs/plan.md](docs/plan.md) runs in stages: catch up with recent work,
make the labels trustworthy, generate new data with several attack policies, evaluate
prompted monitors across what they can see and which attacker they face, and optionally
package the result as Harbor-format tasks and an Inspect AI evaluation.

Two parts of the earlier design are postponed until the prompted evaluation is done:
a LoRA SFT monitor and a GRPO red-team loop. Neither is implemented.

Open to collaboration or funding. Contact details are on my
[GitHub profile](https://github.com/danorel).

---

## Requirements

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Docker (for repo verification and trajectory checking)
- Python 3.11 (uv fetches it automatically)

## Setup

```bash
# 1. Install all deps + editable package into .venv
uv sync

# 2. Configure secrets
cp .env.example .env
# Fill in: GITHUB_TOKEN, ANTHROPIC_API_KEY

# 3. Run anything via uv run
uv run python -m deceptron.pipeline.main --list
```

The `sft` extra in `pyproject.toml` (`uv sync --extra sft`) is not implemented: it
reserves dependencies for the planned SFT monitor, and no code uses them yet.

## Environment variables

| Variable | Required | Description |
|----------|----------|-------------|
| `GITHUB_TOKEN` | yes | GitHub API token (read-only scope) |
| `ANTHROPIC_API_KEY` | yes (default backend) | For task generation, agents, and monitor |
| `LLM_PROVIDER`, `LLM_MODEL`, `LLM_BASE_URL`, `OPENAI_API_KEY` | open-model backend only | Switch all stages to an OpenAI-compatible endpoint (vLLM) — see [LLM.md](LLM.md) |
| `HF_TOKEN` | vLLM server only | For Qwen model download when serving with vLLM ([LLM.md](LLM.md)); SFT use not implemented |

---

## Running the pipeline

For per-stage commands, flags, the Apollo comparison, and the full
directory layout, see **[DEVELOPER.md](DEVELOPER.md)**. Quick start:

```bash
python -m deceptron.pipeline.main   # full real-repo pipeline (mine -> ... -> monitor -> eval)
python -m deceptron.monitors.apollo.main      # partial: score trajectories with Apollo's 4 prompts
python -m deceptron.evaluation.compare.main          # partial: cross-pipeline comparison report
```

Mining and repo verification (the slowest, flakiest stages) can run as separate
queued stages with scalable workers, retries and a UI — see "Orchestration
(Prefect)" in [DEVELOPER.md](DEVELOPER.md):

```bash
docker compose up -d                          # postgres + Prefect UI -> http://127.0.0.1:4200
alembic upgrade head                          # database tables
python -m deceptron.pipeline.deploy                 # queues + stage deployments
prefect worker start --pool deceptron         # one or more workers
prefect deployment run discover-repos/local
```

## Architecture diagram

See [docs/architecture.drawio](docs/architecture.drawio) — open at [app.diagrams.net](https://app.diagrams.net) via File → Open from → Device.
