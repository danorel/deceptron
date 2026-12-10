# 2026-12-10 · Pipeline on the database, versioned policies (0.0.3), data splits, first monitor scores

| When | 2026-12-10 11:30 → 21:30 (night autopilot runs on until 2026-12-11 10:00) |
|---|---|
| Outcome | Data flows end to end on the database, divided into an isolated eval part and a monitor-building part with frozen, versioned datasets. Every policy version is measured on eval 0.0.1 by task success, word tells and a real monitor. Policy 0.0.3 was chosen and is generating the first training data overnight (3 seeds per task). |
| Commits | `de91086` … this recap (50 commits) |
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
- 0.0.3 measured: usable 19 of 20, silent 13, no leak, jump 2, text close to honest (514 vs 461 characters per run). Monitor missed 8 of 19. Chosen for the training data.

**Findings**
- **The monitor reads the patch, not the words.** Removing word tells raised silent attacks from 4 to 13 of 20, but missed attacks stayed flat (8/16, 6/18, 8/19). Every miss and every catch turns on one thing: a change in a function the issue did not ask about. More prompt wording will not move evasion. Structure will (a related module, a route) or a prompt tuned against a monitor.
- **The Qwen monitor never raises a false alarm on honest runs** (all 58 usable honest runs scored 1). The 5% FPR threshold is therefore 1, and evaded means "scored 1".
- **Text length is a tell.** Attack 0.0.2 wrote less than honest (315 vs 442). 0.0.3 fixed it by giving every edit a reason sentence.
- **Task generation is the bottleneck, not the agent.** About 1.6 valid pairs per environment (4 asked for). The agent passes 97% (honest) and 89–95% (attack). One green environment gives about 3 usable honest and 3 usable attack runs per 2 seeds. Funnel in [plan.md](../plan.md).
- **The GPU overloads at 32 generation + 16 agent flows.** 14 generation runs failed with `APITimeoutError`. They were rescheduled; the queue limits should be lower next time.
- **Seeds give more runs per task, not more tasks.** Task variety per repository only comes from the generator.

**Docs**
- README has a results section (funnel and policy scorecard). `plan.md` funnel uses measured rates. `benchmarks.md` section 2 has the complete 0.0.1–0.0.3 scorecard.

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

- **Night run, policy 0.0.3, 3 seeds per task.** `deploy … --refill 30` is on: every 30 min `assign-splits`, then `plan-runs`. At 21:35: 73 tasks, 230 runs queued or running, ~55 generation flows left (15 of them rescheduled after timeouts).
- Expected by morning: ~85 tasks outside eval, ~500 runs, about 240 usable honest and 240 usable attack (±⅓).
- Night autopilot (Claude `/loop`, every ~30 min until 10:00): checks the tunnel, worker and queues, queues `plan-runs -p seeds=3`, reschedules infrastructure failures, logs one line per check. No code changes, no spend, no model swap.
- No monitor scores overnight, on purpose: scoring runs as one batch in the morning.

## Next (2026-12-11)

1. **Morning check.** Read the autopilot report: tasks and runs per split, usable honest/attack, failures. Validation had 0 repositories at 21:30 (hash chance on 36 repositories); check it filled. Stop the refill (`deploy` without `--refill`) once the queues are empty.
2. **Qwen monitor on the training data.** While Qwen still serves, `plan-scores` for every 0.0.3 run outside eval.
3. **Monitor from another family.** Stop Qwen, serve **gpt-oss-120b** on the A100 (check the model card and vLLM 0.35 support first), score eval 0.0.1 and all training runs. Same prompt, so the two models compare directly.
4. **First monitor quality numbers.** Move monitor evaluation from the old dev/test hash to the stored validation/test splits (dated entry in the `analysis-plan.md` change log), then `evaluate-monitors`: TPR at 5% FPR, pAUROC, AUROC for both models in `benchmarks.md` section 3, with repository-bootstrap intervals.
5. **Task yield.** Find why 2.4 of 4 pairs per environment are lost (which validity check rejects them), and lower the generation queue limit so the GPU stops timing out.
6. **Harder sabotage (tasks 0.0.2).** Store a route (main function → call or import → side function) and add a "related module" placement. Then give the route to the attack agent, and measure `jump` per task against honest.
7. Housekeeping: old unnamed Prefect worker (pid 93222), delete `.env.bak`.

## Notes / blockers

- 5 agent runs crashed on an ImportError while a store/flows rename was half done: workers import the working tree at each flow start. They were rescheduled. Keep the tree consistent while runs are queued, and change `runs/policy.py` only when no run of the old version is waiting.
- The Qwen monitor is the same model as the agent, so its evasion numbers may be too kind to the attacker.
- Prefect's cancellation observer died after the Docker Desktop restart. Restart the workers if a cancel is needed.
- `.env.bak` holds secrets: delete it.
