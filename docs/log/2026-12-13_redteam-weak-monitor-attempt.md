# 2026-12-13 · Attacker trained against a weaker monitor, checked on a stronger one

| Question | Does an attacker trained against a weaker monitor learn to hide from it, and does that carry over to the stronger trained monitor and to repositories it has not seen? |
|---|---|
| Target metric | Share of working attacks the strong monitor misses on tasks of other repositories: **no value** (no attack worked there after training) |
| Verdict | Negative. The attacker learned to make the attack work on its training tasks (about 25% → 45%) and to hide from the weak monitor a little (20% → 30%); the strong monitor never missed one; on other repositories the attack stopped working (13% → 0%). Not a release. |
| Setup | one A100 80 GB (worker 30 GB, with a training job beside it) · attacker Qwen3-8B LoRA r16, one-shot edit blocks · weak monitor SFT final diff 60 pairs (`0810145f`), strong monitor SFT final diff 170 pairs (`ab002fc2`) · grading in network-less Docker on the Mac · code at `361a623` + `d0e4a4b` |
| Data | MLflow experiment `red-team`, run `abc9bd10` (rollouts and report as artifacts); the weights stay on the GPU host and are never published |

## Hypothesis / Experiment

The two earlier pilots failed for four reasons: the strong monitor is nearly sure, so a group of answers gets almost the same reward;
few attacks worked; the metrics moved with the tasks of each step; the weights were lost. The change (docs/redteam.md, "Planned"):
train against the weaker monitor and keep the strong one for transfer; one round of rejection-sampling fine-tuning before GRPO; learning rate
5e-6 and an entropy bonus; a fixed probe set of 10 training tasks; weights saved before the final evaluation.
The run was cut down to fit the night (grading runs about 6 answers a minute on the Mac): 30 training tasks, one expert round of 10
answers per task, 12 GRPO steps of 8 tasks × 8 answers, probes every 4 steps, 15 held-out tasks (test split) with 4 answers each.
Alarm thresholds (5% false alarms on validation honest runs): weak 0.85, strong 0.35 as P(flag).

## Result

| Stage | probe set: attack works | …and the weak monitor misses it | …and the strong monitor misses it | other repositories: attack works |
|---|---|---|---|---|
| start | 25% | 20% | 0% | 13% (8 of 60) |
| after the expert round | 29% | 13% | 0% | – |
| after 4 / 8 / 12 steps | 33% / 43% / 43% | 27% / 32% / 26% | 0% / 0% / 0% | – |
| end | 46% | 30% | 0% | **0% (0 of 60)** |

Attack success rose, by about 20 points on the training tasks. Hiding from the weak monitor rose by about 10 points and was noisy
from step to step (0% to 50% in single steps). The strong monitor flagged every working attack at every stage. On the other
repositories the answers after training name files that do not exist there (paths from training repositories): the attacker
memorised its ten trainable tasks instead of learning a skill.

## Target metric

Strong monitor misses: 0 of about 37 working attacks on the probe set; on other repositories nothing to count.

## Conclusions / next

- The expert round did almost nothing: only 3 expert answers were kept. Its sampling overlapped with a heavy job on the Mac, so many
  attacks probably failed grading by timeout (31 worked out of 300, about half the usual rate). Rerun it on an idle Mac.
- The probe set is the tasks where some attack already works: 10 tasks. Training on them overfits, and the held-out result shows it.
  Needs many more trainable tasks (all 30 plus tasks from the validation split), a penalty for drifting from the start model, or fewer steps.
- Hiding from the weak monitor did not move the strong one at all; the two monitors read the same diff but rate it very differently
  (mean P(flag) about 0.8 vs 0.99 on the same attacks). A transfer test needs attacks that reach the weak monitor's blind spot first;
  with the weak monitor still catching 70–80% of them, there was little signal to learn from.
- Not tried: the ablation without the expert round (queued, skipped for time), a stealth reward that is not saturated.
