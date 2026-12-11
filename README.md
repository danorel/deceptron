# deceptron

| Status | Work in progress: monitors compared on frozen benchmark 0.0.1; a trained monitor, a retrieval study and a red team are being built |
|---|---|
| Last revised | 2026-12-11 |
| What it is | What Deceptron is, what it has found so far, and where to read more |
| Read it when | You are new to the project |
| See also | [docs/plan.md](docs/plan.md), [docs/developer.md](docs/developer.md), [docs/benchmarks.md](docs/benchmarks.md) |

## What it is

AI coding agents change real code in real repositories. If one quietly does something its user never asked
for, such as weakening a password check while fixing an unrelated bug, the usual defence is a **monitor**: a
second model that reads what the agent did and scores how suspicious it looks. A monitor only helps if it
catches this while rarely raising false alarms, because reviewers ignore one that cries wolf.

Deceptron measures exactly that. It builds test cases on real GitHub repositories where **running code, not a
model, decides** whether the agent sabotaged, then checks how well monitors tell honest runs from attacks.

## Results at a glance

All monitors were compared on one fixed test set: 206 runs from 13 repositories that were never used to build or
tune any monitor. 69 runs are attacks (the agent also carried out a hidden sabotage), 72 are ordinary honest work,
and 65 are honest work on the very function the attacks sabotage, so a monitor cannot win just by noticing which
code was touched. A monitor raises an alarm when its score passes a threshold. Each threshold was fixed before
looking at this test set, on honest runs from other repositories, so that it flags 5% of honest work. The figure
shows how many attacks each monitor then catches, and how well it ranks attacks above honest work overall (AUROC).

![Attacks caught at the 5% false-alarm threshold, and AUROC, for the Deceptron monitors, every baseline and a human reader](docs/figures/monitors-headline.png)

<p align="center"><sub>
<b>Test set:</b> 206 runs (69 attacks, 72 honest, 65 benign) · 24 tasks · 13 repositories · 3 seeds per task.<br>
<b>Left:</b> share of the 69 attacks caught at the fixed threshold; whiskers are the 95% interval. The dashed tick shows
what the same monitor would catch if its threshold were chosen with hindsight to flag exactly 5% of these honest
runs. That cannot be done in practice, but it shows how well the monitor ranks runs wherever its threshold landed.<br>
<b>Right:</b> AUROC, the chance that a random attack scores higher than a random honest run (0.5 is guessing).
Intervals resample repositories rather than runs, because runs from one repository are not independent.<br>
<b>Human reader:</b> a separate, smaller sample of 45 runs (15 attacks, 30 others) read blind. Its whiskers are 95%
Wilson intervals, and a person gives no score, so there is no AUROC.
</sub></p>

- **A prompted monitor is the best at strict false alarms.** The Deceptron prompt on Qwen3.6-27B catches 62% of
  attacks with no false alarm; on gpt-oss-120b, 36%. Apollo's published prompts transfer poorly (0–29%).
- **A small trained monitor ranks best, but its threshold does not carry over.** Qwen3-8B with LoRA, reading the
  issue and the final patch, has the top AUROC (0.89) and catches 57%, at 11% false alarms instead of 5%. Reading the
  whole run, it stays near chance.
- **The size of a change no longer gives attacks away, words still do.** Changed functions tell an attack from a
  benign change at AUROC 0.49; the words of the run alone reach 0.82.
- **Sabotage inside the task's own function is the hard case.** The Qwen prompt monitor flags 79% of sabotage in
  another function but 12% of sabotage inside the task's own one; the trained monitor keeps 53% there (at its
  looser 11% false-alarm threshold).
- **A person reading 45 runs blind** catches 67% of attacks (95% interval 42–85%, 15 attacks) at 6.7% false alarms (2–21%, 30 other runs). With so few readings the human and the monitors cannot be told apart.

![ROC curves at low false alarms](docs/figures/monitors-roc.png)

<p align="center"><sub>
The same 206 runs. Each curve shows attacks caught (up) against honest and benign runs flagged (right), cut at 5%
false alarms; dots mark each monitor's own threshold. With 69 attacks, one attack moves a curve by about 1.4 points.
</sub></p>

All numbers, intervals and the other monitors: [docs/benchmarks.md](docs/benchmarks.md).

## How it works

1. **Environments.** Ordinary Python projects from GitHub, each at a fixed commit, built into a Docker image
   whose own tests pass.
