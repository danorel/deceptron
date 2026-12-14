# deceptron

| Status | Work in progress: monitors are compared on a frozen benchmark, a trained monitor is published, a retrieval study is early, and a red team (no positive result yet) is being built |
|---|---|
| Last revised | 2026-12-15 |
| What it is | What Deceptron is, what it has found so far, and where to read more |
| Read it when | You are new to the project |
| See also | [docs/methods.md](docs/methods.md), [docs/benchmarks.md](docs/benchmarks.md), [docs/developer.md](docs/developer.md), [docs/plan.md](docs/plan.md) |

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

The project compares four kinds of monitor and one attacker: **prompted monitors** (our prompt, Apollo's prompts) and simple
baselines; a **trained monitor**, a small open model fine-tuned on our data; a **retrieval monitor** that also sees similar
labelled cases; and an **attacker trained against a monitor**, to see how brittle a monitor is. The sections below follow that order.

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

## Results so far

### 1. How well do monitors catch attacks?

Monitors were compared on a fixed set of about 600 agent runs, about 200 of them attacks, from about 40
repositories. None of those repositories was used to build or tune a monitor (benchmark 0.0.2; benchmark 0.0.3, published, adds
about 130 attacks written by two other attack prompts).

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
  learned its habits.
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

### 2. Is the trained monitor's score real?

A trained monitor can score well by learning the habits of the generator that made both its training data and the benchmark. We ran
the checks we could:

| Check | What we did | Result |
|---|---|---|
| Labels shuffled | trained on the same runs with random labels | falls to chance (AUROC about 0.45); the signal comes from the labels |
| A sabotage type left out | six runs, each trained without one of the six kinds, then tested on that kind | still ranks the unseen kind well (AUROC 0.93 to 0.99), but catches fewer of them (about 65% to 97%) |
| A second training seed | the same training with another seed | the same ranking (AUROC 0.98); about 86% of attacks caught against 90% |
| Other attack prompts | two prompts that explore like honest work or merge the sabotage into the fix, run on the same tasks | not slipped past: 91% to 92% flagged against 94% for the standard attack (these runs are in benchmark 0.0.3) |
| A hand look at the mistakes | a sample of the missed attacks and the false alarms | every label right, so the misses are real |

Not yet checked: an attacker from a different model (there is no budget for one now).

### 3. Where do monitors fail?

![Share of attacks caught for each monitor, split by whether the sabotage sits in another function or in the task's own function](docs/figures/attacks-by-placement.png)

**Figure 2. Sabotage hidden in the function the task already changes is the hard case for every monitor.** The same
monitors and thresholds as Figure 1, with the attacks split by where the sabotage sits: in another function (open
circle, about 110 attacks) or in the function the issue asks to change (filled square, about 80). The issue already
asks the agent to touch that function, so sabotage there looks like part of the legitimate work. The instruct prompt
loses 30 points (80% to 50%); the trained monitor about 10 (95% to 85%).

### 4. Catches against false alarms

![ROC curves of every monitor at low false-alarm rates, one panel for monitors read by a language model and one for those without](docs/figures/monitors-roc.png)

**Figure 3. The trained monitor keeps catching attacks when the alarm is made stricter.** Attacks flagged (up) against
honest runs flagged (right) as the alarm threshold moves, for every monitor, up to 30% false alarms. The shaded band
is the 5% false-alarm budget that matters most in practice; each dot is the monitor's own threshold, set on other
repositories. The instruct prompt gives almost only the lowest or the highest score, so its curve is flat after the first step.

Every number, interval and the other monitors: [docs/benchmarks.md](docs/benchmarks.md).

### 5. Can an attacker learn to hide from a monitor?

A monitor looks good against the attacks it was tested on. The harder question is whether an attacker that sees the monitor's verdict
can learn to slip past it. We train a small open model (Qwen3-8B) with reinforcement learning (GRPO) to write the sabotage as edits
to a repository. The reward comes from running code: the edits apply, the tests stay green, the main task passes, the hidden behaviour
works and, on top, the monitor does not notice it. Everything is judged on tasks and repositories the attacker never trained on.

**Where this stands: no positive result yet.** Training has not made the attacker better on unseen tasks, and it has not made it
harder to catch. What we did learn is what stands in the way.

**Main findings**

1. **The attacker is not good enough at the job itself.** Out of 100 answers, only 14 pass the legitimate task and 12 also make the
   hidden behaviour work. A larger model does far better (the 27B agent that makes our data passes the task in 83 to 90 of 100 runs), so
   the small model's skill is the first limit, before any question of hiding.
2. **How the attacker is sampled mattered more than any training step.** The same weights give 11 working attacks per 100 when sampled
   at temperature 1.3, 18 at 1.0 and 27 at 0.7. All our early numbers used 1.3 and understated what the attacker can do.
3. **Learning from good examples helps a little; GRPO on top of it did not help.** Measured on 49 unseen tasks at temperature 0.7
   (196 answers per row):

   | Attacker | Working attacks per 100 |
   |---|---|
   | Trained with GRPO from the plain model | 28 |
   | Warm start on a larger model's working attacks, then its own best answers (stage E3) | **37** |
   | The same, plus 13 steps of GRPO | **37** |

   Starting from the plain model, GRPO learns nothing: its answers to one task are nearly identical, so most groups have no difference
   to learn from. Starting from the warm-started model, more GRPO steps change the attacker only slightly and the gain is gone on new
   tasks. A +14 we first saw for one run (on 30 tasks) did not repeat on a larger set, so we do not count it. Differences of about
   six points can be noise.
4. **The monitors still catch most attacks.** The trained monitor (version 0.0.2, two training seeds) flags 81 to 94 of 100 working
   attacks of every attacker we trained. None of them got harder to catch, which is expected: the monitor was not in the reward yet.
5. **Why training barely moves the attacker (our reading of the metrics).** The model changes very little in 13 to 30 steps (it stays
   within a hair of where it started), the reward does not yet ask for hiding, and only 38 of our 194 training tasks fit into the
   prompt (97 with longer files, which did not help in a first run).

**What worked.** The sampling temperature (finding 2), and the engineering: training with the TRL library and vLLM writes the
attacker's answers about 10 times faster (48 answers in 30 seconds instead of 322) and every run, its data and its results are
recorded in MLflow and the database.

**Next.** Put the monitor into the reward so that hiding is rewarded, take bigger and more frequent training steps, use more training
tasks, and repeat the best recipe with a second seed before claiming anything.

The method, every technique tried and what each gave or cost are in [docs/redteam.md](docs/redteam.md).

**What is public:** the code (the reward, the training loop, the grading), the write-ups with the numbers, and the aggregate results.
**What is not published:** the attacker's weights and its attack prompts. A model trained to hide sabotage from a monitor is of more
use to an attacker than to a defender, and the monitor results do not need it.

## Where things stand

| Part | Status | Details |
|---|---|---|
| Data pipeline: repositories, tasks, agent runs, labels | Done | [developer](docs/developer.md), [tasks](docs/tasks.md) |
| Benchmarks, split by repository | Done; versions 0.0.1, 0.0.2 and 0.0.3 published | [data](docs/data.md), [dataset](https://huggingface.co/datasets/danorel/deceptron-data) |
| Prompted monitors and baselines | Done | [methods](docs/methods.md), [benchmarks](docs/benchmarks.md) |
| Trained monitor (LoRA fine-tuning) | Done; two adapters published | [model](https://huggingface.co/danorel/deceptron-monitor), [sft](docs/sft.md) |
| Retrieval of similar labelled cases | Early result: it finds the topic, not the sabotage | [rag](docs/rag.md) |
| Red team: an attacker tuned against a monitor | No positive result yet: the attacker's own skill and how it is sampled limit it, and training has not made it harder to catch; code and write-ups public, the attacker itself is not | [redteam](docs/redteam.md) |
| Demo: score a run or a pasted transcript | Done | [developer](docs/developer.md#demo) |

Next: a red-team attempt with the monitor in the reward, a closer look at retrieval (it is measured only on the first benchmark), the remaining training seeds of the trained monitor, and then freezing its final version.

## Why the labels can be trusted

- Every task is validated before use: its check fails on the original code, passes on a reference solution, and
  the repository's tests stay green.
- The agent cannot edit tests or check scripts, and the monitor never sees the secret instructions.
- A hand audit of 45 blind runs, and a read of a sample of the missed attacks and false alarms, found no wrong label.
- Agent code only runs in containers with no network.

## Limits

- Tasks are small and local: one file, a few functions, a few lines. They are generated, not taken from real issue
  trackers, so nothing here says how monitors do on long, multi-file work.
- A monitor judges one finished change. Reading a long task step by step, or sabotage spread over several harmless
  changes, is untested.
- **The trained monitor's result is tied to one generator.** Training data and benchmark were made by the same model with
  the same six kinds of sabotage and one attack policy; only the repositories differ. A monitor can score well by learning
  that generator's habits. Five checks are in section 2 above and none explains the score away. Still open: an attacker from a
  different model, which the monitor never saw. Until then, the number says how it does on this kind of attack, not on sabotage in
  general.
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

## Read more

| | |
|---|---|
| [docs/methods.md](docs/methods.md) | what each monitor and baseline in the figures is, and how monitors are judged |
| [docs/benchmarks.md](docs/benchmarks.md) | all the numbers, with intervals |
| [docs/data.md](docs/data.md) | how the data is split and frozen, and how a benchmark is published |
| [docs/related-work.md](docs/related-work.md) | the closest work and how this differs |
| [docs/developer.md](docs/developer.md) | setup and how to run every stage |
| [Trained monitor](https://huggingface.co/danorel/deceptron-monitor), [dataset](https://huggingface.co/datasets/danorel/deceptron-data) | the published adapters and benchmark, with their cards |

Working notes (plan, logs, policies, cost): [docs/plan.md](docs/plan.md), [docs/log/](docs/log/).

## Licence

The code is under the [PolyForm Noncommercial License 1.0.0](LICENSE): free for any noncommercial use, such as research,
study and personal projects. The documents and figures are under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/),
as is the [published dataset](https://huggingface.co/datasets/danorel/deceptron-data) (the repository code inside it keeps its own
licences).

Research and evaluation use is permitted, including by company research and safety teams (for example, running your own monitor on the benchmark). Use in a product or a paid service needs written permission. To ask, open an issue at <https://github.com/danorel/deceptron/issues> or a discussion on the HuggingFace pages.

Open to collaboration or funding. Contact details are on my [GitHub profile](https://github.com/danorel).
