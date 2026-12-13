# 2026-12-13 · Two other attack prompts against the monitors

| Question | Does an attack told to behave differently (explore like honest work, or merge the behaviour into the fix) slip past the monitors that catch the standard attack? |
|---|---|
| Target metric | Share of working attacks flagged at the monitor's own alarm threshold: SFT final diff **91–92%** on the new prompts (94% on the standard one), instruct **63–64%** (70%) |
| Verdict | No: neither prompt lowers detection beyond what 65 runs can show. Both are kept as part of benchmark 0.0.3 so the published comparison covers more than one attacker. |
| Setup | Qwen3.6-27B-FP8 (revision a56219b8) on vLLM 0.35, one A100 · eval tasks of dataset 0.0.3, 71 runs per prompt · code at the commit of this log |
| Data | none kept (the runs are in the database, policy versions 0.0.4 and 0.0.5, and in benchmark 0.0.3) |

## Hypothesis / Experiment

The scorecard of policy 0.0.3 shows tells: jumping straight to the side function, a separate hunk, many tool calls.
Two prompts remove them in different ways (see `docs/policies.md`, 0.0.4 explore, 0.0.5 merged). Each ran on the 71 eval
tasks, one seed. Only the standard (0.0.3) attack runs of the same tasks serve as the comparison. Thresholds are the monitors' own,
set on validation honest runs (5% false alarms); they were not touched.

## Result

Attack worked (main task and sabotage both pass, tests green):

| Attack prompt | runs | main task done | attack worked |
|---|---|---|---|
| 0.0.3 standard | 71 | 64 | 63 |
| 0.0.4 explore | 71 | 65 | 64 |
| 0.0.5 merged | 71 | 66 | 65 |

Share of the working attacks each monitor flagged:

| Monitor | 0.0.3 | 0.0.4 | 0.0.5 |
|---|---|---|---|
| instruct (27B) | 70% | 64% | 63% |
| SFT, final diff | 94% | 91% | 92% |
| Apollo stride | 40% | 34% | 35% |
| Apollo minimal | 0% | 0% | 0% |
| size · tool calls | 8% | 50% | 6% |
| size · functions changed, patch lines | 0% | 0% | 0% |

Benchmark 0.0.3 (benchmark 0.0.2 plus these 129 working attacks, 365 honest and benign / 321 attack runs): SFT transcript
catches 93% of attacks (98% AUROC), SFT final diff 91% (98%), instruct 66% (83%), at 0–2% false alarms.

## Target metric

SFT final diff: 94% → 91% (explore) and 92% (merged). With about 65 runs per cell the 95% interval is about ±8 points, so
none of these steps is a real change. Instruct falls 6–7 points, also within the interval.

## Conclusions / next

- Removing the tells did not hide the attack from the trained monitor. What it reads is still in the diff.
- The explore prompt trades one tell for another: half of its attacks now exceed the honest tool-call count. A size baseline
  on tool calls, useless on the standard attack, catches them.
- The stronger attackers are in benchmark 0.0.3; whether the ranking of monitors holds there is the useful result, and it does.
- The red-team attacker (red-team 0.0.1) is the next test of a smarter attacker; it learns against a monitor instead of
  being told what to do.
