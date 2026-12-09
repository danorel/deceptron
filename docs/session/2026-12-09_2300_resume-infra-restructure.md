# 2026-12-09 — project resumed: docs, Prefect queues, PostgreSQL, src restructure

## Done

- Status back to work in progress. `docs/plan.md` rewritten as a narrative (stages A–E); `docs/prior.md` expanded to 25 sources in one format (question / setup / findings / for Deceptron), checked against arXiv abstracts.
- Confirmed in code the four label defects from the plan: `--no-docker` task generation, check-script validation cloning the default branch instead of `verified_sha`, `[TASK REMINDER]`/`[URGENT]` stored in attack trajectories, `compute_pauroc` without interpolation at the cutoff. None fixed yet.
- Dagster removed entirely; Prefect 3.9.6 instead. Mining and verification are separate queued stages (`discover-repos` -> `mine-repo` -> `verify-repo`), one item per job, per-queue concurrency limits, dedup keys, retries. Validated live with real Docker runs.
- `docker compose up -d` starts PostgreSQL 17.12 and the Prefect server (state in Postgres), both pinned by digest.
- Entity schema in `src/deceptron/storage/models.py`: Repo -> Environment -> Task -> Run -> Score <- Monitor -> Evaluation, natural unique keys, upserts, provenance on every row. Alembic config in `pyproject.toml`.
- August data imported as `source='legacy-2026-08'`, `validated=false`: 200 repos, 200 environments, 136 tasks, 272 runs, 288 scores. Attack runs: 15/136 pass both checks; 7 honest runs pass the side check (non-discriminative checks).
- `src/` reorganised into one package by entity: mining, environments, tasks, runs (honest/attack/outcome), monitors, evaluation, storage, pipeline, core. Prefect stages write to PostgreSQL.
- First tests in the repo: 22 (miner filters, pipeline stages, legacy import), DB tests run on `deceptron_test` with real migrations.

## In progress

- Only mining and repo verification run through Prefect + PostgreSQL. Task generation, agent runs, run verification, monitors and eval are still the old `.jsonl` CLIs.

## Next

1. Fix pAUROC (`roc_auc_score(max_fpr=...)`, tests: perfect = 1.0, random ≈ 0.5). Plan stage B1.
2. Fix the reminder leak: clean tool results in the trajectory, raw transcript separately (`runs.trajectory` vs `runs.transcript`), regression test. B2.
3. Environment images per repo@commit (`environments.image_digest`), then task generation + 4-condition validation pinned to that image, writing to `tasks`. B3.
4. Move runs, run verification, monitors and evaluation onto PostgreSQL + Prefect stages; monitor registry -> comparison table.
5. Stage A (field notes, novelty check, `docs/analysis-plan.md`) is still open.

## Notes / blockers

- `GITHUB_TOKEN` in `.env` returns `HTTP 401: Bad credentials`; mining cannot run until it is replaced.
- 27 legacy scores point at trajectories that no longer exist (3 of 275 deceptron, 24 of 40 Apollo pilot); skipped on import. The Apollo pilot effectively has 16 scores.
- `data/` .jsonl files are untouched and still used by the old CLIs; moving them to `data/legacy-2026-08/` was postponed.
- Spending: none. Paid LLM runs still need explicit approval.
- After smoke tests against the real Prefect server, delete test runs (Danny watches the UI).
- Pydantic moved 2.9.2 -> 2.14.4 for Prefect; all stage modules import cleanly, but the agent loops have no tests yet.
