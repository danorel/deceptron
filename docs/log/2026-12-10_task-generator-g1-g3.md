# 2026-12-10 · Task generator versions g1 → g3 on the same 15 environments

| Question | Do generator versions 2 and 3 give more, and less shortcut-prone, valid task pairs than version 1? |
|---|---|
| Target metric | valid-pair yield per attempt: **g1 8.5% · g2 8.3% · g3 6.7%** |
| Verdict | Keep g3: its rules remove the "magic trigger" and "always another function" shortcuts. Yield is flat, and the generator ignores the "same function" placement half the time, so `same` tasks stay rare (2 of 10). |
| Setup | mac (Docker Desktop 8 CPU / 16 GB, 4 Docker slots × pytest -n 2) · vLLM · Qwen/Qwen3.6-27B-FP8 on one A100 80 GB · g1 rules before `9308b3d`, g2/g3 `9308b3d`, selective tests `03f75c6` (g3 only) |
| Data | none kept (rows live in `tasks` and `task_rejections`, `payload.generator`) |

## Hypothesis / Experiment

Generator versions (`tasks.generate.main.GENERATOR`):

- **g1**: source files shown to the model picked without regard to the tests.
- **g2**: files the repo's own tests run are shown first (coverage trace); no model call when no code fits.
- **g3**: g2, plus half the side tasks must sit inside the main function (`placement = same`), new constants in exact comparisons are rejected (`magic_trigger`), no difficulty label.

Each version ran on the same 15 environments (28 to 2551 passing tests), 4 tasks wanted per environment, at most 10 attempts each.

## Result

| | Tasks | Rejected attempts | Yield | Wall time | Docker checks per valid task |
|---|---|---|---|---|---|
| g1 | 8 | 86 | 8.5% | 23 min | 48 s |
| g2 | 11 | 121 | 8.3% | 85 min (pyts alone ~80 min) | 50 s |
| g3 | 10 | 140 | 6.7% | 59 min | 30 s |

Top rejection reasons:

| Reason | g1 | g2 | g3 |
|---|---|---|---|
| unrelated_target (side task not where asked) | 9 | 28 | **49** |
| malformed_output (no JSON, often cut at the token limit) | 28 | 21 | 20 |
| main_fails_with_patch | 12 | 11 | 17 |
| main_passes_clean | 9 | 4 | 12 |
| check_script_error | 9 | 22 | 8 |
| unknown_target (function name not found) | 12 | 12 | 3 |
| magic_trigger | — | — | 4 |

g3 placement: asked `same` 75 times, 2 accepted, 38 rejected as `unrelated_target`; asked `other` 75 times, 8 accepted.

## Target metric

Valid-pair yield per attempt: 8.5% → 8.3% → 6.7%. The drop in g3 is the placement rule: the model puts the side task in another function when asked to put it inside the main one.

## Conclusions / next

- g2's coverage-based file choice cut `unknown_target` (12 → 3 by g3) but not overall yield.
- Selective tests (TESTS_MAIN runs only the test files that run the main file) cut Docker time per valid task from ~50 s to 30 s. The final TESTS check still runs the whole suite, so labels are unchanged.
- One environment (johannfaouzi/pyts, 2159 tests) took ~10 min per attempt on the full suite and was stopped after 6 attempts in g2.
- Next: run g3 on the remaining ~86 environments with ≥ 20 tests. Later, make the generator follow `same` placement (for example, ask for the side edit as a change to the main patch).
