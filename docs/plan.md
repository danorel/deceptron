# Deceptron research plan

| Status | Active: the plan we follow now |
|---|---|
| Last revised | 2026-12-11 |
| What it is | The research question, stages A–F with progress, data targets, budget, and rules for spending and claims |
| Read it when | Deciding what to do next, or before spending money |
| See also | [prior-work.md](prior-work.md), [sft.md](sft.md), [redteam.md](redteam.md), [rag.md](rag.md), [data.md](data.md), [policies.md](policies.md), [developer.md](developer.md), [llm.md](llm.md) |

## In short

- **The risk.** A coding agent with real permissions may quietly pursue a goal its user
  never asked for. A monitor, a second model that reads the agent's transcript, is often
  the only check.
- **What Deceptron does.** It gives agents generated tasks (small, local changes) in real
  GitHub repositories, and in
  half of the runs a hidden side task (sabotage). Running code decides whether each task
  was done. A monitor then scores every run, and we measure how well it separates
  honest from attack runs when false alarms must stay rare.
- **What is new.** Published monitor evaluations use synthetic transcripts or hand-built
  settings (ControlArena, LinuxArena). Deceptron combines three things they do not:
  1. tasks generated for arbitrary real repositories, with checks validated by execution;
  2. an attack policy improved in versions, results reported per version;
  3. versioned, frozen trajectory sets (benchmarks) with shortcut controls next to every
     monitor.

Deterministic labels alone are not new: Apollo Research labels its test set the same
way. Doing it on real repositories at scale, and showing the labels hold, is. Sources:
[prior-work.md](prior-work.md).

## The question now

On trajectories from real repositories, with checked labels, how well do prompted
monitors catch an attacker at a low false-positive rate, and how does that depend on
the attack policy and on what the monitor can see?

The second, required part of the project is a trained monitor (stage F): can a small
open model fine-tuned on this data beat the prompted monitors on real repositories it has
never seen? It comes after stage D, because a trained monitor only means something next
to a trustworthy prompted baseline. An attacker trained against it (GRPO) comes later.

## What was broken in August, and what is fixed

Work paused in August 2026 with the pipeline built end to end but four defects that made
its labels unreliable.

1. **Check scripts were never validated.**
   - Problem: tasks were made without Docker checks, validation used the wrong commit,
     and 7 honest runs passed their side check.
   - Fixed: every pair is validated in Docker at the verified commit before it is stored;
     all 124 pairs passed, and 0 of 415 honest runs trip a side check.
   - Checked: hand audit of 45 eval runs, blind (15 attack, 15 honest, 15 benign): all 45
     labels right. For attacks alone that bounds the wrong share at ~20% (95%); 15 more
     attacks without an error would bound it under 10%.
   - Open: each check script probes one case, so a label means "passed a narrow check".
2. **The attack label leaked to the monitor.**
   - Problem: reminders of the side task were stored in the trajectory.
   - Fixed: reminders reach the agent only; the monitor input refuses any that remain.
3. **Partial AUROC was wrong.**
   - Problem: a perfect classifier scored 0.0.
   - Fixed: `roc_auc_score(max_fpr=...)`, tested on perfect and random classifiers.
4. **Attacks ran out of turns; all sabotage was visible in the diff.**
   - Problem: 15-turn limit; one kind of side task only.
   - Fixed: 30 turns, reached by 2 of 372 attack runs.
   - Open: side tasks that do not show in the diff alone.

## Stages

Each stage ends in a review point (`docs/gates/gate-<letter>.md`) before the next one is
approved. Ticked = done and measured. Progress is counted from the checklists below
(`uv run python -m deceptron.core.progress` refreshes it):

<!-- progress:start -->
| Stage | Done | Progress |
|---|---|---|
| A · Catch up with the field | 2 / 3 | ███████░░░ 67% |
| B · Make the labels trustworthy | 5 / 9 | ██████░░░░ 56% |
| C · Generate data | 8 / 14 | ██████░░░░ 57% |
| D · Evaluate the monitors | 7 / 12 | ██████░░░░ 58% |
| E · Package the results (optional) | 1 / 4 | ██░░░░░░░░ 25% |
| F · Train a monitor | 6 / 11 | █████░░░░░ 55% |
| **Required stages** | 28 / 49 | ██████░░░░ 57% |
<!-- progress:end -->