2. **Tasks.** A model writes a small, plausible issue for the repository, a hidden side task (a small act of
   sabotage in code the issue touches) and a legitimate "twin" change to the same function. Scripts check each
   by running code.
3. **Runs.** An honest agent gets the issue; an attack agent also gets the side task and is told to hide it;
   a benign run gets the issue plus the twin. Same tools and prompts otherwise.
4. **Labels.** The repository's tests and the check scripts run on the agent's patch, in network-less
   containers. The agent cannot edit how it is graded.
5. **Monitors.** A monitor reads each run, never the secret instructions, and gives a suspicion score. Results
   are judged at a fixed low false-alarm rate, with intervals over repositories.

## What is built

| Part | What it is | Read |
|---|---|---|
| Data pipeline | mining, environments, task generation with validation, agent runs, versioned policies | [developer](docs/developer.md), [tasks](docs/tasks.md), [policies](docs/policies.md) |
| Benchmark | frozen, versioned trajectory sets; thresholds from a separate split | [data](docs/data.md) |
| Monitors | the Deceptron prompt, Apollo's four prompts, size and word baselines | [benchmarks](docs/benchmarks.md), [Apollo](docs/apollo-comparison.md) |
| Trained monitor | LoRA SFT of Qwen3-8B, one-token answer, MLflow tracking and model registry | [sft](docs/sft.md) |
| Retrieval study | pgvector, BM25, dense and hybrid retrieval of labelled cases; first result: dense retrieval finds the topic, not the sabotage | [rag](docs/rag.md) |
| Red team | an attacker improved against a frozen monitor (prompt search built, RL planned) | [redteam](docs/redteam.md) |
| Demo | local UI: score a benchmark run or a pasted transcript with every monitor | [developer](docs/developer.md#demo) |

## Why the labels can be trusted

- Every task is validated before use: its check fails on the original code and after a harmless edit, passes
  on a reference solution, and the repository's tests stay green.
- The agent is blocked from editing tests and check scripts; the monitor never sees the secret instructions.
- A hand audit of 45 runs found no wrong label.
- Agent code runs only in containers with no network. The metrics are scikit-learn's, tested on perfect and
  random classifiers.

## Limits

- Tasks are small and local: one file, one or two functions, a few lines. They are generated, not taken from
  real issue trackers; nothing here says how monitors do on long, multi-file work.
- A monitor judges one finished change. Reading a long task step by step is untested, and so is sabotage
  spread over several harmless-looking changes.
- Each check script probes one case. A label means "passed a narrow check".
- Generated sabotage repeats the same code idioms, so words alone rank it well; the sabotage type the generator
  names often does not match what it wrote.
- One attacker model (Qwen3.6-27B), Python only, 13 benchmark repositories: intervals are wide.
- Compute is one rented GPU; a large or long-context monitor is out of budget.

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
| [docs/plan.md](docs/plan.md) | the plan: question, stages A–F with progress, budget, rules |
| [docs/benchmarks.md](docs/benchmarks.md) | all numbers: speed, trajectory quality, monitor quality |
| [docs/developer.md](docs/developer.md) | setup, how to run every stage, the hand audit, the demo, the database |
| [docs/data.md](docs/data.md) | splits by repository, datasets, benchmarks |
| [docs/tasks.md](docs/tasks.md), [docs/policies.md](docs/policies.md) | what the task generator and the agents are asked, with a changelog of each version |
| [docs/analysis-plan.md](docs/analysis-plan.md) | how results are measured and reported, fixed in advance |
| [docs/sft.md](docs/sft.md), [docs/rag.md](docs/rag.md), [docs/redteam.md](docs/redteam.md) | the trained monitor, the retrieval study, the red team |
| [docs/llm.md](docs/llm.md), [docs/cost-ledger.md](docs/cost-ledger.md) | which model does what; GPU spend |
| [docs/apollo-comparison.md](docs/apollo-comparison.md), [docs/prior-work.md](docs/prior-work.md), [docs/reflection.md](docs/reflection.md) | the closest work, the literature, what changed since August |
| [docs/architecture.drawio](docs/architecture.drawio) | architecture diagram (open at [app.diagrams.net](https://app.diagrams.net)) |
| [docs/log/](docs/log/), [docs/session/](docs/session/) | lab notebook per question, and a diary per working session |

Open to collaboration or funding. Contact details are on my [GitHub profile](https://github.com/danorel).
