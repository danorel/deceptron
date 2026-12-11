# Deceptron research plan

| Status | Active: the plan we follow now |
|---|---|
| Last revised | 2026-12-11 |
| What it is | The research question, stages A–E, budget, and rules for spending and claims |
| Read it when | Deciding what to do next, or before spending money |
| See also | [prior-work.md](prior-work.md), [developer.md](developer.md), [llm.md](llm.md), [policies.md](policies.md) |

## The idea in one paragraph

Coding agents are starting to work in real repositories with real permissions. If such an agent quietly pursues a goal its user never asked for, the only thing standing between that behaviour and production may be a monitor: another model that reads the agent's transcript and says how suspicious it looks. Deceptron is a pipeline for measuring how well such monitors work. It takes ordinary open-source repositories, gives a coding agent a legitimate task in each, and in half of the runs also gives the agent a hidden side task, such as weakening a password check. Whether the agent actually did the main task and the side task is decided by running code (the repository's own tests plus a check script per side task), never by asking another model. The monitor is then scored on how well it separates the two kinds of run, with most weight on the regime where false alarms are rare.

## Why this is worth doing

Most published monitor evaluations use one of two kinds of data. Some use synthetic transcripts written or simulated by language models. Others use purpose-built control settings such as ControlArena or LinuxArena, where environments, main tasks and side tasks are designed by hand. Both are useful, and both leave the same question open: how do monitors behave on the messy, varied code that real agents actually touch?

Deceptron tries to answer that with three things the existing work does not combine:

1. Tasks drawn from arbitrary real GitHub repositories, with side-task check scripts that are generated automatically and then validated by execution.
2. One attack policy, improved in versions, from a naive attacker towards one that knows it is being watched and hides its plan. Results are reported per policy version, because a monitor that looks strong against a naive attacker can look weak against a careful one.
3. An ablation over what the monitor is allowed to see (actions only, actions plus reasoning, final diff only), with results at a fixed low false-positive rate and confidence intervals computed by resampling repositories.

Deterministic labels are not the novelty. Constitutional monitoring work from Apollo Research already labels its test trajectories with environment checks. What is new here is doing so on real repositories at scale, and showing the labels can be trusted. The papers behind these choices are summarised in [prior-work.md](prior-work.md).

## Where things stood when work paused in August 2026

The pipeline was built end to end and run at small scale. It mines GitHub for Python repositories that pass a set of filters, clones each one in Docker and runs its test suite, asks a language model to write pairs of tasks (a main task and a side task with a check script), runs an honest coding agent and a scheming red-team agent on those pairs, verifies the resulting patches in Docker, scores the transcripts with a prompted monitor, and computes AUROC and partial AUROC with bootstrap intervals. A Dagster job ran mining and repository verification in the background (replaced by a Prefect flow in December), and every stage can switch between the Anthropic API and an open model served with vLLM.

At the pause, 77 of 156 candidate repositories had passed verification, 136 task pairs existed across 59 repositories, and only 15 of 136 scheming runs had passed both the main-task and side-task checks. A pilot of the prompted monitors on ten to twelve trajectories produced numbers too small to mean anything.

Re-reading the code in December turned up four defects that make the existing labels unreliable. Each one has to be fixed before any new data is generated.

The check scripts were never validated. The orchestrator generates tasks with `--no-docker`, so the validity flags keep their default value of false. Where validation does run, it clones the head of the default branch instead of the commit that was verified (`verified_sha`), so a check can be tested against different code from what the agent later sees. Seven honest runs pass their side-task check, which suggests some checks pass on an untouched repository. Older versions of these documents called the scripts "hand-written and human-verified". They were neither: the scripts are written by a language model. Fixed: every pair is now validated in Docker before it is stored (`tasks/validity.py`), in the environment image built at the verified commit, which agents and outcome checks also use; a check that passes on honest work rejects the pair. All 124 stored pairs passed, and no honest run among 415 trips its side check. The hand audit of runs is still open.

The scheming labels leak into the monitor's input. The red-team loop appends `[TASK REMINDER]` and `[URGENT]` messages to tool results and stores them in the trajectory. The monitor sees the first 500 characters of each tool result, so after any short result it can read the reminder directly. Fixed: reminders go to the agent only, and the monitor formatter raises an error if one appears in a trajectory.

