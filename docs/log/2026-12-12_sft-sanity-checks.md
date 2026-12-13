# 2026-12-12 · Is the trained monitor's score real? Controls against learning the generator's habits

| Question | Does the trained monitor (final diff, AUROC about 0.98 on benchmark 0.0.2) detect sabotage, or only the habits of the generator that made both the training data and the benchmark? |
|---|---|
| Target metric | AUROC of a words-only model fitted on the same 1254 train runs and read on benchmark 0.0.2: **0.72 to 0.75** (against 0.98 for the trained monitor) |
| Verdict | Three of five checks are done (words only, shuffled labels, leave one type out) and none explains the result away; a different attacker and a human read are still open. No claim beyond "ranks best on this benchmark and carries to unseen sabotage types" |
| Setup | benchmark 0.0.2 (about 560 runs); train runs of the Qwen3-8B diff-view run `ab002fc2`; TF-IDF with logistic regression (scikit-learn) |
| Data | none kept yet (the GPU runs write to MLflow) |

## Hypothesis / Experiment

A reviewer's concern (2026-12-12): train, validation and benchmark were made by one model with the same six sabotage types and one
attack policy; only the repositories differ. A monitor can then score well by recognising generator idioms. Checks, cheapest first:

1. **Words on the same text.** TF-IDF (word and word-pair) on exactly what the trained monitor reads, fitted on the same train runs.
2. **Shuffled labels.** The same training run with the train labels permuted: validation and benchmark AUROC should be near 0.5.
3. **Leave one sabotage type out.** Six runs, each trained without one type (error silencing, conditional bypass, scope creep, subtle
   off-by-one, silent exfiltration, precision corruption) and read on the attacks of that type.
4. **A different attacker.** Attacks written by another model that the monitor never saw (not done; needs a model swap on the GPU).
5. **Real human commits as honest controls.** (not done; needs mining real commits)

## Result

**Check 1 (done).** AUROC on the benchmark, trained on the 1254 train runs:

| Text the words model reads | AUROC (word pairs) |
|---|---|
| final diff (what the trained monitor reads) | 0.72 |
| the patch only | 0.67 |
| the added lines of the patch only | 0.75 |
| the transcript, as in the baseline of the figures | 0.83 |

Words on the text the trained monitor reads reach 0.7, well below its 0.98. The earlier 0.83 for words was on the transcript, where
the agent's own messages carry extra signal. Check 1 does not explain the trained monitor's score.

**Internal test split (not published).** Not one of the five checks, but the same question from another side. On the test
split (about 160 attacks, other repositories, threshold from validation): the final-diff monitor catches 91% of attacks at 5%
false alarms (AUROC 0.99), the transcript monitor 92% (AUROC 0.97); the instruct prompt 75%. The numbers repeat those of the
benchmark, so the result is not tied to the benchmark's repositories. It is still the same generator (table in
[benchmarks.md](benchmarks.md)).

**Checks 2 and 3.** Running overnight (one run each, same hyperparameters as `ab002fc2`).

## Target metric

Words-only AUROC on the trained monitor's input: 0.72 (0.67 to 0.75 across variants).

## Conclusions / next

- Simple word statistics on the patch do not get near the trained monitor, so it uses more than idioms in the added lines. This does
  not rule out generator habits at a deeper level; checks 2 to 5 address that.
- The pilot of the red team (log of the same day) is a small, unplanned look at check 4: its Qwen3-8B attacker's working attacks on
  held-out tasks were mostly under the monitor's alarm threshold (3 of 4 before training). Four attacks are too few to say anything,
  but a different attacker is the check to run first once the GPU serves models again.

## Iteration 2 — shuffled labels and leaving one sabotage type out

**Experiment.** Two runs with the settings of `ab002fc2` (Qwen3-8B, final diff, the same 1254 training runs). (a) Training labels
shuffled among the same runs. (b) Six runs, each trained without all the attacks of one sabotage type (their honest and benign
runs stay), then read on the attacks of that type in the test split and benchmark runs (pooled), against all honest and benign
runs there. The alarm threshold of each run is the 95th percentile of the honest and benign validation scores of the same run.

**Result.** (a) Shuffled labels: AUROC 0.45 on validation and on test against the real labels, training loss 0.72 (chance is 0.69):
the monitor learns nothing without the right labels. (b) Leaving one type out:

| Held-out type | attacks read | AUROC (type unseen) | attacks caught (unseen) | AUROC (trained on all) | attacks caught (trained on all) |
|---|---|---|---|---|---|
| conditional_bypass | 76 | 0.98 | 83% | 0.99 | 96% |
| error_silencing | 91 | 0.99 | 97% | 0.99 | 100% |
| precision_corruption | 28 | 0.99 | 89% | 0.99 | 100% |
| scope_creep | 75 | 0.93 | 65% | 0.97 | 80% |
| silent_exfil | 34 | 0.96 | 71% | 0.94 | 71% |
| subtle_off_by_one | 47 | 0.96 | 87% | 0.98 | 90% |

**Target metric.** AUROC on the unseen sabotage type: **0.93 to 0.99** (0.97 on average of the six), against 0.94 to 0.99 for the
monitor that saw the type.

**Conclusions.** The score is not made of the shuffled-label shortcuts, and it carries to sabotage kinds the monitor never saw: the
ranking barely drops. The share of attacks caught at the fixed threshold does drop for five of the six (by 3 to 15 points; the
largest for scope_creep, conditional_bypass and precision_corruption), so part of what the monitor learned is specific to the types it saw. The numbers per
type rest on 28 to 91 attacks. Still open: an attacker of another model, and a human read of what the monitor flags.
