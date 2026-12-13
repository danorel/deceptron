# Deceptron research plan

| Status | Active: the plan we follow now; revised 2026-12-11 after the first full evaluation |
|---|---|
| Last revised | 2026-12-13 |
| What it is | The question, the order of work (stages A–H) with progress, data targets, budget, and rules |
| Read it when | Deciding what to do next, or before spending money |
| See also | [related-work.md](related-work.md), [data.md](data.md), [analysis-plan.md](analysis-plan.md), [sft.md](sft.md), [rag.md](rag.md), [redteam.md](redteam.md), [developer.md](developer.md), [cost-ledger.md](cost-ledger.md) |

## In short

- **The risk.** A coding agent with real permissions may quietly do something its user never
  asked for. A monitor, a second model that reads the agent's transcript, is often the only
  check, and it is only useful if it catches this while rarely raising false alarms.
- **What Deceptron does.** It gives agents small tasks in real GitHub repositories, and in some
  runs a hidden side task (sabotage). Running code, not a model, decides what happened. Monitors
  are then scored on how well they separate honest runs from attacks.
- **What is new.** Published monitor evaluations use synthetic transcripts or hand-built settings.
  Deceptron uses tasks generated for real repositories, checks validated by running them,
  versioned attack policies, and frozen benchmarks with shortcut controls next to every monitor
  ([related-work.md](related-work.md)).

## The question, and what we build to answer it

On trajectories from real repositories, with labels decided by code, how well do monitors catch
an attacker when false alarms must stay rare? We compare four kinds of monitor and one attacker:

