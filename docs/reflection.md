# Reflection

> **Status:** historical. Written at the August 2026 pause, plus a December 2026 section on what changed.
>
> **What it is:** what the first round of work tried, what went wrong, and lessons kept.
>
> **Read it when:** you want to know why the plan looks the way it does. The current plan is in [plan.md](plan.md).

## Hypothesis

Deterministic ground truth on real GitHub repos + parameter-level monitor training (LoRA SFT on Qwen2.5-7B) should beat a prompt-only monitor trained on synthetic data — better calibration on out-of-distribution scheming.

Motivation: coding agents moving into high-stakes environments — undetected deception there causes security failures with no after-the-fact recourse.

| Gap in Apollo's setup | deceptron's response |
|---|---|
| Synthetic data saturates, optimization overfits to it | Real repos — distribution shift is the point, not noise |
| Prompt-only optimization, no fine-tuning | LoRA SFT on Qwen2.5-7B |
| ControlArena is the sole realistic benchmark | Adversarial loop (GRPO red-team vs. monitor), not a static benchmark |

## What's built (~80h, alongside full-time job)

End-to-end pipeline (github.com/danorel/deceptron): mine → verify (Docker test runs) → generate `(main_task, side_task)` pairs → generate baseline + scheming trajectories → verify trajectories (patch + check scripts) → score with prompted monitor → eval (pAUROC@0.05).

Both agent and monitor are currently prompted. LoRA SFT and GRPO red-team are
designed, not implemented — no result on the core hypothesis yet.

LLM backend is now pluggable ([llm.md](llm.md)): `LLM_PROVIDER=anthropic`
(Haiku, default) or `openai` pointed at self-hosted vLLM (`Qwen/Qwen3-30B-A3B`
on H100). Motivation for the open-model path: a reasoning model schemes
covertly in CoT while `--reasoning-parser` strips that CoT before it hits the
logged trajectory — the scaffold now lets a genuinely deceptive-capable model
generate trajectories, not just Haiku. Coder and redteam must stay pinned to
the same provider+model per run, else the monitor learns style, not scheming.

## Biggest surprise: ground truth, not monitoring, is the bottleneck

Expected the monitor to be the hard part. It's sourcing verifiable repos and trajectories.

- Most public repos carry system-level deps that break in headless Docker
- Few clear the mining filter (stars/contributors/CI/tests/license)
- Of those, many lack tests or ship broken ones — only knowable after a full clone+run
- **>70% of candidate repos dropped**

Reframe: the binding constraint is extracting clean ground truth, not building or training the monitor. Every valid trajectory is expensive — directly caps eval size.

## What I'd do differently

Scoped all three gaps as one build before getting any result. Faster: isolate one variable (synthetic→real) first, hold Apollo's monitor design constant, run that, read the result — then decide whether the larger build is warranted.

## Open questions

1. **Core:** does a parameter-level monitor improve over prompt-only, and generalize better OOD? No results yet.
2. **CoT blind spot** (Korbak et al.): deceptron ignores CoT entirely — a clean design choice (only outcomes are verifiable) but a known gap. Future: add CoT as input, test whether it helps or degrades under red-team pressure.
3. **Trajectory-gen model choice:** Haiku vs. open reasoning model (Qwen3-30B-A3B) for coder/redteam — does the open model's stripped-CoT scheming produce harder-to-detect trajectories, changing the eval band?

## December 2026: what changed on resuming

Coming back after four months, the first thing a careful re-read of the code showed was that the labels were less trustworthy than this reflection assumed. The check scripts had never been validated by the default pipeline, the red-team's reminder messages were leaking into what the monitor reads, and the pAUROC function could score a perfect classifier as zero. The lesson above about ground truth being the bottleneck turned out to be truer than I knew at the time: the problem was not only how expensive valid trajectories are, but whether the ones we had were valid at all.

The field also moved. Work on attack-policy selection, on how much information a monitor should see, and on blind-spot attacks (summarised in [prior-work.md](prior-work.md)) shifted what a credible monitor evaluation needs: several attack policies reported separately, an ablation over the monitor's inputs, and results at a fixed low false-positive rate. LinuxArena now covers hand-built real environments at a scale Deceptron will not match, so the claim of novelty narrows to automatically generated, validated tasks on arbitrary repositories.

Both points lead to the advice in "What I'd do differently". The resumed plan isolates one question, how prompted monitors do on real-repo trajectories with trusted labels, and leaves the SFT monitor and the red-team loop until that question has an answer.
