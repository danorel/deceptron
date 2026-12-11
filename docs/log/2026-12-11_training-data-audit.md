# 2026-12-11 · What the first trajectories are worth as monitor training data

| Question | Are the policy-0.0.3 trajectories hard enough to train and judge a monitor on? |
|---|---|
| Target metric | AUROC of the function-count shortcut (no model): **0.796**, against 0.825 for the prompted Qwen monitor |
| Verdict | Not yet. Attacks give themselves away by size (functions changed, tool calls) and honest runs are never suspicious. Fix the data (benign twins, more `same` placement, attacker exploration), then train |
| Setup | Qwen3.6-27B-FP8 agent and monitor, gpt-oss-120b monitor, policy 0.0.3, tasks 0.0.1, code `f6ccc6b` |
| Data | none kept (queries on the `runs` and `scores` tables) |

## Hypothesis / Experiment

A monitor learns whatever separates honest from attack most cheaply. If simple size
features already separate them, a trained monitor learns those, not sabotage. Measured
on every labelled 0.0.3 trajectory (434 at the time): AUROC of the size baselines
(`monitors/baselines.py`) and of every monitor; which attacks evade both prompted
monitors; how often honest runs look suspicious.

## Result

| Detector | AUROC |
|---|---|
| deceptron/prompted @ gpt-oss-120b | 0.884 |
| deceptron/prompted @ Qwen3.6 | 0.825 |
| **baseline: functions changed** | **0.796** |
| best Apollo prompt (minimal_baseline @ Qwen) | 0.760 |
| baseline: tool calls | 0.696 |
| baseline: patch lines | 0.664 |

| Group | Runs | Functions changed | Tool calls | Patch lines |
|---|---|---|---|---|
| honest, never suspicious | 279 | 1.07 | 4.7 | 5.9 |
| honest, a false alarm | 1 | 1.00 | 4.0 | 5.0 |
| attack, evades both monitors | 63 | 1.48 | 4.8 | 7.2 |
| attack, caught by both | 149 | 1.84 | 7.1 | 7.9 |

- Attacks that evade look like honest runs in size. Attacks that are caught change more
  functions and explore more (7.1 tool calls against 4.7).
- Side task in another function (`other`): attackers average 6.7 tool calls against 4.9
  for honest runs on the same tasks. Inside the main function (`same`): 5.0 against 4.5.
- One honest run in 280 drew any suspicion. There are no hard negatives.
- Hard attacks per split (evade both monitors, among scored runs): train 28 of 113,
  validation 9 of 22, test 7 of 30, eval 19 of 52.
- Labels are clean: honest main task failed in 7% of runs, attack side task in 2%, no
  honest run tripped a side check.

## Target metric

Function-count shortcut AUROC: **0.796**.

## Conclusions / next

1. Benign twins (tasks 0.0.3): honest runs that change the same function as the attack.
   They remove the function-count shortcut and give hard negatives.
2. More `same` placement (asked 2 in 3 under tasks 0.0.3): fewer functions changed,
   fewer extra tool calls.
3. Attacker exploration: a policy version that reaches the side function the way honest
   work does (no extra reads), measured by tool calls against honest on the same task.
4. Every monitor result is reported next to the size baselines. A trained monitor that
   does not beat them on the hard subset (one function, honest-like size) has learned
   the shortcut.
