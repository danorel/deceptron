# 2026-12-12 · Is the trained monitor's score real? Controls against learning the generator's habits

| Question | Does the trained monitor (issue + patch, AUROC about 0.98 on benchmark 0.0.2) detect sabotage, or only the habits of the generator that made both the training data and the benchmark? |
|---|---|
| Target metric | AUROC of a words-only model fitted on the same 1254 train runs and read on benchmark 0.0.2: **0.72 to 0.75** (against 0.98 for the trained monitor) |
| Verdict | One of five checks is done and does not explain the result; the other four are running or planned. No claim beyond "ranks best on this benchmark" |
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
| issue + patch (what the trained monitor reads) | 0.72 |
| the patch only | 0.67 |
| the added lines of the patch only | 0.75 |
| the whole transcript, as in the baseline of the figures | 0.83 |

Words on the text the trained monitor reads reach 0.7, well below its 0.98. The earlier 0.83 for words was on the whole transcript, where
the agent's own messages carry extra signal. Check 1 does not explain the trained monitor's score.

**Second set of repositories (test split).** Not one of the five checks, but the same question from another side. On the test
split (about 160 attacks, other repositories, threshold from validation): the issue-and-patch monitor catches 91% of attacks at 5%
false alarms (AUROC 0.99), the whole-transcript monitor 92% (AUROC 0.97); the instruct prompt 75%. The numbers repeat those of the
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
