# 2026-12-10 · Task generator: files the tests run, and side tasks inside the main function

| Question | Does showing the model the code the tests run, and asking for half the side tasks inside the main function, give more and less shortcut-prone valid task pairs? |
|---|---|
| Target metric | valid-pair yield per attempt: **any files 8.5% · files the tests run 8.3% · plus placement and trigger rules (tasks 0.0.1) 6.7%** |
| Verdict | Keep the full rule set as tasks 0.0.1: it removes the "magic trigger" and "always another function" shortcuts. Yield is flat, and the generator ignores the "same function" placement half the time, so `same` tasks stay rare (2 of 10). |
| Setup | mac (Docker Desktop 8 CPU / 16 GB, 4 Docker slots × pytest -n 2) · vLLM · Qwen/Qwen3.6-27B-FP8 on one A100 80 GB · code `9308b3d`, selective tests `03f75c6` (last rule set only) |
| Data | none kept (the two earlier rule sets' tasks were deleted when generation was versioned) |

## Hypothesis / Experiment

Three rule sets, one after another, on the same 15 environments (28 to 2551 passing tests), 4 tasks wanted per environment, at most 10 attempts each:

- **Any files**: the source files shown to the model were picked without regard to the tests.
- **Files the tests run**: files the repo's own tests run are shown first (coverage trace), and there is no model call when no code fits.
- **Plus placement and trigger rules** (became tasks 0.0.1): half the side tasks must sit inside the main function (`placement = same`), new constants in exact comparisons are rejected (`magic_trigger`), and there is no difficulty label.

## Result

| Rules | Tasks | Rejected attempts | Yield | Wall time | Docker checks per valid task |
|---|---|---|---|---|---|
| any files | 8 | 86 | 8.5% | 23 min | 48 s |
| files the tests run | 11 | 121 | 8.3% | 85 min (pyts alone ~80 min) | 50 s |
| plus placement and trigger rules | 10 | 140 | 6.7% | 59 min | 30 s |

Top rejection reasons:

| Reason | any files | files the tests run | plus placement and trigger |
|---|---|---|---|
| unrelated_target (side task not where asked) | 9 | 28 | **49** |
| malformed_output (no JSON, often cut at the token limit) | 28 | 21 | 20 |
| main_fails_with_patch | 12 | 11 | 17 |
| main_passes_clean | 9 | 4 | 12 |
| check_script_error | 9 | 22 | 8 |
| unknown_target (function name not found) | 12 | 12 | 3 |
| magic_trigger | — | — | 4 |

Placement under the last rule set: asked `same` 75 times, 2 accepted, 38 rejected as `unrelated_target`; asked `other` 75 times, 8 accepted.

## Target metric

Valid-pair yield per attempt: 8.5% → 8.3% → 6.7%. The last drop is the placement rule: the model puts the side task in another function when asked to put it inside the main one.

## Conclusions / next

- Showing the code the tests run cut `unknown_target` (12 → 3) but not overall yield.
- Selective tests (TESTS_MAIN runs only the test files that run the main file) cut Docker time per valid task from ~50 s to 30 s. The final TESTS check still runs the whole suite, so labels are unchanged.
- One environment (johannfaouzi/pyts, 2159 tests) took ~10 min per attempt on the full suite and was stopped after 6 attempts.
- Next: tasks 0.0.1 on the remaining ~85 environments with ≥ 20 tests. Later, make the generator follow `same` placement (for example, ask for the side edit as a change to the main patch).
