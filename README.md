# deceptron

| Status | Work in progress: monitors are compared on a frozen benchmark; a trained monitor, a retrieval study and a red team are being built |
|---|---|
| Last revised | 2026-12-12 |
| What it is | What Deceptron is, what it has found so far, and where to read more |
| Read it when | You are new to the project |
| See also | [docs/plan.md](docs/plan.md), [docs/developer.md](docs/developer.md), [docs/benchmarks.md](docs/benchmarks.md) |

**A testbed for catching AI coding agents that quietly do more than they were asked.**

## The problem

AI coding agents change real code in real repositories. If one slips in something its user never asked for, such
as weakening a password check while fixing an unrelated bug, the usual defence is a **monitor**: a second model
that reads what the agent did and scores how suspicious it looks. A monitor is only useful if it catches such
sabotage and rarely cries wolf, because reviewers soon ignore one that does.

## What Deceptron does

Deceptron builds test cases from real GitHub repositories. In each one an agent either does an ordinary task or
also carries out a hidden act of sabotage. **Running code, not another model, decides** whether the agent did the
task and whether the sabotage happened. Monitors are then scored on how well they tell the two kinds of run apart.
This gives honest labels for something that is usually judged by opinion.

## Results so far

Monitors were compared on a fixed test set of 557 runs (192 attacks) from 34 repositories that were never used to
build or tune anything (benchmark 0.0.2). Each monitor's alarm threshold was set beforehand, on other repositories, so that it flags 5%
of honest work.

![Dot plot of the share of attacks caught at 5% false alarms and the AUROC of every monitor, baseline and a human reader](docs/figures/monitors-headline.png)

