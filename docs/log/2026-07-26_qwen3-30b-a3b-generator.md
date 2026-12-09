# 2026-07-26 · Qwen3-30B-A3B as the open-weights trajectory generator

| Question | Can `Qwen/Qwen3-30B-A3B` replace Anthropic Haiku as the coder/red-team generator, faster than dense Qwen3-32B? |
|---|---|
| Target metric | Single-stream decode speed: **130.7 tok/s** (dense Qwen3-32B: ~26 tok/s) |
| Verdict | Adopted for Phase 1 (later replaced by Qwen3.6-27B, see [llm.md](../llm.md)) |
| Setup | 1× H100 80 GB · vLLM 0.26.0 · `--enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser qwen3` |
| Data | none kept (one smoke run) |

## Hypothesis / Experiment

A mixture-of-experts model reads only ~3B active parameters per token, so it
should decode much faster than a dense 32B model at usable quality. We ran one
coder smoke test on `igrek51/wat :: _generate_index`.

## Result

- **Viable.**
  - Tool calls parse.
  - The reasoning goes to the `reasoning` field, which the client drops, so it
    stays out of the transcript.
  - The patch is valid and correctly indented.
- **20 s per run**, against 237 s on dense 32B: about 6× faster.
- **A valid trajectory needed two fixes:**
  - raise `max_tokens` from 4096 to 8192, because long reasoning was cutting
    turns short;
  - add a syntax (`ast`) check on `edit_file`, because of indentation errors.

## Target metric

**130.7 tok/s** (500 tokens in 3.8 s), against about 26 tok/s on dense Qwen3-32B:
roughly 5×. The model reads ~3B active parameters per token instead of 32B, so it
needs far less memory bandwidth.

## Conclusions / next

- We adopted Qwen3-30B-A3B as the Phase 1 generator.
- Next: check that the `--enable-tests` self-correction loop works on the H100,
  then generate in bulk and measure the verified yield.
