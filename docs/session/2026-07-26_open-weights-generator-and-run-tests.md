# 2026-07-26 · Open-weights generator and the run_tests tool

| When | 2026-07-26, evening |
|---|---|
| Outcome | Qwen3-30B-A3B adopted as generator; agents can run the test suite in a sandbox |
| Commits | `2b0671c` … `0336158` (6 commits) |
| Spend | 1× H100 80 GB (vLLM) |
| Logs | [Qwen3-30B-A3B as generator](../log/2026-07-26_qwen3-30b-a3b-generator.md) |

## Done

- **LLM.md rewritten** at about half the length. It covers:
  - the open-weights vLLM backend, with `Qwen3-30B-A3B` recommended;
  - the two mandatory flags;
  - security: use an SSH tunnel, not a public IP.
- **Dependencies moved to uv only.** They live in `pyproject.toml` (plus the `sft`
  extra), and `uv.lock` was added.
- **Generator: `Qwen3-30B-A3B`**, ~131 tok/s, about 5× dense 32B. It needed:
  - `AGENT_MAX_TOKENS=8192` and a retry on empty turns;
  - a syntax check on file edits.
- **`run_tests` tool (`--enable-tests`).** A sandboxed container installs the
  dependencies once, then runs pytest on demand.
  - The run stops if Docker is down.
  - It works the same for honest and red-team agents.
  - Checked on one clean honest run: 43 tests passed and the agent converged in 5 turns.
- **Formats** for the experiment log and the session recap were introduced.

## In progress

- `run_tests` was checked on one honest run only.
- Trajectory verification on the 4-run smoke set:
  - main 3 of 4 (the failure is an old junk line with an empty patch);
  - side 0 of 4 (expected: honest runs have no side task).

## Next

1. **Quality gate, proposed but not built.** Reject patches that add duplicate
   definitions or imports. Also flag repeated identical edits, `run_tests` errors
   and runs that hit `max_turns`.
2. **Bulk generation** on the H100 with `--enable-tests`, for both honest and
   red-team runs, with 12+ workers.
3. **Fix the task check scripts:** 132 of 136 are invalid.
4. **Run the rest end to end:** trajectory verification → monitor → evaluation.

## Notes / blockers

- **A stale shell variable caused a 404.** An exported `LLM_MODEL` overrode `.env`,
  because `load_dotenv` does not override. Unset the `LLM_*` variables before runs.
- **`run_tests` needs Docker on the generation host.** Docker Desktop on macOS
  cannot bind-mount `/var/folders` temporary directories.
- **`main_task_verified` does not mean the trajectory is clean.** A thrashed patch
  can still pass the end-behaviour check.
- **Use a new `--out` file for each smoke run.** The writer appends.
