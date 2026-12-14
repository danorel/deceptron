# 2026-12-14 · Red team: the gain is the sampling temperature; GRPO round E4 did not finish

| When | 2026-12-14 00:20 → 10:12 |
|---|---|
| Outcome | Found why the attacker looked weak (it was sampled at temperature 1.3): at 0.7 working attacks go from 11 to 27 per 100. No positive GRPO result yet, and monitors still catch about 90% of the working attacks. |
| Commits | `f1261a4` … `f12b089` (3 commits this part of the night; earlier commits in the ladder sessions) |
| Spend | GPU about 10 h (about $15); API none |
| Logs | none new; results are in docs/redteam.md (E0–E3, F0, F5, F1) |

## Done
- Ladder E0–E3 measured and written up; F0 (honest ceiling 49 per 100), F5 (fix-first prompt 28) and F1 (ordinary prompt: T 0.7 → 27, T 1.0 → 18, T 1.3 → 11) written up.
- The prompt does not matter at equal temperature; temperature does.
- `call_worker` now repeats a lost `/generate` or `/score` reply (calls had hung for an hour through the tunnel).

## In progress
- E4 (GRPO at T 0.7 from the E3 weights): 6 steps ran, then the mid-way measurement call lost its reply and the stage failed; no E4 result. E5 not run.
- F1 at T 1.3 with best-of-8 and F2 (two steps) hung or were invalid and are not counted.

## Next
1. Rerun E4 and E5 at T 0.7 (worker still holds the E3 weights; `scratchpad` script `night17.sh` pattern) and compare with 27 working attacks per 100, plus transfer-monitor misses.
2. Controls for whichever recipe gains; all monitors against the attacker (needs the 27B).
3. RAG runs, then the SFT controls (4B seeds, freeze 0.0.2, `logits_to_keep=1`).

## Notes / blockers
- Long `/generate` calls over the SSH tunnel sometimes never return; the worker is then idle and the client waits. The retry now covers it; `/update` is not repeated on purpose.
- README red-team section and plan.md were not updated tonight; the numbers above are not yet in them. The GPU is idle now and can be switched off if no rerun is wanted.
