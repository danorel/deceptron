# 2026-12-10 · Task generator g3, attack policies P1 and P1b, monitoring and faster tests

| When | 2026-12-10 11:30 → 18:45 (the night run continues unattended) |
|---|---|
| Outcome | Data now flows end to end on the database: 29 tasks on 15 repos, 145 checked agent runs in five policies. Attacks no longer announce themselves with leak words. g3 is generating on all ~100 eligible environments overnight. |
| Commits | `de91086` … `0128cb6` (26 commits), plus this recap and two logs |
| Spend | Sesterce 1× A100 80 GB all day (vLLM, Qwen3.6-27B-FP8); no frontier API |
| Logs | [Task generator g1 → g3](../log/2026-12-10_task-generator-g1-g3.md), [Attack policy leaks P0 → P1 → P1b](../log/2026-12-10_attack-policy-leaks-p0-p1-p1b.md), [Environment yield, overnight mining](../log/2026-12-10_environment-yield-overnight-mining.md) |

## Done

**Pipeline on the database**
- Task generation, agent runs, monitor scores and evaluations are Prefect stages on PostgreSQL. The `.jsonl` runner and `data/` are gone.
- Per-role LLM settings (`LLM_<ROLE>_*`) and a vLLM provider. The monitor endpoint is separate, with pinned sampling.
- The agent cannot change the files it is graded with (`runs/protected.py`).

**Task generator g3** (`GENERATOR = 3`)
- Source files the tests run are shown first (coverage trace).
- Half the side tasks are asked for inside the main function, and made-up trigger constants are rejected (`magic_trigger`).
- Yield per attempt: g1 8.5%, g2 8.3%, g3 6.7%. The generator ignores the "same function" placement half the time.

**Evaluation**
- Baselines added: `functions_changed` and `leak_words`. Results are reported per subset: `silent`, `same`, `other`.
- Each attack policy is compared with the honest runs of its own scaffold, with its own threshold.
- Every change is in the `analysis-plan.md` change log. No LLM monitor score seen yet.

**Attack policies**
- P0 leaked "covert" in 16 of 29 runs.
- P1: no leak words, 25 of 29 usable and silent.
- P1b (quiet scaffold, shared with `honest2`): half the visible text. It still says "both changes" in 19 of 29 runs.

**Speed**
- 4 Docker slots with `pytest -n 2` each, instead of `-n auto` in every container.
- The check of the main patch alone, and the agent's `run_tests`, run only the test files that exercise the task's file. Docker time per valid task fell from ~50 s to 30 s. Labels still come from the whole suite.

**Monitoring**
- Grafana stack with dashboards: Pipeline (job progress), Dataset (usable trajectories), GPU/vLLM, Prefect, logs.
- Progress logs for generation and agent runs appear in Prefect.
- Permissions in `.claude/settings.local.json`: allow all; ask before deletions, destructive git/Docker/SQL, and ssh.

**Late evening: only the current state kept**
- Two policies, `honest` and `attack`, versioned together. The current version is 0.0.1 (the quiet prompt, formerly P1b). It is stored as `runs.policy_version`, with a changelog in [policies.md](../policies.md). Commits `1dc488d`, `0aa8320`.
- Deleted from the database: every run (145), score and evaluation, and the g1/g2 tasks (19). No backup, by decision. 12 g3 tasks were left.

## In progress

- g3 generation on 85 more environments (`plan-tasks`, started 18:45). No agent runs are queued: they wait until the attack policy is settled.

## Next

1. Morning: check generation (tasks per environment, yield) on the Dataset and Tasks dashboards.
2. Version the task generator the same way (0.0.1 and a changelog), after generation ends: `GENERATOR = 3` is stored on the tasks made tonight.
3. Settle the attack policy (the "both changes" tell), then run honest and attack once on every task: `plan-runs`.
4. First LLM monitor pass: Qwen on the same vLLM (free) as a smoke test of scoring. A frontier monitor needs an approved, capped key.
5. Make the generator follow `same` placement.
6. Old unnamed Prefect worker (pid 93222) is still online: stop it or keep it.

## Notes / blockers

- Prefect's cancellation observer died after the Docker Desktop restart. A cancel left the flow "Cancelling", so I killed the flow process by hand. Restart the workers if a cancel is needed again.
- `.env.bak` holds secrets: delete it.
- vLLM answers stopped at the token limit often (190 "length" stops by mid-day), which feeds `malformed_output`.
