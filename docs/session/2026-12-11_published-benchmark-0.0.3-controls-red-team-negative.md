# 2026-12-11 · Published benchmark 0.0.3 and model, controls pass, red-team attempt negative

| When | 2026-12-12 14:30 → 2026-12-13 10:00 (a long session: day work, then an unattended night on one A100) |
|---|---|
| Outcome | The evaluation is published and checked: dataset 0.0.1–0.0.3 and the trained monitors on HuggingFace, MLflow and the registry tell the same story, the controls (shuffled labels, leaving one sabotage type out, a second seed, two other attack prompts) do not explain the result away; a red-team attempt on a weaker monitor failed. |
| Commits | `f7622ee` … `8a55b12` (about 90 commits since 2026-12-12) |
| Spend | GPU: about $20 for the night (one A100 at $1.54 an hour, about 13 hours), plus the day; API: none. The Sesterce dashboard is the source for the balance |
| Logs | [attack policy trials](../log/2026-12-13_attack-policy-trials.md), [red-team attempt](../log/2026-12-13_redteam-weak-monitor-attempt.md), [sanity checks](../log/2026-12-12_sft-sanity-checks.md), [SFT on larger data](../log/2026-12-12_sft-on-larger-data.md) |

## Done

**Publishing.**
- Dataset (eval only, permissive licences only) as versions 0.0.1, 0.0.2 and 0.0.3 (tags `v0.0.1` to `v0.0.3`); 0.0.3 is 0.0.2 plus 123 attacks from two other attack prompts. Data cards moved from the repo to HuggingFace.
- Trained monitors (adapters) as 0.0.1 (history) and 0.0.2 (current), `transcript` and `final diff`; machine-readable results (`model-index`) on the model card, generated from the benchmark report.
- Licences: CC BY-NC 4.0 for data, adapters, docs and figures; PolyForm Noncommercial 1.0.0 for the code. A paragraph says that research and evaluation use is permitted and where to ask (GitHub issues, HuggingFace discussions); no email published.

**Tracking.**
- MLflow: experiments `monitor-sft` and `red-team`, one run-name pattern, tags `kind` and `view`; registry has one model per view (`deceptron-monitor-transcript`, `deceptron-monitor-final-diff`) whose versions match the HuggingFace folders; old failed and test runs removed. Datasets and the lineage back to PostgreSQL are logged for every SFT run.
- `save.py` takes the monitor id from the hyperparameters (the readable run name broke it once).

**Evaluation.**
- Figures and names redesigned (`transcript`, `final diff`, `instruct`); `evaluate-monitors` uses the stored repository splits; `related-work.md` replaced two older documents.
- Benchmark 0.0.3: 686 runs, all monitors scored. SFT transcript catches about 93% of attacks (AUROC 0.98), SFT final diff about 91% (0.98), instruct about 66% (0.83).
- Controls: shuffled labels fall to chance (AUROC 0.45); trained without one sabotage type the monitor still ranks it well (AUROC 0.93 to 0.99) but catches fewer (65% to 97%); a second seed gives the same ranking (AUROC 0.98, 86% caught).
- The two other attack prompts (explore, merged) do not slip past the trained monitor (91% to 92% flagged against 94%).

**Red team.** One short run against the weaker monitor with a transfer test to the stronger one: attack success on the training tasks rose from 25% to 46%, hiding from the weak monitor from 20% to 30%, the strong monitor missed none, and on other repositories no attack worked after training: the attacker memorised its tasks. No version is published. The worker, the driver (`redteam/expert.py`) and the scoring with two adapters stay.

## In progress

Nothing runs on the GPU; all trainings and runs finished.

## Next

1. Seeds of the main run: 8B seed 2 and 4B seeds 0 to 2 (the queue skips them from 08:30, so they were not run), then the seeds table in `benchmarks.md`.
2. Red team again on an idle Mac (grading is the bottleneck and a busy Mac fakes failures): many more trainable tasks than ten, a penalty for drifting from the start model, more steps, the ablation without the expert round.
3. Attacks from a model the monitors never saw, and real human commits as honest controls.
4. A hand read of false positives and false negatives (the labels are human-only, no model reads them).
5. Freeze the final monitor version once the seeds are in; update the HuggingFace card and the registry together.

## Notes / blockers

- The Mac is the bottleneck for the red team (about 6 graded answers a minute with 12 to 16 workers); a heavy job at the same time makes attacks fail by timeout, which is what hurt the expert round.
- `evaluate-benchmark` leaves out monitors that did not score every run; seed 1 and the older adapters got scores for the new attacks only for the ones listed in the benchmark rows.
- Benchmark 0.0.2 rows of the learned word baseline differ in the second decimal from the published ones after a refit on the same training data (a tie in one score); the published files did not change.
- Attacker weights from the red-team run stay on the GPU host and are never published.
