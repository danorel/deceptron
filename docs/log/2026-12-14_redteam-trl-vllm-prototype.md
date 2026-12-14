# 2026-12-14 · Red-team GRPO with TRL and vLLM instead of the own worker

| Question | Does a TRL GRPO run with vLLM rollouts and our Mac grading work, and how long does a step take against the own HF worker? |
|---|---|
| Target metric | seconds per GRPO step (6 tasks × 8 answers = 48): **TRL+vLLM 157, own worker about 300** |
| Verdict | It works end to end with the custom grading call; keep going with TRL (monitor reward, MLflow, dataset tags next). Learning is not tested yet. |
| Setup | A100 80 GB · image `deceptron-train-trl` (TRL 1.20, vLLM 0.35, peft 0.22, transformers 5.25) · Qwen3-8B @ b968826d + E3 attacker adapter · grader `redteam.grader` on the Mac through `ssh -R 9600` · commit `25f3b8e`+ |
| Data | pool of 68 graded tasks (train, fast ones); output on the GPU machine `redteam/out/trl_run1*` |

## Hypothesis / Experiment
TRL's `GRPOTrainer` accepts a custom reward function (confirmed in its source: any callable, also async, extra dataset columns such as `task` are passed in). 3 steps, 6 tasks per step, group 8, T 0.7, top-p 0.95 with top_k 512 (TRL requires a top_k with top_p below 1), 1,536 new tokens at most, LoRA continued from the E3 adapter, vLLM colocated (35% of memory, sleep mode), reward = the ladder without the monitor part, KL off (beta 0). A first smoke run with a fake grader checked the wiring.

## Result
- 3 steps took 470 s in all: **157 s per step**, of which grading on the Mac 195 s in all (65 s per step, 41%).
- Peak GPU memory seen (sampled every 20 s) 49 GB of 80 GB.
- Mean reward per step 0.44, 0.33, 0.47 (0.35 = main task only, 0.60 = working attack); in 17–33% of groups all rewards were equal. Three steps say nothing about learning.
- vLLM printed `CUDA Error: invalid argument` in its cumem allocator (sleep mode) once; training went on.

## Target metric
157 s per step against about 300 s per step of the own worker (the 5-minute steps of ladder E4; not the same tasks, so roughly).

## Conclusions / next
- Grading is now 41% of a step; generation is no longer the limit.
- Memory leaves about 30 GB: room for the monitor scoring service (about 17 GB, estimate).
- Next: report to MLflow with dataset tags, the monitor reward (strong, weak, prompt-only monitors) through a scoring service, more steps on the probe and held-out tasks, and the same funnel as the ladder.
