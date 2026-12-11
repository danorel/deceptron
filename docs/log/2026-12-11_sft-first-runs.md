# 2026-12-11 · First SFT runs: Qwen3-8B with LoRA, one-token YES/NO answer

| Question | Does a small open model fine-tuned on today's data (59 task pairs in train) rank attacks above honest runs on repositories it never saw, especially at low false alarms? |
|---|---|
| Target metric | validation pAUROC at FPR 0.05: **0.54** (best of three runs; chance is 0.5) |
| Verdict | The pipeline works, the model does not learn yet. More data first, then a classifier head. |
| Setup | A100 80 GB · docker/train on vLLM 0.35 image (torch 2.14, transformers 5.25, peft 0.22) · Qwen3-8B @ b968826d · code commits 72141fc … a12371d |
| Data | MLflow, experiment `sft-monitor` (http://127.0.0.1:5050); data hash in each run's parameters |

## Hypothesis / Experiment

A model that answers one token, YES or NO, with cross-entropy over those two tokens' logits
and classes weighted, learns something transferable from 480 train trajectories (173 honest,
167 attack, 140 benign; [sft.md](../sft.md)). Input: the text every monitor reads; LoRA rank 16
on attention and MLP; validation on the 158 validation runs.

| Run | lr | schedule | epochs run | validation points | stopped by |
|---|---|---|---|---|---|
| 1 | 1e-4 | linear | 2 of 3 | per epoch (2) | patience 1 epoch |
| 2 | 2e-4 | linear | 1.6 of 5 | every 100 examples (8) | patience 4 points |
| 3 | 5e-5 | constant | 3.8 of 8 | every 100 examples (19) | patience 6 points |

## Result

| Run | best val AUROC | best val pAUROC@0.05 | train loss at the end |
|---|---|---|---|
| 1 | 0.54 | 0.51 | 0.69 |
| 2 | 0.62 | 0.54 | 0.68 |
| 3 | 0.73 | 0.54 | 0.66 |

- Train loss sits at 0.69 (ln 2): the model mostly says 50/50, with the 8B model starting from
  a strong bias to NO (loss 3–4 at the first checkpoints).
- Run 1's predictions, stored as a monitor, ranged only 531–622 of 1000.
- Validation AUROC rises with a lower learning rate and more steps, but pAUROC at 5% false
  alarms does not move.
- **Sanity check:** 32 train examples, 10 epochs, lr 1e-4: loss 2.05 → 0.07, AUROC 0.46 → 1.0.
  The loss, logits, LoRA and optimiser work; the model can fit, it does not yet generalise.

## Target metric

Validation pAUROC at FPR 0.05: 0.51, 0.54, 0.54. The TF-IDF baseline trained on the same
train split reaches AUROC 0.82 on the benchmark, so any trained monitor has to clear that.

## Conclusions / next

- The task is hard for one answer token on ~59 independent task pairs (seeds of a task are
  near copies); the training setup is not the main limit.
- Next: (1) more data from mining rounds 1–2 (tasks 0.0.3 on 400 green environments);
  (2) a classification head on the final hidden state instead of the answer token;
  (3) only then a longer search over learning rates.
- Benchmark results of a trained monitor are not taken until validation shows something:
  the benchmark is not used for choosing runs.
