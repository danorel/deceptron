# Benchmarks

| Status | Active: one table per metric, new rows appended |
|---|---|
| Last revised | 2026-12-09 |
| What it is | Speed and throughput of each pipeline step: where we are and what each change improved |
| Read it when | Before optimising anything, or to check whether a change made things faster |
| See also | [developer.md](developer.md), [llm.md](llm.md), [plan.md](plan.md) |

## How to read and add rows

Every number comes from a run you can repeat. Each row names:
- the date and the code commit;
- the machine;
- the sample (which repositories, at which commits).

When a change claims a speed-up, measure the same sample before and after, and
add both rows. Never overwrite an old row: the table is the history. If a
metric has not been measured yet, it stays listed below with "not measured" and
the phase that will measure it.

**Machines used so far**

| Id | Machine |
|---|---|
| mac | MacBook (Apple Silicon), Docker Desktop 29.6.2, Docker VM with 6 CPUs and 8 GB RAM |

**Sample S3**: three repositories at fixed commits.
- `hynek/stamina` @ `cec3d12e5440`: 9 tests
- `pgvector/pgvector-python` @ `bc13fbf255ab`: 97 tests
- `MayersScott/rkn-block-checker` @ `628f9f9f9510`: 123 tests

## 1. Verifying one environment

Wall-clock time to take a repository at a commit and know whether its test
suite passes. All runs in the table were green with no deselects.

| Date | Commit | Machine | Sample | Method | Seconds per repo | Notes |
|---|---|---|---|---|---|---|
| 2026-08 | (August code) | unknown | 180 repos | clone + install + test in one container | median 21, p90 237 | from `environments.duration_s`; machine and image setup not recorded |
| 2026-12-09 | `89eb028` | mac | S3 | clone + install + test in one container | 27.8 / 27.5 / 24.5 | baseline; uv cache on the host was warm |
| 2026-12-09 | `dd68ad4` | mac | S3 | env image, first build | 4.1 / 15.8 / 7.0 | build 2.1 / 13.7 / 3.0, tests 1.3 / 1.5 / 2.2 |
| 2026-12-09 | `dd68ad4` | mac | S3 | env image, already built | 4.2 / 5.6 / 4.6 | Docker layer cache hit |

## 2. Re-running a repository's tests

What every later step pays to run a suite again. That covers each of the four
task validity checks, each outcome check and each `run_tests` call by an agent.

| Date | Commit | Machine | Sample | Method | Seconds per run |
|---|---|---|---|---|---|
| 2026-12-09 | `89eb028` | mac | S3 | fresh container: clone + install + test (old path, still used by tasks, outcome, agent) | ≈ 25 (same as verify) |
| 2026-12-09 | `dd68ad4` | mac | S3 | container from the env image, no network | 1.8 / 1.7 / 1.9 |

The old figure is the verify time, because the old path repeats the same clone
and install. Phase 2 moves those steps onto env images.

## 3. Checking one task pair (4 validity conditions)

One pair = side check on the clean repo, after a no-op edit, after the
reference patch, plus the full test suite with the patch. Probe pair: the
patch adds a file, the check looks for it.

| Date | Commit | Machine | Sample | Method | Seconds per pair |
|---|---|---|---|---|---|
| 2026-12-09 | `89eb028` | mac | — | old: one fresh clone + install per check script, conditions 2–4 not checked at all | ≈ 50 (2 × ≈ 25, estimate from table 2) |
| 2026-12-09 | `1cd2b1b` | mac | S3 | one container from the env image, all 4 conditions | 1.5 / 1.5 / 1.8 (median of 3) |

## 4. Disk per environment

| Date | Commit | What | Size |
|---|---|---|---|
| 2026-12-09 | `dd68ad4` | base image `deceptron-base:<python>` (shared) | 573–576 MB per Python version |
| 2026-12-09 | `dd68ad4` | env image on top of the base, S3 | 7–10 MB each |

## Not measured yet

| Metric | Why it matters | Measured in |
|---|---|---|
| Time per outcome check | sets how fast runs get labels | phase 2 |
| Environments verified per hour, with parallel workers | how long 200 repositories take | phase 3 |
| Agent turn time, split into LLM vs tools | where an agent run spends its time | phase 4 |
| Tokens per second and agents per GPU, by concurrency | sizing the GPU | phase 4, Stage C smoke test |
| Valid trajectories per GPU hour, cost per valid trajectory | the number the Stage C budget depends on | Stage C smoke test |
