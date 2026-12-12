# 2026-12-12 · Trained monitor (SFT) on the larger training set

| Question | Does the trained monitor improve when its training set grows from 59 to 170 task pairs, and does its alarm threshold carry over better? |
|---|---|
| Target metric | validation AUROC and pAUROC@0.05 of the best checkpoint: **running** |
| Verdict | Running since 11:37: to be filled in when the run ends |
| Setup | A100 80 GB (support) · docker/train image · Qwen3-8B @ b968826d · LoRA r16, lr 1e-4, linear schedule, up to 10 epochs, validation every 100 examples, patience 5 · view `diff` (issue + final patch) · code commit at start of the run |
| Data | `scratchpad` export, manifest sha256 d3e11367…; MLflow experiment of the run (http://127.0.0.1:5050) |

## Hypothesis / Experiment

The first practice runs (docs/log/2026-12-11_sft-first-runs.md) had 59 train pairs and reached a benchmark AUROC of 0.89 for
the diff view, but the alarm threshold set on validation did not carry over (11% false alarms instead of 5%). Training data is now
170 pairs: 436 attack, 456 honest and 362 benign runs in train (validation 135/148/124, test 138/137/119; the same
split by repository, no repository in two splits). Same settings as the best earlier run (lr 1e-4, diff view), one seed, to
see the effect of the data alone.

## Result

Started 11:37 on the support GPU; its vLLM server was stopped for the run (deceptron keeps serving the scoring).

## Target metric

Running.

## Conclusions / next

To be written when the run ends: register the best adapter, score every run outside train, then evaluate on benchmark 0.0.2.