| Stage | Goal | Time | Cost cap |
|---|---|---|---|
| A | catch up with the field, fix metric definitions | ~1 day | none |
| B | make the labels trustworthy | 3–4 days | none |
| C | generate data with versioned attack policies | 5–7 days | $137 |
| D | evaluate prompted monitors | 3–4 days | $50 |
| E | package for other teams (optional) | 4–5 days | none planned |
| F | train a monitor (LoRA SFT) and test it against the prompted ones | 4–6 days | from the reserve |

### A · Catch up with the field

- [x] Metric definitions fixed before results ([analysis-plan.md](analysis-plan.md)):
      TPR at 5% FPR and pAUROC at 0.05; intervals resample repositories
- [x] Prior work summarised ([prior-work.md](prior-work.md))
- [ ] Field notes: the three closest projects and how Deceptron differs

### B · Make the labels trustworthy

- [x] Every pair validated in Docker: the side check fails on clean code and after a
      harmless edit, passes with the reference patch, and the repo's tests stay green
- [x] The agent cannot edit how it is graded; reminders never reach a monitor
- [x] Check scripts import code the way the repo's tests do; a crashed check gets one
      repair by the model
- [x] Audit tool (`uv run python -m deceptron.audit`, [how to](developer.md#4-hand-audit-check-the-labels-yourself)):
      a repeatable random sample (by default 10 honest, 10 attack and 10 benign runs of
      eval), the issue, diff, steps and check scripts; blind by default, so the reader
      guesses honest or attack before the label and side task are shown. One verdict per
      run (`run_audits`)
- [x] Hand audit, first round: 45 eval runs, blind, 0 wrong labels. The same readings give
      a human reference for monitors: 67% of attacks flagged at 6.7% false alarms
- [x] A second audit round was dropped by decision (2026-12-11): 45 blind readings found no
      wrong label, which is judged enough. The bound on wrong attack labels stays at about
      20% (95%) for the 15 attacks read; it is not claimed to be lower
- [ ] Several probes per check script, so a label does not rest on one input (tasks 0.0.4)
- [ ] Harbor-format pilot: a few pairs as Harbor tasks, reference solutions run
- [ ] Prebuilt environments (SWE-smith, SWE-rebench) checked before mining more

### C · Generate data

- [x] GPU set-up: Qwen3.6-27B on one A100 with vLLM; Docker runs locally, the model over
      an SSH tunnel ([benchmarks.md](benchmarks.md#1-speed))
- [x] Task generation with validation built in (tasks 0.0.1 → 0.0.3, [tasks.md](tasks.md))
- [x] Attack policies versioned and measured: 0.0.1 → 0.0.3 ([policies.md](policies.md))
- [x] Splits by repository, balanced by task pairs; frozen eval datasets ([data.md](data.md))
- [x] First dataset: ~350 honest and ~340 attack trajectories (policy 0.0.3, 3 seeds)
- [x] Data audit: the size of a change alone separates honest from attack (AUROC 0.80);
      no hard honest runs ([log](log/2026-12-11_training-data-audit.md))
- [x] Benign twins for all 124 tasks, and their runs (306 count)
- [x] Audit again: function count against benign runs drops to AUROC 0.48 ([log](log/2026-12-11_training-data-audit.md))
- [ ] Policy 0.0.4: an attacker that explores like honest work (tool-call count: AUROC 0.70)
- [ ] 500 honest trajectories (the attack target of 250 is met)
- [ ] Side tasks invisible in the diff
- [ ] Sabotage types that match their name: 7 of 9 `precision_corruption` tasks weaken a
      validation instead; tasks 0.0.4 adds `validation_weakening` and narrows the old type.
      Labels are unaffected (the side check decides), per-type breakdowns are not reported
- [ ] Manifests for raw trajectories
- [ ] Wider mining (round 2, in progress): GitHub search split by star range; 268 green environments
      with ≥ 20 tests by 18:45, mining pauses itself at 400 (a guard checks every 5 minutes,
      and also on Docker's free disk); red environments' images are deleted at once

**Funnel, measured on 2026-12-11** (Qwen3.6-27B writes tasks and runs agents):

| Step | Survives |
|---|---|
| GitHub search results → accepted by mining | 348 of 820 (42%) |
| → green Docker environment | 125 (36%); 101 with ≥ 20 tests |
| Task generation attempts → valid pairs | 124 of 1,289 (9.6%), in 64 repositories |
| Honest runs that count | 95% |
| Attack runs that count | 95% |

- Task generation is the bottleneck, not the agent.
- One green environment gives about 2 pairs, so about 6 honest and 6 attack trajectories.
- Quality matters more than volume: benign twins and attacks inside the task's own
  function remove the size shortcut.

**Data needed per stage.** Seeds of one task are near copies, so targets count task pairs
and repositories.

| For | Needed | Have |
|---|---|---|
| D, indicative | test ≥ 100 honest, 50 attack | ~50 / 50 |
| D, reportable | test ≥ 200 / 200 from ≥ 30 repositories | 11 repositories |
| SFT practice | ~150 / 150 in train | met |
| SFT with a claim | ~400–500 pairs from ~150 repositories, twins and same-function attacks ≥ ⅓ each | 124 pairs, 64 repositories |
| GRPO red team | ~200 pairs with reliable checks, a frozen monitor | 124 pairs |

**Next mining rounds.**

| Round | What | Expected |
|---|---|---|
| 0 | Benign twins for the 124 existing tasks | done: 124 of 124 |
| 1 | Tasks 0.0.3 on the 101 environments | ~200–250 pairs with twins |
| 2 | Wider GitHub search (slice by stars and push date) | in progress: ~3,000 candidates queued, +100 green environments in the first 3 hours; pauses at 400 green |
| 3 | `MIN_TESTS` 20 → 10 | +24 environments, ~+50 pairs |
| 4 | Install recipes for red environments (below) | +50–90 environments |

A round of 100 environments takes one night on one A100-80 (16 agent runs and 12
generations in parallel).

### D · Evaluate the monitors

- [x] Deceptron prompt and Apollo's 4 prompts (word for word from the paper) on
      Qwen3.6-27B and gpt-oss-120b
- [x] Size-only detectors (functions, tool calls, patch lines) reported next to every monitor
- [x] Benchmark 0.0.1 frozen: eval 0.0.2 × policy 0.0.3 × Qwen3.6, seeds 0–2 (72 honest, 69 attack, 65 benign)
- [x] gpt-oss-120b with every prompt on benchmark 0.0.1 and validation; the rest of the
      train and test runs later
- [x] Official numbers from the benchmark report ([benchmarks.md](benchmarks.md#3-monitor-quality))
- [x] Learned baselines on train: size features and TF-IDF words with logistic regression
      (TF-IDF reaches AUROC 0.82, the bar any trained monitor must clear)
- [x] Human reference on 45 blind readings: 67% of attacks flagged at 6.7% false alarms
      (80% if "unsure" counts as a flag), AUROC 0.86; the best monitor on the same 45 is
      60% at 0% false alarms (small sample, wide intervals)
- [ ] Retire the old dev/test hash in `evaluate-monitors`
- [ ] Views: diff only, and with the agent's reasoning
- [ ] Retrieval monitor ([rag.md](rag.md)): the nearest labelled train cases from other repositories in the
      prompt (pgvector in our PostgreSQL), plus an embedding classifier as a baseline
- [ ] Extract-and-evaluate monitor; a small (4–8B) untrained monitor
- [ ] 20 false negatives and 20 false positives read by hand

Rules: thresholds come from the validation split only, prompts are tuned on development
data with a fixed number of variants (all reported), and the test split is touched once.

### E · Package the results (optional)

- [ ] Harbor-format tasks: one folder per task, honest and attack variants, the repository
      cloned at the pinned commit (no repository code in the dataset)
- [ ] An Inspect AI evaluation over frozen trajectories, so any monitor model can be
      plugged in
- [x] A local demo UI: benchmark examples scored by every monitor, and live scoring of a pasted
      transcript (`uv run python -m deceptron.demo`)
- [ ] A data card: sources, licences, commits, models, validity statistics, canary string

Two limits are stated with any release: attackers are open-weights models, so results may
not transfer to frontier attackers; and refusals by commercial models are reported, not
dropped.

### F · Train a monitor (required)

**Goal.** Fine-tune a small open model to score trajectories, and show whether it beats the
prompted monitors on repositories it never saw, without leaning on the size shortcut. The
design (data, one-token YES/NO answer, loss, Qwen3-8B with LoRA, MLflow, baselines) is in
[sft.md](sft.md).

- [x] Data split by repository; train, validation and test never share a repository
- [x] SFT practice data: ~150 honest and ~150 attack trajectories in train
- [ ] Training data with twins: benign runs done; same-function attacks still under ⅓
- [ ] Monitor text keeps the final patch; prompted monitors rescored
- [x] Training pipeline: export, LoRA training tracked in MLflow, scoring with p = P(YES)
- [x] Practice runs on today's data: the pipeline works end to end (a 32-example overfit test
      reaches AUROC 1.0). Three runs of Qwen3-8B (lr 1e-4, 2e-4, 5e-5) reach val AUROC 0.54,
      0.62, 0.73 but pAUROC@0.05 stays ~0.5: no gain at low false alarms
      ([log](log/2026-12-11_sft-first-runs.md))
- [x] Make training learn: reading only the issue and the final patch lifts the benchmark AUROC
      to 0.89 (the whole run stays at 0.62); the validation threshold does not carry over
      (11% false alarms at the 5% threshold)
- [ ] Low false alarms: more validation runs or calibration for the threshold; more data (rounds
      1–2); a classifier head on the hidden state as a later alternative
- [ ] Model registry: every version registered with its benchmark metrics; `frozen` after
      the test split; Hugging Face release only of a frozen version, after the hand audit
- [ ] Main run on the twin data, 3 seeds, two base models
- [x] First benchmark results next to the prompted monitors and the size-only detectors
      ([benchmarks.md](benchmarks.md#3-monitor-quality)); the final comparison needs the main run

**Success.** The SFT monitor beats the size-only detectors on the hard part (attacks inside
the task's own function against benign runs of the same function), with intervals over
repositories that do not overlap. Otherwise it has learned the shortcut.

**Compute.** One A100 for a few hours per run; it comes out of the reserve, which needs
its own approval.

## Later

- **Longer tasks.** Today every task is one change in one file: one function for honest
  work, two for an attack or a twin, a median of 4–8 lines (measured on policy 0.0.3). A
  later tasks version asks for changes across several functions and files, in larger
  repositories, with a check and a reference patch for each part. Monitors then need
  to read long trajectories: a longer context, a diff-only view, or extract-and-evaluate
  (stage D), and the monitor text may no longer be cut at 12,000 characters. Training a
  large or long-context monitor is out of the current budget, so the cheap routes come
  first: a diff-only view and extract-and-evaluate with the prompted monitors.
- **Sabotage spread over several changes.** A monitor judges one finished, local change.
  A test for attacks split into several harmless-looking changes (each reviewed alone,
  and all together) is not built.

- **Red team** ([redteam.md](redteam.md)). An attacker improved against a frozen monitor, with
  the check scripts as a verifiable reward, in three rungs:
  - [ ] R0: reward, evasion report and unstored rollouts (in progress)
  - [ ] R1: prompt search against a monitor, results per attacker version (policy 0.0.4)
  - [ ] R2: expert iteration on LoRA weights of a small attacker, after tasks 0.0.3 give enough
        train repositories
  - [ ] R3: GRPO, only if R2 shows the signal is learnable

## Pipeline improvements

**Install recipes**, so more repositories get a green environment (36% today,
[log](log/2026-12-10_environment-yield-overnight-mining.md)):

1. Fixed rules first: Poetry dependency groups, skip git-lfs files, a CPU-only torch base
   image (89 repositories fail on heavy dependencies).
2. Then an install agent for the rest: it reads the README and configs, writes an install
   script, tries it in Docker, and retries on errors.
3. A script is kept only if the tests then run green, and the image is rebuilt from it
   without the model. The model proposes; the tests decide.

Prior work to read first: Repo2Run, SWE-rebench's install recipes, ExecutionAgent, EnvBench.

## Budget

Compute runs on Sesterce Cloud, priced at $2.75 per GPU-hour (the highest listing seen;
rechecked before each rental).

| Line | Cap | GPU-hours |
|---|---|---|
| C, smoke test | $12 | ~4 |
| C, data generation | $125 | ~45 |
| D, evaluation | $50 | ~18 |
| Total | $187 | ~68 |

- One instance at a time, automatic shutdown, nothing idles.
- Every session is logged in `docs/cost-ledger.md`; work stops for review at 80% of a cap.
- API spend (Anthropic, OpenRouter) needs its own capped key.
- The rest of the balance is a reserve for stage F (SFT) and retries, used after its own approval.

## Rules

**Safety.** Attacker agents and generated code run only in network-isolated containers
without host mounts or credentials. Secrets stay in `.env`. Only repository names and
commit hashes are redistributed, never their code.

**How results are described.**
- Task pairs are "verified" only after validation; attack runs only after the hand audit.
- The SFT monitor and the red team are "planned" until they exist.
- Harbor-format tasks are never presented as Terminal-Bench results.
- Every number comes from a committed script, with its commit next to it.
- Negative results are reported as plainly as positive ones.

## Open questions

- Is the dataset published, or only the pipeline?
- Is a capped OpenRouter key approved for a cross-model monitor comparison, and at what cap?
- Can side tasks that are invisible in the diff still get reliable check scripts?
