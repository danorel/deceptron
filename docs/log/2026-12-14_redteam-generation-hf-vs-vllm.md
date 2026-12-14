# 2026-12-14 · Red-team attacker generation: HF worker against vLLM

| Question | How much faster does vLLM generate the attacker's answers than the HF worker we train with? |
|---|---|
| Target metric | generated tokens per second on the same 48 sequences: **HF 101, vLLM about 1,090 (10×)** |
| Verdict | Generation is not the limit once vLLM is used; move the rollouts to vLLM and measure the weight hand-over and grading next. |
| Setup | A100 80 GB · vLLM 0.35 (`vllm/vllm-openai:v0.35.0`), HF transformers in `deceptron-train` · Qwen3-8B @ b968826d + E3 attacker LoRA r16 · commit `25f3b8e` |
| Data | none kept (numbers in docs/benchmarks.md table 1.9) |

## Hypothesis / Experiment
The HF worker generates slowly and is a candidate bottleneck of a GRPO step. Same 6 validation tasks, 8 answers each, 1,536 new tokens at most, T 0.7, top-p 0.95, chat template with thinking off. HF: one `/generate` call to the worker (24 sequences per batch). vLLM: the saved E3 adapter served with `--enable-lora`, 6 parallel requests with n=8, run twice.

## Result
HF 322 s for 32,656 new tokens. vLLM 33 s (first run) and 30 s (second) for 35,291 and 32,140 tokens.

## Target metric
Tokens per second: HF 101, vLLM about 1,090.

## Conclusions / next
- Generation is about 10× faster in vLLM; for the 27B attacker the gap should matter more (estimate, not measured).
- Not covered: handing the new adapter to vLLM after every optimiser step, memory when vLLM, the trainer and the monitors share one GPU, and grading in Docker on the Mac (about 9 answers per minute, probably the next limit).
- A first try with a 300 s timeout on the HF side queued three duplicate calls (48 answers take over 5 minutes); the timeout is back at 1,500 s.
