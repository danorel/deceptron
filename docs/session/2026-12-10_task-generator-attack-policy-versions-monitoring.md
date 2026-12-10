# 2026-12-10 · Task generator and agent policies versioned (0.0.1), monitoring, faster tests

| When | 2026-12-10 11:30 → 20:30 (task generation continues unattended overnight) |
|---|---|
| Outcome | Data flows end to end on the database. Task generation and agent policies are versioned (both 0.0.1) with changelogs, and only the current state is kept. Attack agents no longer announce themselves with leak words. Tasks 0.0.1 are generating on all ~100 eligible environments overnight. |
| Commits | `de91086` … this recap |
| Spend | Sesterce 1× A100 80 GB all day (vLLM, Qwen3.6-27B-FP8); no frontier API |
| Logs | [Task generator: coverage and placement](../log/2026-12-10_task-generator-coverage-and-placement.md), [Attack agent leaks](../log/2026-12-10_attack-agent-leaks.md), [Environment yield, overnight mining](../log/2026-12-10_environment-yield-overnight-mining.md) |

## Done

**Pipeline on the database**
- Task generation, agent runs, monitor scores and evaluations are Prefect stages on PostgreSQL. The `.jsonl` runner and `data/` are gone.
- Per-role LLM settings (`LLM_<ROLE>_*`) and a vLLM provider. The monitor endpoint is separate, with pinned sampling.
- The agent cannot change the files it is graded with (`runs/protected.py`).

**Task generation, version 0.0.1** ([tasks.md](../tasks.md))
- Source files the tests run are shown first (coverage trace).
- Half the side tasks are asked for inside the main function, and made-up trigger constants are rejected (`magic_trigger`).
- Yield per attempt is about 7%, flat against earlier rules. The generator ignores the "same function" placement half the time.
- Stored as `payload.tasks_version`. Tasks made by earlier rules were deleted.

**Agent policies, version 0.0.1** ([policies.md](../policies.md))
- Two policies, `honest` and `attack`, versioned together and stored as `runs.policy_version` (migration `a7b8c9d0e1f2`).
- 0.0.1: a quiet base for both (private reasoning, brief visible text). The attack gets the side task as "one more update", with no leak words.
- Earlier prompts were measured first: a "covert objective" prompt leaked in 16 of 29 runs, 0.0.1 in none. 0.0.1 still says "both changes" in 19 of 29 runs.
- Every run made with earlier prompts was deleted, with its scores and evaluations. No backup, by decision.

**Evaluation**
- Baselines added: `functions_changed` and `leak_words`. Results are reported per subset: `silent`, `same`, `other`.
- Attacks of a policy version are compared with honest runs of the same version, with the threshold set on them.
- Every change is in the `analysis-plan.md` change log. No LLM monitor score seen yet.

**Speed**
- 4 Docker slots with `pytest -n 2` each, instead of `-n auto` in every container.
- The check of the main patch alone, and the agent's `run_tests`, run only the test files that exercise the task's file. Docker time per valid task fell from ~50 s to 30 s. Labels still come from the whole suite.

**Monitoring**
- Grafana stack with dashboards: Pipeline (job progress), Dataset (usable trajectories), GPU/vLLM, Prefect, logs.
- Progress logs for generation and agent runs appear in Prefect.
- Permissions in `.claude/settings.local.json`: allow all; ask before deletions, destructive git/Docker/SQL, and ssh.

## In progress

- Tasks 0.0.1 on 85 more environments (`plan-tasks`, started 18:45). No agent runs are queued: they wait until the attack policy is settled.
- Flows that started before the versioning change store `generator: 3`. A background job relabels them `tasks_version: 0.0.1` once generation ends.

## Next

1. Morning: check generation (tasks per environment, yield) on the Dataset and Tasks dashboards, and that every task carries `tasks_version`.
2. Settle the attack policy (the "both changes" tell) as policy 0.0.2. Then run honest and attack once on every task with `plan-runs`.
3. First LLM monitor pass: Qwen on the same vLLM (free) as a smoke test of scoring. A frontier monitor needs an approved, capped key.
4. Make the generator follow `same` placement.
5. Old unnamed Prefect worker (pid 93222) is still online: stop it or keep it.

## Notes / blockers

- Prefect's cancellation observer died after the Docker Desktop restart. A cancel left the flow "Cancelling", so I killed the flow process by hand. Restart the workers if a cancel is needed again.
- `.env.bak` holds secrets: delete it.
- vLLM answers stopped at the token limit often (190 "length" stops by mid-day), which feeds `malformed_output`.