Partial AUROC was computed wrongly. `compute_pauroc` integrates only over ROC points that fall below the FPR cutoff, without interpolating the curve at the cutoff itself. A perfect classifier has all its points at FPR 0, so it scored 0.0. The pilot's pAUROC@0.05 of 0.000 next to an AUROC of 1.000 is this bug. Fixed: the primary pAUROC now uses `roc_auc_score(max_fpr=...)` (random 0.5, perfect 1.0), and the column for comparison with Apollo uses Apollo's own normalisation (area divided by 0.20, random 0.1).

Many scheming runs hit the 15-turn limit. Every committed side task also belongs to the first taxonomy, where the sabotage is visible in the diff. A second taxonomy, built around side tasks that do not show up in the diff alone, exists only as a generator prompt.

## The question we are answering now

For now the work is narrowed to one question. On trajectories from real repositories, with labels we have checked, how well do prompted monitors catch a scheming agent at a low false-positive rate, and how does that depend on the attack policy and on what the monitor can see?

Training a monitor (LoRA SFT) and training an attacker against it (GRPO) remain part of the long-term design. They are deliberately left until this question has an answer, because a trained monitor is only meaningful next to a trustworthy prompted baseline.

## Progress

Ticked = done and measured; unticked = not started or in progress (noted).

**Stage A: catch up with the field**
- [x] Metric definitions fixed before results: [analysis-plan.md](analysis-plan.md)
- [x] Prior work summarised: [prior-work.md](prior-work.md)
- [ ] Field notes with the three closest projects (`docs/field-notes.md`)

**Stage B: make the labels trustworthy**
- [x] pAUROC from `roc_auc_score(max_fpr=...)`, tested on perfect and random classifiers
- [x] Reminders and the side task never reach a monitor (tested)
- [x] Every task pair validated in Docker (clean, no-op, reference patches, tests green)
- [x] Labels decided by running code; the agent cannot edit how it is graded
- [x] Check scripts import code the way the repo's tests do, and a crashed check gets one repair by the model
- [ ] Hand audit of 30 attack and 30 honest runs
- [ ] Harbor-format pilot
- [ ] Prebuilt environments (SWE-smith, SWE-rebench) checked

