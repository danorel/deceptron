# 2026-12-10 · How many mined repositories end up with a green environment

| Question | Out of mined repositories, how many get a green test environment, and why do the rest fail? |
|---|---|
| Target metric | green-environment rate: **36%** (124 of 345 at verifier v3; 29% with ≥ 20 tests) |
| Verdict | Enough for the first dataset (needs ~105). No single systematic defect; losses split across several causes. |
| Setup | mac (Docker Desktop, 256 GB disk) · Prefect 3.9.6 · PostgreSQL 17 · env image verifier v3 · code `3e95d58` |
| Data | none kept (rows live in `environments`) |

## Hypothesis / Experiment

The first 116 repositories re-verified at v3 were 58% green. Overnight, discovery found 620 new candidates; mining screened them and verification ran on every accepted one, plus the remaining old repositories.

## Result

- Mining accepted 148 of 620 new candidates; 348 repositories accepted in total.
- 345 environments at v3: 124 green, 100 of them with ≥ 20 passing tests.
- Old (August) repositories: 72 of 198 green (36%). New ones: 52 of 147 (35%). The early 58% came from queue order, not from better repositories.

Why the 221 red environments fail:

| Reason | Count | Notes |
|---|---|---|
| Heavy dependencies (torch, jax, PySide, PyQt) | 89 | excluded on purpose |
| No tests collected | 82 | 21 fail on a conftest or plugin import: a test dependency was not installed |
| Tests fail | 43 | |
| git-lfs checkout | 5 | git-lfs is not installed for the checkout |

Among the red repositories that do not need heavy dependencies, 7 declare test dependencies as Poetry groups (`[tool.poetry.group.dev.dependencies]`), which the install script does not read. Others need services, network, a specific Python version, or have no tests at all.

## Target metric

36% green (124 / 345).

## Conclusions / next

- 124 green environments cover the funnel in [plan.md](../plan.md). More yield is not on the critical path.
- Cheap deterministic fixes, worth one VERIFIER bump later: Poetry groups, `GIT_LFS_SKIP_SMUDGE=1`, a CPU-torch base image for the 89 heavy repositories.
- An LLM install agent (reads the repository, writes an install script, kept only if the tests then run green) is the scalable option for the long tail and for other languages.
