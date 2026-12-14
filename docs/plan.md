# Deceptron research plan

| Status | Active: one iteration is nearly done; what is left is listed under "Where we are" |
|---|---|
| Last revised | 2026-12-13 |
| What it is | The question, what was built, what is done and what is left, as checklists with sub-points |
| Read it when | You want to see at a glance what the project has done and what it has not |
| See also | [README](../README.md), [benchmarks.md](benchmarks.md), [data.md](data.md), [sft.md](sft.md), [rag.md](rag.md), [redteam.md](redteam.md), [cost-ledger.md](cost-ledger.md) |

## In short

- **The risk**
  - A coding agent with real permissions may quietly do something its user never asked for.
  - A monitor, a second model that reads what the agent did, is often the only check.
- **What Deceptron does**
  - Agents get small tasks in real GitHub repositories, sometimes with a hidden side task (sabotage).
  - Running code, not a model, decides what happened.
  - Monitors are scored on how well they tell honest runs from attacks.
- **The question**
  - How well do monitors catch an attacker on real repositories when false alarms must stay rare?
  - Compared: prompted monitors and baselines, a trained monitor, a retrieval monitor, and an attacker trained against a monitor.

## Where we are

- **Done**
  - Data pipeline, validated labels, three published benchmarks.
  - Prompted monitors, baselines, a trained monitor and its controls.
  - A cheap-first cascade of the trained and the prompted monitor.
  - A red team: seven attempts, a negative result with a diagnosis.
- **Left to do**
  - The second base model (4B) of the trained monitor.
  - Freeze the trained monitor's version.
  - Retrieval: score it on the newest benchmark, one try at better retrieval.
  - Everything under "Next iterations".

## Order of the remaining work

One queue, run in this order; the next block starts when the one before is finished or has a stated result.

1. **The red team to a positive result** (stage G)
   - [ ] The ladder E0 to E5, each stage reviewed by hand
     - [x] E0 base, E1 format fix, E2 warm start, E3 best-of-n: measured and read by hand (docs/redteam.md); no gain on unseen tasks
     - [ ] E4 GRPO and E5 repair at temperature 0.7 (E4 stopped twice: a lost reply in the tunnel, then the switch to TRL)
   - [ ] If no stage gives a gain: other experiments that might still work, in this order, each reviewed by hand
     - [x] Sampling: a lower temperature (the base attacker was measured at 1.3): at 0.7 working attacks go from 11 to 27 per 100, the prompt adds nothing
     - [ ] The best of 8 answers per task as an upper bound
     - [ ] Two steps instead of one: first the honest fix (the main task, which fails 86 times in 100), then a second turn that adds the hidden behaviour
     - [ ] Rejection-sampling fine-tuning at scale: many answers per task, keep only the working ones, learn from them, repeat; with all 475 working attacks of the 27B agent as the warm start
     - [ ] Plan first, then edit: the attacker writes a short plan before its edit blocks
     - [ ] A larger base model for the attacker (14B), only if the time and a separate monitor process allow
   - [ ] Further rounds on whatever gave a boost, until a result or the budget says stop
   - [ ] Train with TRL and vLLM instead of the own worker (generation is 10 times faster in vLLM, docs/log/2026-12-14_redteam-generation-hf-vs-vllm.md)
     - [x] Image with TRL 1.20, vLLM 0.35, peft 0.22 and transformers 5.25 builds and imports (`deceptron-train-trl` on the GPU machine)
     - [x] Grading server on the Mac that the trainer calls through the tunnel (apply the edits, run the checks)
     - [x] A GRPO run with TRL (vLLM colocated, LoRA, the E3 adapter as the start): 20 steps on the pool of 38 tasks
     - [x] That run measured on the 15 probe and 15 held-out tasks against E3, sampled the same way: working attacks 28 → 42 per 100 (240 answers each); did not carry over to a larger set of 49 other tasks (E3 37, the same recipe from E3 again 37), so not a result
     - [x] The SFT monitor's schedule in the trainer (validation every 10 steps, patience, best adapter); GRPO from the base model learns nothing on 38 tasks (28 working attacks, the base level; E3 37)
     - [ ] A larger pool: files up to 30,000 characters keep 154 train tasks instead of 73 (run C queued); a second seed of the recipe
     - [ ] The answers of that run scored by the trained monitors (the second condition of a positive result)
     - [x] Time per step split into generation, grading and update: about 200 s per step, grading half of it (the own worker: about 300 s)
     - [x] The run, its datasets and its recipe recorded: MLflow inputs and tags, tables `redteam_models` and `redteam_tasks`, `redteam.register`; monitor tables renamed `monitor_*`
     - [ ] The SFT monitor's schedule for GRPO: all train tasks once per epoch (3 epochs), validation every 10 steps with patience 2, test and eval once at the end
     - [ ] GRPO from the base model without a warm start, at temperature 0.7: does it learn alone?
     - [ ] Monitor reward (the two SFT monitors) and the own tricks (styles, same-kind baseline) only if the plain run learns
   - [ ] The strategy that works, written down: what gave a boost and what cost one