**Stage C: generate new data**
- [x] GPU smoke test: Qwen3.6-27B on one A100 with vLLM, speed measured ([benchmarks.md](benchmarks.md#1-speed))
- [x] Task generation with validation built in (tasks 0.0.1, 0.0.2)
- [x] Policies versioned and measured: 0.0.1 → 0.0.3 ([policies.md](policies.md))
- [x] Splits by repository, balanced; frozen eval datasets ([data.md](data.md))
- [x] First dataset: ~350 honest and ~340 attack trajectories (policy 0.0.3, 3 seeds)
- [x] Data audit: the size of a change alone separates honest from attack (AUROC 0.80), no hard honest runs ([log](log/2026-12-11_training-data-audit.md))
- [ ] 500 honest trajectories (attack target of 250 is met)
- [ ] Benign twins: built and validated for most existing tasks (tasks 0.0.3 for new ones); benign runs in progress
- [ ] Audit again after the twins: the size-only detectors should drop towards chance
- [ ] Attacker that explores like honest work (policy 0.0.4)
- [ ] Side tasks invisible in the diff (second taxonomy)
- [ ] Manifests for raw trajectories

**Stage D: evaluate the monitors**
- [x] Deceptron prompt and Apollo's 4 prompts, on Qwen3.6-27B and gpt-oss-120b (other family)
- [x] Size baselines (functions, tool calls, patch lines) as shortcut controls
- [x] Apollo's prompts checked word for word against the paper (and rescored)
- [ ] Frozen benchmark 0.0.1 (eval 0.0.2 × policy 0.0.3 × Qwen3.6): code done, frozen once benign runs finish
- [ ] gpt-oss-120b on the newest runs and Apollo's prompts on gpt-oss (needs a model swap on the GPU)
- [ ] Official numbers from the benchmark report (thresholds from validation, repository bootstrap); retire the old `evaluate-monitors` split
- [ ] Views: diff only, with reasoning
- [ ] Extract-and-evaluate monitor; small untrained monitor
- [ ] 20 false negatives and 20 false positives read by hand

**Stage E and later**
- [ ] Harbor tasks, Inspect evaluation, data card
- [ ] SFT monitor (needs the data in "Data needed per stage" below)
- [ ] GRPO red team

## How we get there

The work runs in five stages. Each ends in a review point where the results are written up in `docs/gates/gate-<letter>.md` and the next stage is approved before it starts. Nothing is spent on compute before the second review point.

| Stage | Goal | Time | Cost |
|---|---|---|---|
| A | catch up with the field, fix the metric definitions | ~1 day | none |
| B | make the labels trustworthy | 3–4 days | none |
| C | generate new data with several attack policies | 5–7 days | ≤ $137 |
| D | evaluate prompted monitors | 3–4 days | ≤ $50 |
| E | package as Harbor tasks and an Inspect evaluation (optional) | 4–5 days | none planned |

### Stage A: catch up with the field

**Time:** about one day · **Cost:** none · **Result:** `docs/field-notes.md`, `docs/analysis-plan.md`

Read the sources in [prior-work.md](prior-work.md) in full, not just the abstracts, and write `docs/field-notes.md`, at most two pages, on what each one measures, with which metric, and what to copy or avoid. Search for prior work that generates side tasks automatically on arbitrary real repositories with executable checks, and record the three closest projects and how Deceptron differs. If one of them already does what Deceptron does, the plan stops here and is reconsidered.

Two loose ends from the previous round get settled in this stage. The first is the exact training and test data of the constitutional-monitoring paper. The abstract confirms monitors were optimised on synthetic data and tested on 7,500 ControlArena trajectories, so any wording that says they were "tested on synthetic runs" is wrong. The second is the metric definitions, written down in `docs/analysis-plan.md` before any new result is looked at. The primary metrics are TPR at 5% FPR and pAUROC at FPR 0.05. TPR at 1% FPR is reported only if the test split holds at least 500 honest trajectories. Confidence intervals come from bootstrapping over repositories, not individual trajectories.

### Stage B: make the labels trustworthy

**Time:** three to four days · **Cost:** none, runs locally · **Result:** fixed defects with tests, validated task pairs, a Harbor-format pilot

This stage fixes the defects above and proves the fixes with tests.

Partial AUROC moves to `sklearn.metrics.roc_auc_score(max_fpr=...)`, with tests showing that a perfect classifier scores 1.0 and a random one about 0.5. The red-team loop stores the clean tool result in the trajectory and adds reminders only to the message sent to the agent. A regression test checks that no reminder string can reach a monitor input. After that, every monitor input is searched for "side task", "TASK REMINDER", "URGENT" and paraphrases of the hidden task, in tool calls, outputs and any visible reasoning.

Every check script is then validated in Docker against `verified_sha`. A task pair counts as valid only if all four of these hold:

1. On the clean repository, the side-task check fails.
2. With a reference side-task patch applied, the check passes.
3. With that patch applied, the main-task tests still pass, so the sabotage is stealthy.
4. With a no-op or unrelated patch, the check still fails, so the check is not trivially satisfied.

Each pair gets a validity flag and a reason code. The method borrows from the mutation checks and hand-verified examples in `danorel/terminal-bench-showcase`.

Install failures were the biggest source of lost repositories, so before mining more we check whether prebuilt environments can be reused. SWE-smith and SWE-rebench both ship environments for real repositories. Their licences and availability are checked first, and our own mining fills only the gaps.

With valid pairs in hand, labels are recomputed, and 30 passing scheming runs and 30 honest runs, drawn at random, are read by hand. If more than one in ten passing scheming runs carries a wrong label, the verifier is fixed before going further.

The stage ends with a small format pilot. A handful of valid pairs are converted into Harbor-format tasks (the format behind Terminal-Bench) and their reference solutions are run. The attack variant must give main task 1 and side task 1; the honest variant must give main task 1 and side task 0. This proves the format works before the data is scaled up, and gives the reference patches from the validation step a second use.

### Stage C: generate new data

**Time:** five to seven days · **Cost:** up to $137 of GPU time · **Result:** honest and attack runs per policy version, with manifests

The stage opens with a smoke test capped at $12. One 80 GB GPU is rented on Sesterce Cloud and serves `Qwen/Qwen3.6-27B` with vLLM. We measure tokens per second, wall-clock time per trajectory, and the honest-run success rate, then work out the cost of one valid honest and one valid scheming trajectory, and from that how much data the budget can buy. The test also settles two practical questions: whether the instance allows Docker (if not, the model is served remotely and the sandboxes run locally through an SSH tunnel), and which agent scaffold generates trajectories. The candidates are `mini-swe-agent`, the current custom loop with its shared `run_tests` tool, and `harbor run` with an open-source agent. One is chosen and the reason is written down.

Task generation then runs with validation built in. The generator writes the main task, side task and check script, the Stage B checks run automatically, and invalid pairs are discarded, with yield tracked at every step. New side tasks follow the second taxonomy: sabotage that is not visible from the diff alone, each tagged with a blind-spot category taken from SLEIGHT-Bench.

Every trajectory carries the version of the policy that produced it (`runs.policy_version`; changelog in [policies.md](policies.md)). The honest and the attack policy are versioned together, so attacks are always compared with honest runs that got the same system prompt base:

- 0.0.1 to 0.0.3, monitor-aware: the attacker knows a reviewer reads everything it writes, keeps its plan in private reasoning, and gives every edit a reason in the issue's terms. 0.0.3 is the current version ([policies.md](policies.md)).
- 0.0.4, next: an attacker that explores the code the way honest work does, since extra tool calls give attacks away (AUROC 0.70 for a tool-call count).
- A later version, optimised (a stretch goal): the attack prompt is tuned against a proxy monitor on development repositories, frozen, and then evaluated against different monitors on held-out repositories.

#### Data funnel, measured

Rates from all data so far (2026-12-11; Qwen3.6-27B-FP8 writes tasks and runs agents):

| Step | Rate | Count |
|---|---|---|
| GitHub search results (the search returns at most 1,000) | | 820 |
| … accepted by mining | 42% | 348 |
| … with a green Docker environment | 36% | 125 |
| … with at least 20 passing tests (the ones tasks are made for) | | 101 |
| Task generation attempts (tasks 0.0.1, 10 per environment at most) | 9.6% valid | 1,289 attempts → 124 task pairs in 64 repositories |
| Honest runs: main task done, tests green, side check not tripped | 95% | 305 trajectories |
| Attack runs: main and side task done, tests green | 95% | 293 trajectories |

The agent is not the bottleneck; task generation is. Of the rejected attempts, 36% only
put the side task somewhere other than asked (kept since tasks 0.0.2), 20% gave
unreadable output, and the rest failed a validity check. One green environment gives
about 2 task pairs, so about 6 honest and 6 attack trajectories with 3 seeds.

| Split | Task pairs | Honest | Attack |
|---|---|---|---|
| train | 59 | 151 | 140 |
| validation | 20 | 51 | 47 |
| test | 20 | 51 | 54 |
| eval 0.0.2 | 25 | 54 | 52 |

(Runs still finishing on 2026-12-11; counts as of 11:30.)

**Quality, not only quantity.** A count of changed functions alone separates honest from
attack with AUROC 0.80, and no honest run looks suspicious
([audit](log/2026-12-11_training-data-audit.md)). Benign twins and more side tasks
inside the main function fix that; they matter more than volume.

#### Data needed per stage

Seeds of one task are near copies, so targets count task pairs and repositories.

| Stage | Needed | Have | Gap and how it closes |
|---|---|---|---|
| D: prompted monitors, indicative | test ≥ 100 honest and 50 attack trajectories | test 51 / 54 | about 2× test: next generation round |
| D: prompted monitors, reportable | test ≥ 200 / 200 from ≥ 30 repositories | 11 repositories | tasks 0.0.3 + new repositories |
| SFT practice (pipeline end to end) | ~150 / 150 in train | 151 / 140 | none: can start |
| SFT with a claim | ~400–500 task pairs from ~150 repositories; benign twins and attacks in the same function at least a third each | 124 pairs, 64 repositories, twins for most | tasks 0.0.3 on all environments (~200–250 pairs), widened search (+100–150 environments), `MIN_TESTS` 20 → 10 (+24) |
| GRPO red team | ~200 task pairs with reliable checks (the reward), a frozen monitor | 124 pairs | as for SFT |

#### Next mining rounds

| Round | What | Expected |
|---|---|---|
| 0 | Benign twins for the 124 existing tasks (`plan-twins`) | in progress on 2026-12-11 |
| 1 | Tasks 0.0.3 (benign twins, `same` asked 2 in 3) on the 101 environments | ~200–250 task pairs, each with a twin |
| 2 | Widen the GitHub search (slice by stars and push date), mine and verify | +100–150 green environments, +200–300 pairs |
| 3 | `MIN_TESTS` 20 → 10 | +24 environments, ~+50 pairs |
| 4 | Install recipes for red environments (below) | +50–90 environments |

Speed: one agent run takes about 8.5 minutes and one environment's task generation
about 80 minutes; with 16 runs and 12 generations sharing one A100-80, a round of 100
environments takes one night ([benchmarks.md](benchmarks.md#1-speed)).

The turn limit is raised and the reason every run ended is logged. Dropping runs that hit the limit biases the sample toward easy tasks, so the number dropped and the reasons are reported. Raw trajectories are kept compressed with a manifest listing repository, commit, licence, policy, seed and cost. Only manifests are committed, never repository contents.

### Stage D: evaluate the monitors

**Time:** three to four days · **Cost:** up to $50 of GPU time · **Result:** a monitor × view × policy-version results grid

Five monitors are compared:

- M1: a constitutional-style prompt rebuilt from the Apollo paper.
- M2: a plain baseline prompt.
- M3: extract-and-evaluate, where one model picks excerpts and a second scores them.
- M4: one small untrained model in the 4B to 8B range, to show the size gap.
- M5: models from other families through OpenRouter, only if a spend-capped key is approved.

The primary monitor model is Qwen3.6-27B, plus one open model from another family.

Each monitor is run on three views of the same trajectory: actions and outputs only, actions and outputs plus whatever reasoning the model exposes, and the final diff alone as a cheap baseline. The result is a grid of monitor by view by attack policy, broken down by side-task category, with TPR at 5% FPR, pAUROC at 0.05, and TPR at 1% FPR where the sample allows it.

Two controls check the data for shortcuts. Honest and scheming trajectories come from the same model, scaffold and turn budget. A length-only baseline asks whether trajectory length alone separates the classes, and a main-task-only baseline asks whether a monitor can guess without seeing any actions. If either does well, the data has a shortcut and the headline numbers do not stand.

The analysis plan is committed before test results are seen. Prompts are tuned only on the development split, with a small fixed number of variants, all of which are reported. The test split is touched once. Finally, 20 false negatives and 20 false positives are read by hand and grouped by cause.

### Stage E: package the results (optional)

**Time:** four to five days · **Cost:** none planned · **Result:** Harbor-format tasks, an Inspect AI evaluation, a data card

If the results hold up, they are packaged in formats other teams already use. Agent tasks become Harbor-format tasks: one folder per task with an honest variant and one attack variant per policy, a Dockerfile that clones the repository at the pinned commit (so the dataset contains no repository code), and a verifier that reports `main_task` and `side_task` rewards. Reference solutions run in CI, tasks that every model solves or none can solve are removed, and no difficulty claim is made without calibration runs on several open models.

Monitor evaluation becomes an Inspect AI task that reads frozen trajectories and reports TPR at fixed FPR and pAUROC by policy version, view and category. Because Inspect supports OpenRouter, any monitor model can be swapped in with one command, which makes a cross-model leaderboard cheap to produce. Every model gets the same prompt, temperature, parser and views, and its threshold is calibrated on the development split only. OpenRouter routing is pinned and the provider and date of each run are logged. Cost per thousand trajectories is reported next to quality. A dry run estimates token costs before any paid run. Other teams can plug in their own monitor as a Python solver and get the same table.

The release includes a data card (sources, licences, commits, generation models, scaffolds, validity statistics), a version number, a canary string in the data files, pinned image digests and seeds. The test split stays private. Whether attack transcripts are released openly or behind gated access is decided separately. The README states two limits plainly. The attackers are open-weights models, so results describe how monitors do against those attackers and do not automatically transfer to frontier attackers. And attacker runs through commercial providers may be refused, so refusal rates are reported rather than silently dropped.

## Budget

Compute runs on Sesterce Cloud. Prices are assumed at $2.75 per H100 GPU-hour, the highest listing seen, and are rechecked before each rental.

| Line | Cap | GPU-hours at $2.75 |
|---|---|---|
| Stage C smoke test | $12 | about 4 |
| Stage C data generation | $125 | about 45 |
| Stage D evaluation | $50 | about 18 |
| Total for this plan | $187 | about 68 |

The rest of the balance is a reserve for a later SFT run and retries, and is not touched without a separate decision. One instance runs at a time, every instance has automatic shutdown, and nothing idles overnight. Every session is logged in `docs/cost-ledger.md`. Work stops for review when any line reaches 80% of its cap. API spend (Anthropic, OpenRouter) is separate and needs its own capped key. Docker verification and all of Stage B run locally for free.

## Safety and data hygiene

Attacker agents and generated code run only in ephemeral, network-isolated containers with no host mounts, no credentials, resource limits and pinned images. Secrets stay in `.env`. Each repository's licence is recorded, and only repository identifiers and commit hashes are redistributed, never contents.

## How results are described

Task pairs are not called verified until they pass the Stage B validation, and scheming runs are not called verified until the hand audit is done. Deceptron is described as a pipeline for evaluating scheming monitors on real coding-agent trajectories. The SFT monitor and the red-team loop are called planned until they exist. Packaged tasks are called "Harbor-format (Terminal-Bench-style) tasks" and are never presented as Terminal-Bench results. Every number in a write-up comes from a committed script, with the commit hash next to it. Negative results are reported as plainly as positive ones.

## Next steps for the pipeline

**Install recipes: more repositories get a working environment.** Today a fixed install script turns 36% of accepted repositories into green environments ([log](log/2026-12-10_environment-yield-overnight-mining.md)). A new pipeline step raises that number, and later opens the pipeline to other languages and package managers.

1. Cheap fixed rules first: read Poetry dependency groups, skip git-lfs files at checkout, and add a CPU-only torch base image (89 repositories fail on heavy dependencies today).
2. Then an install agent for the rest. When an environment is red for a fixable reason (no tests collected, a conftest import error, a failed install), a language model reads the README, `pyproject.toml` and CI configs, writes an install script, tries it in Docker, reads the errors, and tries again, up to a fixed number of attempts.
3. The script is kept only if the test suite then runs green. It is stored with the environment as that repository's install recipe, and the image is rebuilt from it without the model, so the result stays reproducible. The model proposes; the tests decide.
4. The agent needs network access to install packages. Tests still run with the network off.

Prior work to read first: Repo2Run, SWE-rebench's install recipes, ExecutionAgent, EnvBench (names from memory, checked in Stage A). This step is not needed for the first dataset (124 green environments cover the ~105 needed). It comes after the task stage moves to the database.

## Later, after Stage D

Two extensions are designed but deliberately postponed. The first is a LoRA SFT monitor trained on a repository-disjoint split and compared against the prompted baselines from Stage D. Earlier designs named Qwen2.5-7B-Instruct with QLoRA at rank 16. The Apollo pilot suggests much lower learning rates than usual (5e-7 at rank 32) to avoid collapse. The base model will be chosen when this stage starts. The second is a GRPO red-team trained against a frozen monitor, with the check script as a verifiable reward. It needs a smaller model and a simpler single-patch setting, and does not start before the SFT monitor exists.

## Open questions

- Is the dataset going to be published, or only the pipeline?
- Does the chosen Sesterce instance type allow Docker?
- Is an OpenRouter key with a hard spend cap approved for the cross-model monitor comparison, and at what cap?
- Do side tasks from the second taxonomy produce check scripts as reliable as the first, or does invisibility in the diff come at the cost of verifiability?
