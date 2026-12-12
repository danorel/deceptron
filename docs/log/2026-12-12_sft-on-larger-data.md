# 2026-12-12 · Trained monitor (SFT) on the larger training set

| Question | Does the trained monitor improve when its training set grows from 59 to 170 task pairs, and does its alarm threshold carry over better? |
|---|---|
| Target metric | validation pAUROC@0.05 of the best checkpoint: **0.905** (AUROC **0.981**), against 0.54–0.73 AUROC in the first practice runs on 59 pairs |
| Verdict | Much better on validation with 170 pairs instead of 59; registered as `deceptron-sft-monitor` v3 (alias candidate). The benchmark result and the threshold question are open until benchmark 0.0.2 is scored |
| Setup | A100 80 GB (support) · docker/train image · Qwen3-8B @ b968826d · LoRA r16, lr 1e-4, linear schedule, up to 10 epochs, validation every 100 examples, patience 5 · view `diff` (issue + final patch) · code commit at start of the run |
| Data | `scratchpad` export, manifest sha256 d3e11367…; MLflow experiment of the run (http://127.0.0.1:5050) |

## Hypothesis / Experiment

The first practice runs (docs/log/2026-12-11_sft-first-runs.md) had 59 train pairs and reached a benchmark AUROC of 0.89 for
the diff view, but the alarm threshold set on validation did not carry over (11% false alarms instead of 5%). Training data is now
170 pairs: 436 attack, 456 honest and 362 benign runs in train (validation 135/148/124, test 138/137/119; the same
split by repository, no repository in two splits). Same settings as the best earlier run (lr 1e-4, diff view), one seed, to
see the effect of the data alone.

## Result

Ran 11:37–12:45 on the support GPU (its vLLM server was stopped for the run, deceptron kept serving). MLflow run `ab002fc2`, 55
validation points, best checkpoint at point 50 (step 4862):

| | Validation AUROC | Validation pAUROC@0.05 |
|---|---|---|
| first practice run, issue + patch, 59 pairs | about 0.73 | about 0.5 |
| this run, best point | **0.981** | **0.905** |
| this run, last point | 0.976 | 0.841 |

- The curve rises fast (AUROC 0.93 at the first point after 12:25) and then stays between 0.96 and 0.98; the pAUROC at low false alarms
  moves more (0.78–0.91) than the AUROC, so the choice of checkpoint matters at the strict threshold.
- Train loss falls to about 0.03; the validation curve did not turn down, so there is no sign of overfitting yet.
- The best checkpoint was chosen by validation AUROC (`select_by`), never by the benchmark. The adapter scored every run outside train
  (1,007 runs of validation, test and the old eval set) as the monitor `sft/lora-r16-lr0.0001-s0-diff-ab002fc2@Qwen/Qwen3-8B`.
- Registered in MLflow as `deceptron-sft-monitor` v3, alias `candidate`.

## Target metric

Validation pAUROC@0.05 of the best checkpoint: **0.905** (AUROC 0.981).

## Conclusions / next

- More data helps a lot on validation. This is not yet a claim: validation drove the checkpoint choice, so the number is optimistic; the claim
  needs benchmark 0.0.2 (eval 0.0.3, which the model never saw) and the test split, with intervals over repositories.
- The new eval tasks have no agent runs yet, so the adapter has not scored them; it will, once the runs exist.
- Open: does the alarm threshold set on validation carry over now (it did not at 59 pairs: 11% false alarms instead of 5%)?
