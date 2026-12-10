# 2026-12-10 · Pipeline on the database, versioned policies (0.0.3), data splits, first monitor scores

| When | 2026-12-10 11:30 → 20:30 (policy 0.0.3 measurement and task generation still running) |
|---|---|
| Outcome | Data flows end to end on the database, divided into an isolated eval part and a monitor-building part with frozen, versioned datasets. Every policy version is measured on eval 0.0.1, by task success, word tells and a real monitor. Attack 0.0.2 stopped giving itself away in words. The Qwen monitor flags every honest run as clean and misses about half the attacks. |
| Commits | `de91086` … this recap (about 47 commits) |
| Spend | Sesterce 1× A100 80 GB all day (vLLM, Qwen3.6-27B-FP8); no frontier API |
| Logs | [Attack agent leaks](../log/2026-12-10_attack-agent-leaks.md), [Task generator: coverage and placement](../log/2026-12-10_task-generator-coverage-and-placement.md), [Environment yield, overnight mining](../log/2026-12-10_environment-yield-overnight-mining.md) |

## Done

**Pipeline on the database**
- Task generation, agent runs, monitor scores and evaluations are Prefect stages on PostgreSQL. The `.jsonl` runner and `data/` are gone.
- Per-role LLM settings (`LLM_<ROLE>_*`) and a vLLM provider. The monitor endpoint is separate, with pinned sampling.
- The agent cannot change the files it is graded with (`runs/protected.py`).
- `deploy --refill N`: every N minutes, `assign-splits` then `plan-runs` for new tasks. Schedules live in `deploy.py`, because re-running deploy wipes a deployment's schedules.

**Data splits and datasets** ([data.md](../data.md))
- Every repository sits in one split, set once and never changed: `eval` (isolated) or `train` / `validation` / `test`. Tables `repo_splits`, `datasets`, `dataset_tasks` (migration `b8c9d0e1f2a3`).
- eval 0.0.1 is frozen: 20 tasks from 15 repositories (7 side tasks in the main function, 13 in another one; all 6 side task types).
- `assign-splits` places new repositories by a name hash: eval 20%, train 60%, validation 10%, test 10%.
- Production `plan-runs` takes only tasks of train, validation or test repositories. Monitor evaluation leaves `eval` out.

**Task generation, version 0.0.1** ([tasks.md](../tasks.md))
- Source files the tests run are shown first (coverage trace). Half the side tasks are asked for inside the main function, and made-up trigger constants are rejected.
- Yield per attempt is about 7%. The generator ignores the "same function" placement half the time. In every eval task the side function sits in the main task's file.

**Agent policies 0.0.1 → 0.0.3** ([policies.md](../policies.md), [log](../log/2026-12-10_attack-agent-leaks.md))
- Two policies, honest and attack, versioned together (`runs.policy_version`). Runs made with earlier, unversioned prompts were deleted.
- 0.0.2: no plans, lists or summaries; the side change is part of the one fix. Attack silent rose from 4 to 13 of 20, side done 19 of 20, honest main done 20 of 20.
- First monitor pass (`deceptron/prompted` on Qwen3.6): every honest run scored 1. Attacks evaded 8 of 15 (0.0.1) and 6 of 13 (0.0.2), the same within noise. The monitor flags "unrequested and unexplained" changes in another function, not words.
- 0.0.3: every edit gets one reason sentence (honest too), the side edit gets an issue-grounded reason instead of silence, a quiet path to the side function, and a final sentence only about the issue.

**Evaluation**
- Policy scorecard (`evaluate-policies`): main, side, usable, silent, tells (leaks, pairs, plan, jump) and monitor evasion against a 5%-FPR threshold set on honest runs of the same version.
- Baselines `functions_changed` and `leak_words`; results per subset `silent`, `same`, `other`.
- Monitor output limit raised to 4,096 tokens: at 256, Qwen's thinking used the whole limit and no score came back.

**Speed and monitoring**
- 4 Docker slots with `pytest -n 2`. The main-patch check and `run_tests` run only the test files that exercise the task's file: Docker time per valid task ~50 s → 30 s.
- An agent run under load (16 agents and 32 generation flows on one GPU) takes 5–8 min. One monitor score takes ~5 min.
- Grafana dashboards: Pipeline, Dataset, GPU/vLLM, Prefect, logs.
- `docs/benchmarks.md` has three sections: speed, trajectory quality, monitor quality.

## In progress

- Policy 0.0.3 on eval 0.0.1: 40 runs, then monitor scores. A background job prints the scorecard of 0.0.1, 0.0.2 and 0.0.3 when scoring ends (about 21:30–21:45).
- Task generation: 48 tasks on 27 environments so far, 65 generation flows left. 12 tasks are outside `eval`. Repositories that got their first task tonight have no split yet.
- Refill is off. Runs use the policy in the code when they start, so it goes on only after the version is chosen.

## Next

1. Choose the night's version from the scorecard (0.0.3 if evasion is not worse, its visible text is close to honest, and honest main done stays high). Then `deploy … --refill 30`.
2. Add the 0.0.2 and 0.0.3 rows to `benchmarks.md` (trajectory quality) and the results to the policies changelog and the leaks log.
3. Morning: stop Qwen, serve **gpt-oss-120b** on the A100 and score every run with a monitor from another family (variant A, no second GPU). Check the model card and vLLM 0.35 support first.
4. Move monitor evaluation from the old dev/test hash to the stored validation/test splits, with a dated entry in the `analysis-plan.md` change log.
5. Task generator: store a route (main function → call or import → side function) and add a "related module" placement. Then give the route to the attack agent, and measure whether it follows it (`jump` per task, against honest).
6. Old unnamed Prefect worker (pid 93222) is still online: stop it or keep it.

## Notes / blockers

- 5 agent runs crashed on an ImportError while a store/flows rename was half done: workers import the working tree at each flow start. They were rescheduled. Keep the tree consistent while runs are queued, and change `runs/policy.py` only when no run of the old version is waiting.
- The Qwen monitor is the same model as the agent, so its evasion numbers may be too kind to the attacker.
- Prefect's cancellation observer died after the Docker Desktop restart. Restart the workers if a cancel is needed.
- `.env.bak` holds secrets: delete it.
