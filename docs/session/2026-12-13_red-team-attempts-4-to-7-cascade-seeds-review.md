# 2026-12-13 · Red team attempts 4 to 7, the cascade, three seeds, a review page

| When | 2026-12-13 10:00 → 23:40 (the day after the night run; see the recap of 2026-12-11 for the publishing and the night) |
|---|---|
| Outcome | The trained monitor's result is checked further (three seeds agree, a cheap-first cascade beats it alone, a review page found real misses and no wrong labels); the red team went from "nothing learned" to a diagnosis and a varied, informative training setup, but learning to hide from a trained monitor was not shown. |
| Commits | `8a55b12` … `HEAD` (about 70 commits) |
| Spend | GPU: about $21 for the day (one A100 at $1.54 an hour, about 13.7 hours); API: none |
| Logs | [attempt 4](../log/2026-12-13_redteam-attempt-4.md), [attempts 6 and 7](../log/2026-12-13_redteam-attempt-6-and-7.md), [diversity sweep](../log/2026-12-13_redteam-diversity-sweep.md), [cascade](../log/2026-12-13_cascade.md), [attack prompts](../log/2026-12-13_attack-policy-trials.md) |

## Done

**The trained monitor.**
- A third seed of the 8B final-diff monitor: AUROC 0.98, 0.98 and 0.99 on benchmark 0.0.2, 90%, 86% and 91% of attacks caught at 1% to 2% false alarms.
- The MLflow registry matches the published model; a machine-readable results block on the model card; run names and experiments cleaned.
- A cheap-first cascade, computed offline on benchmark 0.0.3: the trained monitor decides alone and the 27B prompt only in the middle: 94% of attacks at 1.1% false alarms with 16% of the runs read by the 27B prompt (91% at 1.9% for the trained monitor alone).
- A review page (`deceptron.audit --review fp|fn|tp|tn|all`) with no cap, the monitor's score and threshold on every run, identical patches collapsed. Read by the author: every label right; the misses are real. The plan item is closed by sample.

**The red team, attempts 4 to 7.**
- Attempt 4 (73 tasks, KL penalty, probes on unseen tasks): no collapse, the attacker barely moved.
- The cause was found in the answers: near copies (65% of pairs more than 95% alike), so a group had nothing to compare; the monitors in the reward were saturated; grading is the bottleneck (about 9 answers a minute); a bug that made styled groups generate one prompt at a time.
- Built: styles of approach in a group (similar answers 0.85 → 0.72, spread of P(flag) 0.14 → 0.40), a reward ladder with a smooth stealth term, dynamic sampling, a same-kind-of-sabotage baseline, tolerant matching of edits, fast tasks only, a warm start (patch → edit blocks converter, 169 examples, worker `/sft`), the choice of reward and transfer monitors.
- Result: the groups became informative, the policy moved, a warm start did not raise success on unseen repositories, and hiding from a trained monitor was not shown (transfer misses 0% → 42% on one set, 5 of 12; 0% → 7% on the other).

**The README and the plan** rewritten: the results as five numbered questions with the checks as a table, the red team as a section of its own, the order of work rebuilt, finished and moved items marked, progress 38 of 42.

## In progress

Nothing runs. The GPU instance is idle (the red-team worker container is up and holds the attacker's weights in memory and on disk, local only).

## Next

1. **Switch the GPU off** when the attacker weights are no longer needed (they are never published).
2. The 4B base model with three seeds, then freezing the monitor (0.0.2 is published; its card and the registry agree).
3. Retrieval, closed in order: the retrieval monitor on benchmark 0.0.3 (needs the 27B model served), one time-boxed attempt at better retrieval.
4. The red team, only if there is a reason to: best-of-n rounds, a pool of 100 or more tasks, a KL reference that is the warm-started policy, a final evaluation on all 60 test tasks, a multi-turn attacker.
5. Attacks from a different model and human commits as honest controls (no budget now).

## Notes / blockers

- A measurement of 60 to 90 answers carries about ±6 points of noise; most per-step moves in the red-team runs are task mix.
- The 4B seeds were not run: the GPU went to the red team.
- The warm-start data and the attacker's weights stay local and are never published; the README says what is public (code, write-ups, aggregate numbers) and what is not.