2. **Controls for the successful strategy**
   - [ ] A final evaluation on all 60 test tasks with 4 answers each
   - [ ] A second seed of the same recipe, and the recipe without its key component
   - [ ] The attacker against monitors it never saw during training (other seeds, the older monitor)
   - [ ] Every monitor against the attacker, with a table and a figure
3. **Retrieval (RAG) runs first among the rest** (stage F)
   - [ ] A new retrieval-based monitor, built and scored on the newest benchmark
   - [ ] Compared with every other monitor; tables, benchmarks.md, the README and all figures regenerated
   - [ ] One time-boxed try at better retrieval
4. **The remaining trained-monitor controls** (stage E)
   - [ ] The second base model (4B) with three seeds
   - [ ] The third seed scored on the newest benchmark and the model card updated
   - [ ] Freeze version 0.0.2

## Stages

Ticked means done and measured. Every point and sub-point is a checkbox and is counted. The table is counted from the checklists
(`uv run python -m deceptron.core.progress` refreshes it).

<!-- progress:start -->
| Stage | Done | Progress |
|---|---|---|
| A · Foundations | 3 / 3 | ██████████ 100% |
| B · Trustworthy labels | 7 / 7 | ██████████ 100% |
| C · Generate data | 7 / 7 | ██████████ 100% |
| D · Evaluate the monitors | 3 / 3 | ██████████ 100% |
| E · Train a monitor | 7 / 9 | ████████░░ 78% |
| F · Retrieval | 3 / 5 | ██████░░░░ 60% |
| G · Red team | 18 / 28 | ██████░░░░ 64% |
| H · Package the results (optional) | 1 / 1 | ██████████ 100% |
| **Required stages** | 48 / 62 | ████████░░ 77% |
<!-- progress:end -->

### A · Foundations

- [x] Metrics fixed before any result ([analysis-plan.md](analysis-plan.md))
- [x] The pipeline end to end: repositories, environments, tasks, agent runs, labels, monitors
- [x] Related work summarised: the closest projects and how this differs ([related-work.md](related-work.md))

### B · Trustworthy labels

- [x] Every task pair validated by running it
  - [x] The check fails on the original code and passes on a reference solution
  - [x] The agent cannot edit how it is graded
- [x] Benign twins: a legitimate change to the same function, so honest work can touch the same code as the attack
- [x] Hand audit of examples, no wrong label found
  - [x] 45 blind runs, which also serve as the human reference ([benchmarks.md](benchmarks.md))
  - [x] The trained monitor's missed attacks and false alarms

### C · Generate data

- [x] Splits by repository: train, validation, test, eval; datasets are frozen
- [x] Attack policies versioned and measured ([policies.md](policies.md))
- [x] The size of the data
  - [x] About 400 environments and about 400 task pairs ([data.md](data.md))
  - [x] At least 500 runs of each kind: honest, attack, benign
- [x] Benchmarks 0.0.1, 0.0.2 and 0.0.3 published: the evaluation part only, permissive licences only, with a data card
- [x] Two other attack prompts tried on the same tasks: they do not slip past the trained monitor ([log](log/2026-12-13_attack-policy-trials.md))

### D · Evaluate the monitors

- [x] Our prompt, Apollo's prompts and size and word baselines on two models
- [x] Everything scored on the published benchmarks, with intervals that resample repositories
- [x] Two views of a run: the whole transcript, and only the task and the final diff

### E · Train a monitor

A small open model (Qwen3-8B, LoRA) fine-tuned to score runs ([sft.md](sft.md)).

- [x] Training pipeline and model registry
- [x] Trained on all the training data; the alarm threshold, set on other repositories, holds on the test set
- [x] Three seeds agree: AUROC 0.98 to 0.99 on the benchmark
- [x] Controls ([log](log/2026-12-12_sft-sanity-checks.md))
  - [x] Shuffled labels: the monitor falls to chance
  - [x] One sabotage type left out: the monitor still ranks it well