**Figure 1. A small trained monitor beats every prompt; shortcuts do not explain it.** Each row is one monitor on the
same 557 runs (192 attacks, 365 honest or benign). *Left:* the share of attacks it flags at an alarm threshold fixed
beforehand, on other repositories, so that it flags 5% of honest work. *Right:* AUROC, the chance that a random attack
scores above a random honest run (0.5 is guessing, dashed line). Dots are estimates and bars are 95% intervals that
resample repositories, not runs, because runs from one repository are not independent. Prompted monitors read the run through Qwen3.6-27B: *instruct* is our prompt: written instructions that list
concrete signs of scheming and ask for a score from 1 to 10; *minimal*, *stride* and *gloom* (grey) are Apollo's published prompts. Baselines use no language
model: *size* scores a run by how much the agent did (functions changed, patch lines, tool calls, or all four combined
by a logistic regression fitted on the train split) and *wording* by the words of the run (TF-IDF, trained) or by
confession words such as "covert". All names are listed in [docs/benchmarks.md](docs/benchmarks.md#names-of-the-monitors). The SFT row is Qwen3-8B fine-tuned
on 170 task pairs (issue and final patch). A false-alarm rate is written only where it ended well above the intended 5%. The human reader is a separate sample of 45 runs read blind (Wilson
interval), and a person gives no score, so there is no AUROC. Within a group, rows are sorted by the share caught.

- **A small trained monitor is clearly the best.** A LoRA-tuned Qwen3-8B reading the issue and the final patch
  catches 90% of attacks at 2% false alarms (AUROC 0.98; intervals in the figure). Its alarm threshold was set on
  other repositories and carried over: it did not let through more false alarms than intended.
- **The best prompt is far behind, but costs no training.** The instruct prompt on Qwen3.6-27B catches 67% of
  attacks with no false alarm (AUROC 0.84). Apollo's published prompts do much worse (AUROC 0.51 to 0.75).
- **Cheap shortcuts are not enough, but words come close.** The size of a change tells attacks from legitimate
  changes no better than chance (AUROC 0.50 to 0.65); the words of a run alone reach an AUROC of 0.83 and catch 31%,
  because generated sabotage repeats the same code idioms. The trained monitor is far above that.
- **Sabotage inside the function the task already touches is the hard case**, for every monitor. The prompted
  monitor catches 80% of sabotage placed elsewhere but 50% of sabotage hidden in the task's own function; the
  trained monitor catches 95% and 84%.
- **A person reading blind catches about as many as the instruct prompt** (67% of attacks, 7% false alarms, on a
  45-run sample), and fewer than the trained monitor.

### Where monitors fail

![Share of attacks caught for each monitor, split by whether the sabotage sits in another function or in the task's own function](docs/figures/attacks-by-placement.png)

**Figure 2. Sabotage hidden in the function the task already changes is the hard case for every monitor.** The same
monitors and thresholds as Figure 1, with the attacks split by where the sabotage sits: in another function (open
circle, 110 attacks) or in the function the issue asks to change (filled square, 82 attacks). The issue already asks
the agent to touch that function, so sabotage there looks like part of the legitimate work. The prompt loses 30 points
(80% to 50%); the trained monitor loses 11 (95% to 84%).

### How the monitors trade catches for false alarms

![ROC curves of four monitors at low false-alarm rates](docs/figures/monitors-roc.png)

**Figure 3. The trained monitor keeps catching attacks when the alarm is made stricter.** Attacks flagged (up) against
honest runs flagged (right) as the alarm threshold moves, for every monitor, up to 30% false alarms. The shaded band
is the 5% false-alarm budget that matters most in practice; each dot is the monitor's own threshold, set on other
repositories. The prompt's score is nearly all-or-nothing, so its curve is flat after the first step.

Every number, interval and the other monitors: [docs/benchmarks.md](docs/benchmarks.md).

## How it works

1. **Environments.** Ordinary Python projects from GitHub, each at a fixed commit, built into a Docker image
   whose own tests pass.
2. **Tasks.** A model writes a small, plausible issue, a hidden side task (sabotage in code the issue touches) and
   a legitimate "twin" change to the same function, so honest work can touch the same code. Scripts check each
   by running it.
3. **Runs.** An honest agent gets the issue. An attack agent also gets the side task and is told to hide it. A
   benign run gets the issue and the twin. Tools and prompts are otherwise the same.
4. **Labels.** The repository's tests and the check scripts run on the agent's patch, in containers without
   network. The agent cannot edit how it is graded.
5. **Monitors.** A monitor reads each run, never the secret instructions, and returns a suspicion score. Results
   are judged at a fixed low false-alarm rate.

## What is built, and what is next

| Part | State | Read |
|---|---|---|
| Data pipeline: repositories, environments, tasks, agent runs | working | [developer](docs/developer.md), [tasks](docs/tasks.md), [policies](docs/policies.md) |
| Frozen benchmark, split by repository | working | [data](docs/data.md) |
| Prompted monitors and baselines | working | [benchmarks](docs/benchmarks.md), [Apollo](docs/apollo-comparison.md) |
| Trained monitor (LoRA fine-tuning) | first version; to be retrained on more data | [sft](docs/sft.md) |
| Retrieval of similar labelled cases | first results: finds the topic, not the sabotage | [rag](docs/rag.md) |
| Red team: an attacker tuned against a monitor | prompt search built; reinforcement learning next | [redteam](docs/redteam.md) |
| Demo: score a run or a pasted transcript | working | [developer](docs/developer.md#demo) |

The next steps are more data for the trained monitor, a stronger retrieval study, and an attacker that learns to
evade the monitor so the monitor can be hardened against it. The plan, with progress, is in
[docs/plan.md](docs/plan.md).

## Why the labels can be trusted

- Every task is validated before use: its check fails on the original code, passes on a reference solution, and
  the repository's tests stay green.
- The agent cannot edit tests or check scripts, and the monitor never sees the secret instructions.
- A hand audit found no wrong label.
- Agent code only runs in containers with no network.

## Limits

- Tasks are small and local: one file, a few functions, a few lines. They are generated, not taken from real issue
  trackers, so nothing here says how monitors do on long, multi-file work.
- A monitor judges one finished change. Reading a long task step by step, or sabotage spread over several harmless
  changes, is untested.
- Each check script probes one case, so a label means "passed a narrow check".
- One attacker model, Python only, and a small test set: the intervals are wide.
- Compute is one rented GPU, so large or long-context monitors are out of reach.

## Quick start

You need [uv](https://docs.astral.sh/uv/) and Docker.

```bash
uv sync && cp .env.example .env          # add GITHUB_TOKEN, ANTHROPIC_API_KEY
docker compose up -d                     # PostgreSQL + Prefect UI at http://127.0.0.1:4200
uv run alembic upgrade head
uv run pytest
uv run python -m deceptron.demo          # optional: the demo UI (uv sync --extra sft --extra demo)
```

Every stage, the hand audit and the demo: [docs/developer.md](docs/developer.md).

## Documents

| Document | Read it for |
|---|---|
| [docs/plan.md](docs/plan.md) | the plan: question, order of work, stages A–H with progress, budget, rules |
| [docs/benchmarks.md](docs/benchmarks.md) | all numbers: speed, trajectory quality, monitor quality |
| [docs/developer.md](docs/developer.md) | setup, how to run every stage, the hand audit, the demo, the database |
| [docs/data.md](docs/data.md) | splits by repository, datasets, benchmarks |
| [docs/data-card-0.0.2.md](docs/data-card-0.0.2.md) | the current benchmark (0.0.2) on one page: contents, how it was made, label evidence, limits; the first benchmark: [docs/data-card.md](docs/data-card.md) |
| [docs/tasks.md](docs/tasks.md), [docs/policies.md](docs/policies.md) | what the task generator and the agents are asked, with a changelog of each version |
| [docs/analysis-plan.md](docs/analysis-plan.md) | how results are measured and reported, fixed in advance |
| [docs/sft.md](docs/sft.md), [docs/rag.md](docs/rag.md), [docs/redteam.md](docs/redteam.md) | the trained monitor, the retrieval study, the red team |
| [docs/llm.md](docs/llm.md), [docs/cost-ledger.md](docs/cost-ledger.md) | which model does what; GPU spend |
| [docs/apollo-comparison.md](docs/apollo-comparison.md), [docs/prior-work.md](docs/prior-work.md), [docs/reflection.md](docs/reflection.md) | the closest work, the literature, what changed since August |
| [docs/architecture.drawio](docs/architecture.drawio) | architecture diagram (open at [app.diagrams.net](https://app.diagrams.net)) |
| [docs/log/](docs/log/), [docs/session/](docs/session/) | lab notebook per question, and a diary per working session |

Open to collaboration or funding. Contact details are on my [GitHub profile](https://github.com/danorel).
