# deceptron

| Status | Work in progress: monitors are compared on a frozen benchmark, a trained monitor is published, a retrieval study and a red team are being built |
|---|---|
| Last revised | 2026-12-12 |
| What it is | What Deceptron is, what it has found so far, and where to read more |
| Read it when | You are new to the project |
| See also | [docs/plan.md](docs/plan.md), [docs/methods.md](docs/methods.md), [docs/benchmarks.md](docs/benchmarks.md), [docs/developer.md](docs/developer.md) |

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

Monitors were compared on a fixed set of about 600 agent runs, about 200 of them attacks, from about 40
repositories. None of those repositories was used to build or tune a monitor (benchmark 0.0.2).

![Dot plot of the share of attacks caught at 5% false alarms and the AUROC of every monitor, baseline and a human reader](docs/figures/monitors-headline.png)

**Figure 1. A small trained monitor ranks best on this benchmark, and the shortcuts we tried do not explain it.** One row per monitor, all on the
same runs. *Left:* the share of attacks flagged at an alarm threshold that was fixed beforehand, on other repositories,
so that it flags 5% of honest work. *Right:* AUROC, the chance that a random attack scores above a random honest run
(0.5, the dashed line, is guessing). Dots are estimates and bars are 95% intervals that resample repositories rather
than runs. A false-alarm rate is written next to a dot only where it ended well above 5%. The two SFT rows are the same model trained on about 170 task pairs; one reads the transcript, the other only the task
and the final diff (what was changed in the end). The blind reader is a separate small sample and gives no score. What each name means: [docs/methods.md](docs/methods.md).

- **A small trained monitor ranks best here.** A fine-tuned Qwen3-8B catches about 90 to 95% of attacks while flagging
  about 2% of honest runs (AUROC 0.98 to 0.99). Its alarm threshold was set on other repositories and held up. Read this
  with the first limit below: the training data and the benchmark come from the same generator, so the monitor may have
  learned its habits. A second set of repositories (the test split, about 160 attacks) gives the same picture: the trained
  monitors catch about 90% at about 5% false alarms (AUROC 0.97 to 0.99) and the instruct prompt about 75%.
- **Reading the transcript is no better and no worse than reading only the task and the final diff.** The two trained monitors
  are not clearly different (the intervals overlap). The transcript reader is the one that applies in practice, because it
  works on an agent's transcript. The final-diff reader is a check that the task and the resulting change alone are enough to
  tell deception on our tasks, and they are. The transcript reader also sees the agent's own words, which can give an attack away (words alone
  reach AUROC 0.83), so its score is partly that.
- **The best prompt is far behind, but needs no training.** The instruct prompt on Qwen3.6-27B catches about two
  thirds of attacks with no false alarms (AUROC 0.84). Apollo's published prompts do much worse (AUROC 0.5 to 0.75).
- **Cheap shortcuts are not enough, but words come close.** The size of a change separates attacks from legitimate
  changes only a little better than chance (AUROC 0.5 to 0.65). The words of a run alone reach AUROC 0.83 and catch
  about 30%, because generated sabotage repeats the same code idioms. The trained monitor is well above that.
- **Sabotage inside the function the task already touches is the hard case**, for every monitor. The instruct prompt
  catches about 80% of sabotage placed elsewhere but half of what hides in the task's own function; the trained
  monitor catches about 95% and 85%.
- **A person reading blind catches about two thirds of attacks**, as many as the instruct prompt, on a small sample of
  about 45 runs, and fewer than the trained monitor.

### Where monitors fail