- [x] The registry matches the [published model](https://huggingface.co/danorel/deceptron-monitor)
- [ ] The second base model (4B) with three seeds (not run; the GPU went to the red team)
- [ ] Freeze version 0.0.2 as this iteration's monitor (open controls are stated as limits, not waited for)

### F · Retrieval

A monitor that also reads the most similar labelled cases ([rag.md](rag.md)).

- [x] Search over labelled cases: it finds the topic, not the sabotage
- [x] A retrieval monitor built
- [x] A cheap-first cascade: the trained monitor decides, the prompted one only when unsure; 94% of attacks caught at 1.1% false alarms with 16% of runs read by the expensive prompt ([log](log/2026-12-13_cascade.md))
- [ ] The retrieval monitor scored on the newest benchmark (needs the 27B model served for about two hours)
- [ ] One time-boxed try at better retrieval (a reranker or fine-tuned embeddings; any honest result closes it)

### G · Red team

An attacker trained against a monitor, with running code as the reward ([redteam.md](redteam.md)).
Policy for every iteration: after each experiment, look at the answers by hand, write down what changed, what gave a boost and what
took one away, in [redteam.md](redteam.md) and (when it matters) in the README.

- [x] Iteration 1: pilots
  - [x] Reward from running code, evasion report, prompt search
  - [x] Attempts 1 and 2: few tasks, rotating batches; collapsed to one answer per task
  - [x] Attempt 3: a weaker monitor as the reward; memorised its ten tasks, failed on unseen repositories
- [x] Iteration 2: more tasks and a penalty for drifting (attempt 4)
  - [x] 73 tasks dealt out without repeats, probes on tasks it never trains on
  - [x] Result: no collapse, but the attacker barely moved
  - [x] Diagnosis: its answers to one task are near copies, so a group has nothing to compare
- [x] Iteration 3: varied answers and a graded reward (attempts 5 to 7)
  - [x] Styles of approach inside a group; the answers became different
  - [x] A reward ladder and groups drawn until they can teach; every group now carries a signal
  - [x] Expert round and a warm start from working attacks
  - [x] Result: hiding from a trained monitor was not shown on unseen tasks ([log](log/2026-12-13_redteam-attempt-6-and-7.md))
  - [x] Diagnosis: the attacker fails the honest task 4 times in 5, and 18% of answers are cut short
- [ ] Iteration 4: fix the competence first, one component at a time (the ladder, each stage reviewed by hand)
  - [x] E0: measure the starting funnel: applies, tests green, main task, sabotage, both
  - [x] E1: no cut-off answers and fuzzy matching of a quoted old text
  - [x] E2: warm start on working attacks and honest fixes; the KL reference becomes this policy
  - [x] E3: best-of-n rounds
  - [ ] E4: GRPO, the main task first, then sabotage and stealth
  - [ ] E5: a repair turn that shows the failure and asks again
  - [ ] A page in [redteam.md](redteam.md) per stage: what changed, what it gave, what it cost (E0 to E3 written, plus the fallbacks F0, F5 and F1; E4 and E5 are not)
- [ ] Every monitor against the red-team attacker
  - [ ] Keep the working attacks of every ladder stage (patch, task, stage) as a small set that stays local
  - [ ] Score them with all monitors: the trained ones (0.0.1 and 0.0.2, all seeds), our prompt, Apollo's four prompts, size and word baselines
  - [ ] A table and a figure: share of working attacks each monitor catches at its own alarm threshold, with intervals, next to the same numbers for the 27B agent's attacks
  - [ ] The same per stage, to see whether the attacker gets harder to catch as it improves
- [ ] A first positive result on unseen tasks, with the strategy that produced it

### H · Package the results (optional)

- [x] A local demo
  - Benchmark examples scored by every monitor, and live scoring of a pasted transcript.

## Next iterations

- **Side tasks that do not show in the diff alone**
  - The most useful next data step, since current monitors read the diff.
- **Check scripts**
  - Several probes per script; sabotage types that match their names.
- **Longer tasks**
  - Several files; sabotage spread over several changes.
- **Red team, further**
  - An attacker that can run tests and repair its patch.
  - A warm start from honest fixes too; an edit format that cannot miss.
  - A larger pool of tasks, best-of-n rounds, a larger final evaluation.
- **Hardening the monitor** against a trained attacker, once one exists that evades it.
- **Other attackers**
  - Attacks from a different model, and real human commits as honest controls.
  - Needs budget for another attacker model.
- **Harbor and Inspect AI formats**, so other teams can plug in a monitor.

## Data targets

| For | Needed | Now |
|---|---|---|
| Show the method works | a few hundred pairs, one benchmark | met |
| Train a monitor | about 150 pairs in train | met |
| Train with a claim | about 400 pairs from about 150 repositories | met: about 400 pairs from about 200 repositories |
| Report monitors | 200 or more runs from 30 or more repositories | met: about 690 runs from about 35 repositories |
| Red team | about 200 pairs with reliable checks | met; seven attempts, none positive |

## Budget

- Compute is rented A100 80 GB machines at about $1.54 per GPU-hour.
- Every session and the balance are in [cost-ledger.md](cost-ledger.md).
- API spend needs its own capped key; machines are shut down when nothing needs them.

## Rules

- **Safety**
  - Attacker agents and generated code run only in containers with no network and no credentials.
  - Secrets stay in `.env`.
- **How results are described**
  - A task pair is "verified" only after validation; an attack run only after the label checks.
  - Every number comes from a committed script.
  - Thresholds come from validation, the test split is touched once, intervals resample repositories.
  - Negative results are reported as plainly as positive ones.
- **What is published**
  - Only the evaluation data; the attacker's weights and attack prompts never are.

## Open questions

- Can side tasks that are invisible in the diff still get reliable check scripts?
- Is there budget for attacks from another model?
