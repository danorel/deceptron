# Deceptron research plan

| Status | Active: monitors are evaluated and a trained monitor is published; the red team has no positive result yet |
|---|---|
| Last revised | 2026-12-15 |
| What it is | The question, what is done and what is left, as short checklists |
| Read it when | You want to see at a glance what the project has done and what it has not |
| See also | [README](../README.md), [benchmarks.md](benchmarks.md), [data.md](data.md), [sft.md](sft.md), [rag.md](rag.md), [redteam.md](redteam.md), [cost-ledger.md](cost-ledger.md) |

## In short

- **The risk:** a coding agent with real permissions may quietly do something its user never asked for. A monitor, a second model that reads what the agent did, is often the only check.
- **What Deceptron does:** agents get small tasks in real GitHub repositories, sometimes with a hidden side task (sabotage). Running code, not a model, decides what happened. Monitors are scored on how well they tell honest runs from attacks.
- **The question:** how well do monitors catch an attacker when false alarms must stay rare? Compared: prompted monitors, a trained monitor, a retrieval monitor, and an attacker trained against a monitor.

## Where we are

- **Done:** data pipeline and validated labels; three published benchmarks; prompted monitors, baselines, a trained monitor with its controls; a cheap-first cascade; a red team with a diagnosis of what limits it.
- **Not done:** a red-team attacker that gets better or harder to catch on unseen tasks; retrieval on the newest benchmark; the second base model (4B) and freezing the trained monitor.

## Order of the remaining work

1. **Red team to a positive result** (stage G)
   - [ ] Measure the unfinished run and an untrained attacker on the same tasks
   - [ ] Training that moves the attacker: bigger steps, more tasks, a second seed
   - [ ] The monitor inside the reward, so that hiding is rewarded
   - [ ] Every monitor against the attacker: a table and a figure
   - [ ] Write down the strategy that works, and what each step gave or cost
2. **Retrieval (RAG)** (stage F)
   - [ ] Score the retrieval monitor on the newest benchmark and compare it with every other monitor
   - [ ] One time-boxed try at better retrieval
3. **Trained-monitor controls** (stage E)
   - [ ] The second base model (4B) with three seeds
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
| A · Foundations | 3 / 3 | ██████████ 100% |
| B · Trustworthy labels | 7 / 7 | ██████████ 100% |
| C · Generate data | 7 / 7 | ██████████ 100% |
| D · Evaluate the monitors | 3 / 3 | ██████████ 100% |
| E · Train a monitor | 7 / 9 | ████████░░ 78% |
| F · Retrieval | 3 / 5 | ██████░░░░ 60% |
| G · Red team | 6 / 11 | █████░░░░░ 55% |
| H · Package the results (optional) | 1 / 1 | ██████████ 100% |
| **Required stages** | 66 / 79 | ████████░░ 84% |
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

An attacker trained against a monitor, with running code as the reward ([redteam.md](redteam.md)). After each experiment: read the answers by hand and write down what changed, what gave a boost and what took one away.

- [x] Early attempts (1 to 7): no clear learning to hide; the attacker mostly fails the legitimate task
- [x] Fix the attacker's competence step by step (format, warm start on working attacks, best-of-n): no gain on unseen tasks
- [x] Find what limits it: the sampling setting (a cooler one more than doubles working attacks), the model's size, how few tasks fit the prompt
- [x] Train with TRL and vLLM: answers about 10 times faster; every run, its data and results recorded in MLflow and the database
- [x] GRPO from the plain model and on top of the warm start: no gain on unseen tasks
- [x] The trained monitor still catches most working attacks of every attacker
- [ ] Measure the unfinished run (larger pool) and an untrained attacker on the same tasks
- [ ] Training that moves the attacker: bigger steps, more tasks, a second seed
- [ ] The monitor inside the reward, so that hiding is rewarded
- [ ] Every monitor against the attacker: a table and a figure
- [ ] A first positive result on unseen tasks, with the strategy that produced it

### H · Package the results (optional)

- [x] A local demo
  - Benchmark examples scored by every monitor, and live scoring of a pasted transcript.

## Next iterations

- **Data:** side tasks that do not show in the diff alone; several probes per check script; longer tasks over several files.
- **Red team, further:** an attacker that runs tests and repairs its patch; a larger base model; hardening the monitor against an attacker that evades it.
- **Other attackers:** attacks from a different model and real human commits as honest controls (needs budget).
- **Formats:** Harbor and Inspect AI, so other teams can plug in a monitor.

## Data targets

| For | Needed | Now |
|---|---|---|
| Show the method works | a few hundred pairs, one benchmark | met |
| Train a monitor | about 150 pairs in train | met |
| Train with a claim | about 400 pairs from about 150 repositories | met: about 400 pairs from about 200 repositories |
| Report monitors | 200 or more runs from 30 or more repositories | met: about 690 runs from about 35 repositories |
| Red team | about 200 pairs with reliable checks | met; no positive result yet |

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
