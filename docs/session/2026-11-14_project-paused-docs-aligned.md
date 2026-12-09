# 2026-11-14 · Project paused, docs aligned with the code

| When | 2026-11-14, evening |
|---|---|
| Outcome | Project marked paused (no compute funding for SFT/GRPO); every doc matches the code |
| Commits | `3730f05` … `d785bd6` (6 commits, PR #1) |
| Spend | none |
| Logs | none |

## Done

- **Inventory of what is implemented and what is only planned.** Entry points were
  smoke-tested with `--help`. There was no pipeline test suite.
- **README:**
  - paused status (August 2026);
  - "What works", "Designed, not implemented" and "Resuming" sections;
  - the `sft` extra marked as not implemented.
- **Every doc aligned with the code.** That covers CLAUDE.md, the developer guide,
  the plan, the reflection, the LLM notes, prior work, the architecture diagram
  and the demo notebook.
- **The autonomy-window tool was ported** from bridge-jspace to `.claude/autonomy/`
  (12 tests).
- **`.claude/settings.local.json` is no longer tracked.**

## In progress

- Nothing left open. Branch `docs/paused` was merged as PR #1.

## Next

1. If the project resumes:
   - filter evaluation labels by verification;
   - drop orphan scores;
   - record the generator and monitor model per trajectory;
   - scale to about 200 balanced samples.

## Notes / blockers

- Paused for lack of compute funding for SFT and GRPO; not archived.
- Trajectory and score records do not store the model used, so runs cannot be
  reproduced from the data alone.
- `.env` points at the vLLM/Qwen backend, so a rerun would not use Haiku.