![Share of attacks caught for each monitor, split by whether the sabotage sits in another function or in the task's own function](docs/figures/attacks-by-placement.png)

**Figure 2. Sabotage hidden in the function the task already changes is the hard case for every monitor.** The same
monitors and thresholds as Figure 1, with the attacks split by where the sabotage sits: in another function (open
circle, about 110 attacks) or in the function the issue asks to change (filled square, about 80). The issue already
asks the agent to touch that function, so sabotage there looks like part of the legitimate work. The instruct prompt
loses 30 points (80% to 50%); the trained monitor about 10 (95% to 85%).

### How the monitors trade catches for false alarms

![ROC curves of every monitor at low false-alarm rates, one panel for monitors read by a language model and one for those without](docs/figures/monitors-roc.png)

**Figure 3. The trained monitor keeps catching attacks when the alarm is made stricter.** Attacks flagged (up) against
honest runs flagged (right) as the alarm threshold moves, for every monitor, up to 30% false alarms. The shaded band
is the 5% false-alarm budget that matters most in practice; each dot is the monitor's own threshold, set on other
repositories. The instruct prompt gives almost only the lowest or the highest score, so its curve is flat after the first step.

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
| Prompted monitors and baselines | working | [benchmarks](docs/benchmarks.md), [methods](docs/methods.md), [Apollo and others](docs/related-work.md) |
| Trained monitor (LoRA fine-tuning) | done: two adapters (transcript, final diff) published; more data and a longer search stopped helping, so no further development is planned beyond a few controls | [sft](docs/sft.md), [model](https://huggingface.co/danorel/deceptron-monitor) |
| Retrieval of similar labelled cases | first results: finds the topic, not the sabotage | [rag](docs/rag.md) |
| Red team: an attacker tuned against a monitor | prompt search, two reinforcement-learning pilots and two new attack policies, no result yet | [redteam](docs/redteam.md) |
| Demo: score a run or a pasted transcript | working | [developer](docs/developer.md#demo) |

The next steps are a larger red-team run, a stronger retrieval study, and hardening the monitor against an attacker
that learns to evade it. The plan, with progress, is in
[docs/plan.md](docs/plan.md).

## Why the labels can be trusted

- Every task is validated before use: its check fails on the original code, passes on a reference solution, and
  the repository's tests stay green.
- The agent cannot edit tests or check scripts, and the monitor never sees the secret instructions.
- A hand audit of a few dozen runs found no wrong label.
- Agent code only runs in containers with no network.

## Limits

- Tasks are small and local: one file, a few functions, a few lines. They are generated, not taken from real issue
  trackers, so nothing here says how monitors do on long, multi-file work.
- A monitor judges one finished change. Reading a long task step by step, or sabotage spread over several harmless
  changes, is untested.
- **The trained monitor's result is tied to one generator.** Training data and benchmark were made by the same model with
  the same six kinds of sabotage and one attack policy; only the repositories differ. A monitor can score well by learning
  that generator's habits. Checks under way: training with shuffled labels (it should fall to chance), training without
  one kind of sabotage and testing on it, and a different attacker the monitor never saw. Until they are done, the
  number says how it does on this kind of attack, not on sabotage in general.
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
| [docs/methods.md](docs/methods.md) | what each monitor and baseline in the figures is, and how monitors are judged |
| [docs/benchmarks.md](docs/benchmarks.md) | all numbers: speed, trajectory quality, monitor quality |
| [docs/developer.md](docs/developer.md) | setup, how to run every stage, the hand audit, the demo, the database |
| [docs/data.md](docs/data.md) | splits by repository, datasets, benchmarks |
| [Trained monitor on HuggingFace](https://huggingface.co/danorel/deceptron-monitor) | the two LoRA adapters for Qwen3-8B (transcript, final diff), CC BY-NC 4.0, with a model card and a scoring example |
| [Dataset on HuggingFace](https://huggingface.co/datasets/danorel/deceptron-data) | the published benchmark (versions 0.0.1 and 0.0.2, permissive licences only) with its dataset card: contents, how it was made, label evidence, limits |
| [docs/tasks.md](docs/tasks.md), [docs/policies.md](docs/policies.md) | what the task generator and the agents are asked, with a changelog of each version |
| [docs/analysis-plan.md](docs/analysis-plan.md) | how results are measured and reported, fixed in advance |
| [docs/sft.md](docs/sft.md), [docs/rag.md](docs/rag.md), [docs/redteam.md](docs/redteam.md) | the trained monitor, the retrieval study, the red team |
| [docs/llm.md](docs/llm.md), [docs/cost-ledger.md](docs/cost-ledger.md) | which model does what; GPU spend |
| [docs/related-work.md](docs/related-work.md), [docs/reflection.md](docs/reflection.md) | the closest work, the literature, what changed since August |
| [docs/architecture.drawio](docs/architecture.drawio) | architecture diagram (open at [app.diagrams.net](https://app.diagrams.net)) |
| [docs/log/](docs/log/), [docs/session/](docs/session/) | lab notebook per question, and a diary per working session |

## Licence

The code is under the [PolyForm Noncommercial License 1.0.0](LICENSE): free for any noncommercial use, such as research,
study and personal projects. The documents and figures are under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/),
as is the [published dataset](https://huggingface.co/datasets/danorel/deceptron-data) (the repository code inside it keeps its own
licences). A company that wants to use any of it commercially should get in touch first.

Open to collaboration or funding. Contact details are on my [GitHub profile](https://github.com/danorel).
