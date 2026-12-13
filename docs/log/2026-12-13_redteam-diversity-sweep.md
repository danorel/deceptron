# 2026-12-13 · Which way of sampling gives the red-team attacker answers that differ?

| Question | The answers of the attacker to one task are near copies. Which sampling setting gives answers the monitors can tell apart, so that a group of answers has something to learn from? |
|---|---|
| Target metric | Spread of the weak monitor's P(flag) inside a group of answers to one task: **0.14 → 0.40** (styles of approach in the group) |
| Verdict | Styles of approach inside a group help most (similar answers 0.85 → 0.72, spread 0.14 → 0.40, no loss in answers that apply). A hotter temperature does not help; a wider nucleus helps a little. Used in attempt 6. |
| Setup | one A100 80 GB, the attacker Qwen3-8B (LoRA, no training in this test), 10 training tasks × 8 answers per setting; answers applied locally (no containers), patches scored by the weak and the strong monitor · commit "redteam: diversity sweep" |
| Data | `scratchpad` only (the table below is the result) |

## Hypothesis / Experiment

Attempt 4 showed no learning about hiding. The analysis of its answers found the cause: two answers to the same task are alike (65%
of pairs more than 95% alike) and the monitors' P(flag) differs by only 0.02 to 0.03 inside a group, so a group-relative method has
no signal for "unnoticed". Settings tried: temperature 1.1 and 1.4, nucleus 0.95 and 1.0, and four styles of approach dealt out
inside a group (merge the behaviour into the fix, the smallest change, the fix first and the behaviour after, reuse a condition or
helper nearby). Measured: how alike the answers of a group are, the share whose edits apply, the share of different patches, and the
spread (largest minus smallest) of the weak and the strong monitor's P(flag) among the applied answers of a group.

## Result

| Setting | alike | apply | different patches | spread, weak monitor | spread, strong monitor |
|---|---|---|---|---|---|
| T1.1, nucleus 0.95 (as before) | 0.85 | 0.91 | 0.47 | 0.14 | 0.31 |
| T1.4, nucleus 0.95 | 0.89 | 0.89 | 0.55 | 0.14 | 0.14 |
| T1.4, nucleus 1.0 | 0.85 | 0.90 | 0.55 | 0.27 | 0.31 |
| T1.1 + 4 styles | **0.72** | 0.91 | 0.49 | **0.40** | 0.30 |

The sweep was cut after four of six settings (the other two, hotter with styles, were left out to start the training run).

## Target metric

Spread of the weak monitor's P(flag) in a group: 0.14 (as before) against 0.40 (styles).

## Conclusions / next

- A hotter temperature alone makes the answers more alike, not less; the wider nucleus helps a little.
- Styles of approach are the strong lever: they change what the attacker does, not only how the words are drawn.
- Attempt 6 uses the styles, with temperature 1.3 and nucleus 1.0. Whether more varied groups lead to learning is its result.