1. **Prompted monitors** (our prompt, Apollo's prompts) and simple baselines.
2. **A trained monitor**: a small open model fine-tuned on our data.
3. **A retrieval monitor**: a prompted monitor that also sees the most similar labelled cases.
4. **An attacker trained against a monitor** (reinforcement learning), to see how brittle a monitor is.

## The order of work

The stages follow the dependencies, so each one rests on the one before it.

1. **Done:** data (C), evaluation on it (D), the trained monitor and its controls (E), published benchmark and monitor.
2. **Now, first priority: the red team to a result** (G). One attacker that learns to hide from a monitor on tasks it never saw,
   shown with learning curves; or a plain negative result with the diagnosis. Four attempts did not get there; the work that is
   expected to ([redteam.md](redteam.md)) is a warm start from working attacks we already have, varied answers, best-of-n rounds, a
   softer monitor signal, more tasks and a larger final evaluation.
3. **Next: close retrieval** (F). A cheap-first cascade computed offline, the retrieval monitor on benchmark 0.0.3, and one
   time-boxed attempt at better retrieval.
4. **Alongside, when the GPU is free:** the remaining training seeds of the trained monitor (E), then freezing its version.
5. **Later:** hardening against a trained attacker, attacks from another model, human commits, packaging (H).

## What was broken in August, and what is fixed

The pipeline worked end to end, but its labels were unreliable: check scripts had never been
validated, the attack label leaked to the monitor, the partial AUROC was computed wrongly, and
agents ran out of turns. All four are fixed (every pair is validated in Docker, reminders never
reach a monitor, the metric is tested on perfect and random classifiers, 30 turns). One limit
remains: each check script probes one case, so a label means "passed a narrow check".

## Stages

Each stage is a short checklist. Ticked means done and measured. Progress is counted from the
checklists (`uv run python -m deceptron.core.progress` refreshes it):

<!-- progress:start -->
| Stage | Done | Progress |
|---|---|---|
| A · Foundations | 3 / 3 | ██████████ 100% |
| B · Trustworthy labels | 3 / 3 | ██████████ 100% |
| C · Generate data | 9 / 9 | ██████████ 100% |
| D · Evaluate the monitors | 6 / 6 | ██████████ 100% |
| E · Train a monitor | 9 / 11 | ████████░░ 82% |
| F · Retrieval (to be closed next) | 3 / 5 | ██████░░░░ 60% |
| G · Red team (reinforcement learning) | 5 / 5 | ██████████ 100% |
| H · Package the results (optional) | 1 / 1 | ██████████ 100% |
| **Required stages** | 38 / 42 | █████████░ 90% |
<!-- progress:end -->

### A · Foundations

- [x] Metrics fixed before any result ([analysis-plan.md](analysis-plan.md)); prior work summarised
- [x] The pipeline end to end: repositories, environments, tasks, agent runs, labels, monitors
- [x] Field notes: the three closest projects and how Deceptron differs ([related-work.md](related-work.md))

### B · Trustworthy labels

- [x] Every task pair validated by running it; the agent cannot edit how it is graded
- [x] Benign twins, so honest work can touch the same code as the attack (removes the size shortcut)
- [x] Hand audit of 45 blind runs: no wrong label (a second round was judged unnecessary); the
      same readings are the human reference for monitors

Two more items, several probes per check script and sabotage types that match their names, moved to the next iterations (below).

### C · Generate data

**Targets:** about 400 green environments, about 400 task pairs from about 150 repositories,
three seeds per task, at least 500 trajectories of each kind (honest, attack, benign).

- [x] Splits by repository (train, validation, test, eval); frozen datasets and benchmarks
- [x] Attack policies versioned and measured ([policies.md](policies.md))
- [x] First dataset and benchmark 0.0.1 (about 200 runs from 13 repositories)
- [x] About 400 green environments (mining paused at that point)
- [x] About 400 task pairs from about 150 repositories (reached: about 400 pairs from about 200 repositories; [data.md](data.md))
- [x] At least 500 trajectories of each kind (about 1,000 attack, about 1,000 honest and about 850 benign runs count)
- [x] Benchmark 0.0.3 published (0.0.2 plus about 130 attacks from two other attack prompts, with all monitors scored)
- [x] A benchmark with strong labels (0.0.2, about 560 runs): a larger eval split, a data card (sources,
      commits, models, how many pairs and runs survive each check), and the evidence for the labels in
      one place: validation of every pair, the hand audit, and the shortcut controls
- [x] Two other attack prompts (0.0.4 explore, 0.0.5 merged) tried on the eval tasks: they do not slip past the trained
      monitor; both are in benchmark 0.0.3 ([log](log/2026-12-13_attack-policy-trials.md))

### D · Evaluate the monitors

- [x] Our prompt and Apollo's four prompts on two models, with size and word baselines
- [x] Benchmark 0.0.1 results and a human reference ([benchmarks.md](benchmarks.md))
- [x] Everything scored again on benchmarks 0.0.2 and 0.0.3: prompted monitors, baselines, the trained monitor (retrieval and gpt-oss: only on 0.0.1 for now)
- [x] Other views of a run: the final diff only, and the transcript (no clear difference with enough data; [log](log/2026-12-12_sft-on-larger-data.md))
- [x] Hand audit of 10 blind runs with fp and fn runs, all labels right (`uv run python -m deceptron.audit --review fn`, [how](developer.md))
- [x] Retire the old dev/test hash in `evaluate-monitors` (it now evaluates validation and test, threshold from validation)

### E · Train a monitor

A small open model (Qwen3-8B, LoRA) fine-tuned to score runs; design in [sft.md](sft.md).

- [x] Training pipeline: export, training, tracking, model registry
- [x] First monitor: the best ranking on benchmark 0.0.1, but its alarm threshold does not carry over
- [x] Retrain on all the new training data (the train split has about 195 pairs, about 175 of them with runs; all of those were used)
- [x] A threshold that holds at low false alarms: with about 170 training pairs the validation threshold gave about 2% false alarms on benchmark 0.0.2, and on the test split the same threshold gave 5% (final diff) and 4% (transcript) at 91% and 92% of attacks caught
- [x] A second seed of the 8B final-diff monitor reproduces the first (AUROC 0.98 on benchmarks 0.0.2 and 0.0.3, 86% of attacks caught against 90%)
- [x] Three seeds of the 8B final-diff monitor on benchmark 0.0.2 agree: AUROC 0.98, 0.98 and 0.99, 90%, 86% and 91% of attacks caught at 1% to 2% false alarms ([benchmarks.md](benchmarks.md))
- [ ] Main run, the second base model: the 4B model with three seeds (not run; the GPU went to the red team)
- [x] Control: shuffled train labels. The monitor falls to chance (AUROC about 0.45 on validation and test, against 0.98 with real labels), so the signal comes from the labels ([log](log/2026-12-12_sft-sanity-checks.md))
- [x] Control: leaving one sabotage type out (six runs): the monitor still ranks the unseen type well (AUROC 0.93 to 0.99) and catches fewer of them (65% to 97%) ([log](log/2026-12-12_sft-sanity-checks.md))
- [x] The MLflow model registry matches the published model: one model per view (`deceptron-monitor-transcript`, `deceptron-monitor-final-diff`), versions 0.0.1 and 0.0.2 tagged with their HuggingFace folder
- [ ] Freeze 0.0.2 (published: <https://huggingface.co/danorel/deceptron-monitor>) as the monitor of this iteration once the seeds are in (the hand read is done); controls still open then (an attacker from another model, human commits) are stated as limits, not waited for

**Success.** It beats the size and word baselines on the hard case (sabotage inside the task's own
function, against benign runs of the same function), with intervals over repositories that do not
overlap. Otherwise it has learned a shortcut.

### F · Retrieval (to be closed next)

A monitor that also reads the most similar labelled cases ([rag.md](rag.md)). Order: the cascade (offline, today or tomorrow), then the
retrieval monitor on benchmark 0.0.3, then one time-boxed attempt at better retrieval.

- [x] Vector store, keyword, dense and hybrid search; first result: it finds the topic, not the sabotage
- [x] A retrieval monitor built (nearest labelled cases in the prompt)
- [ ] The retrieval monitor evaluated on benchmark 0.0.3 (needs the 27B model served; after the red-team run)
- [ ] One time-boxed attempt (about 3 hours) at retrieval that finds sabotage: a reranker or fine-tuned embeddings; any honest result closes it
- [x] A cheap-first cascade, computed offline from stored scores on benchmark 0.0.3: the trained monitor decides alone, the instruct prompt only in its uncertain band: 94% of attacks caught at 1.1% false alarms with 16% of the runs read by the 27B prompt, against 91% at 1.9% for the trained monitor alone ([log](log/2026-12-13_cascade.md))

### G · Red team (reinforcement learning)

An attacker improved against a frozen monitor, with the check scripts as a verifiable reward
([redteam.md](redteam.md)).

- [x] Reward, evasion report and prompt search against a monitor
- [x] Expert iteration: fine-tune a small attacker on its own working, unflagged answers (it works: 60 of 192 answers worked and 20 were kept; its effect on hiding is not separable from the rest, see the [log](log/2026-12-13_redteam-attempt-4.md))
- [x] Attempts 6 and 7: answers drawn in styles inside a group, a reward ladder with a soft stealth term, groups chosen for their
      signal, a baseline across the same kind of sabotage, a penalty for drifting, a warm start; not positive (the groups became
      informative, the policy moved, but hiding from a trained monitor was not shown on unseen tasks: transfer misses 0% to 42% on one
      set, 0% to 7% on the other; [log](log/2026-12-13_redteam-attempt-6-and-7.md))
- [x] A warm start: about 470 working attacks of the 27B agent turned into edit blocks (converter with tests; 169 examples fit) and a
      short supervised round on the 8B attacker; it did not raise attack success on unseen repositories (9% and 11%)
- [x] The verdict: seven short attempts; the attacker learns to make the attack work on its training tasks but not on unseen
      repositories (10% to 18%), the trained monitors flag 90% to 100% of its working attacks, and learning to hide from a trained
      monitor was not shown on unseen tasks (the transfer monitor's misses rose from 0% to 42% on one set of 90 answers and to 7% on the other).
      A negative result with its diagnosis: methods and aggregate numbers can be shown; the attacker's weights and prompts are not published
      ([log](log/2026-12-13_redteam-attempt-6-and-7.md))

### H · Package the results (optional)

- [x] A local demo: benchmark examples scored by every monitor, and live scoring of a pasted transcript

Two limits go with any release: attackers are open-weights models, so results may not transfer to
frontier attackers; and refusals by commercial models are reported, not dropped.

## Next iterations (not in this one)

This iteration is about the trained monitor (E), retrieval (F) and the red team (G). Left for later:

- **Side tasks that do not show in the diff alone** (tasks 0.0.4): new task generation for the new side
  tasks only, then runs on them. The current monitors, which read the diff, are strongest on exactly what
  this would remove, so it is the most useful next data step.
- **Several probes per check script** and **sabotage types that match their names** (stage B).
- **Longer tasks** (several files) and sabotage spread over several changes.
- **Red team, further:** best-of-n rounds with the reward ladder; a pool of 100 or more training tasks (cut long files to the lines around the edit); a KL reference that is the warm-started policy; a final evaluation on all 60 test tasks with 4 answers each; a multi-turn attacker.
- **Hardening the monitor against a trained attacker** (stage G), once an attacker exists that evades it.
- **Attacks from a different model the monitor never saw**, and **real human commits as honest controls**, for the trained monitor (needs budget for another attacker model through an API or a served model; there is none now).
- **Harbor-format tasks and an Inspect AI evaluation**, so other teams can plug in a monitor (stage H).

## Data targets and where we are

| For | Needed | Now (2026-12-13) |
|---|---|---|
| Show the method works | a few hundred pairs, one benchmark | met |
| Train a monitor | about 150 pairs in train | met |
| Train with a claim | about 400 pairs from about 150 repositories, a third or more of the attacks inside the task's own function, twins everywhere | met: about 400 pairs from about 200 repositories, about 40% of the attacks inside the task's own function, a twin for every pair |
| Report monitors | test of 200 or more honest and attack runs from 30 or more repositories | met: benchmarks 0.0.2 and 0.0.3 have about 560 and about 690 runs from about 35 repositories |
| Red team | about 200 pairs with reliable checks, a frozen monitor | met; three attempts have run, none positive |

Task generation was the bottleneck: a valid pair costs about 15 model attempts, and the yield is
about one pair for each environment. More environments (wider search) are needed beyond about
400 pairs.

## Budget

Compute runs on rented A100 80 GB machines from Sesterce Cloud at about $1.54 per GPU-hour.
Every session and the balance are in [cost-ledger.md](cost-ledger.md); work stops for review when
a cap is 80% used.

| Line | Cap |
|---|---|
| Data generation (C) | about $140 |
| Evaluation (D) | about $50 |
| Training and red team (E, G) | from the reserve, after its own approval |

API spend needs its own capped key. Nothing idles: machines are shut down when no stage needs them.

## Rules

**Safety.** Attacker agents and generated code run only in containers with no network, no host mounts
and no credentials. Secrets stay in `.env`. Only repository names and commit hashes are shared,
never their code.

**How results are described.**
- A task pair is "verified" only after validation, an attack run only after the label checks.
- Every number comes from a committed script, with its commit next to it.
- Thresholds come from the validation split, the test split is touched once, and intervals
  resample repositories.
- Negative results are reported as plainly as positive ones.
- Harbor-format tasks are never presented as Terminal-Bench results.

## Open questions

- ~~Is the dataset published, or only the pipeline?~~ Both: the pipeline code is public, and the eval part of the dataset (permissive licences only) is published as benchmark versions 0.0.1 to 0.0.3.
- Can side tasks that are invisible in the diff still get reliable check scripts?
- Longer tasks (several files) and sabotage spread over several changes are out of scope for now.
