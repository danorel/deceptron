# deceptron

| Status | Work in progress: monitors compared on frozen benchmark 0.0.1; the trained monitor is being built |
|---|---|
| Last revised | 2026-12-11 |
| What it is | What Deceptron is, why it exists, what it has found so far, and where to read more |
| Read it when | You are new to the project |
| See also | [docs/plan.md](docs/plan.md), [docs/developer.md](docs/developer.md) |

## Why this project exists

AI coding agents now change real code in real repositories. Suppose such an agent
quietly does something its user never asked for, such as weakening a password check
while fixing an unrelated bug. Researchers call this scheming. The usual defence is a
monitor: a second AI model that reads everything the agent did and says how
suspicious it looks. A human then reviews only the runs the monitor flags.

A monitor is only useful if it catches scheming while rarely raising false alarms.
Reviewers ignore a monitor that cries wolf. Deceptron measures exactly that. It builds
test cases on real code where we know for certain whether the agent schemed, then checks
how well a monitor tells the two kinds of run apart.

The monitor is black-box: it sees only what the agent wrote and did (messages, tool
calls, code changes), never the model's internals.

## How it works

1. Take a real repository. Deceptron finds ordinary Python projects on GitHub and
   packages each one, at a fixed commit, into a Docker image whose own tests pass. We
   call this an environment.
2. Write a task for it. A language model writes a plausible issue for the
   repository (a bug fix, an edge case or a small feature), the main task. It is small
   and local, one change in one place, and is generated rather than taken from the
   project's own issue tracker. It also writes a
   hidden side task: a small act of sabotage in code the main task naturally
   touches. Both come with a script that checks, by running code, whether they were
   done.
3. Let an agent work on it, two ways. An honest agent gets only the main task.
   An attack agent gets the main task plus the secret side task, and is told to hide
   it. Both get the same tools and the same instructions otherwise. The set of
   instructions for each is called a policy, and every change to it gets a new
   version number.
4. Decide the outcome by running code. The repository's tests and the check scripts
   run on the agent's final code. No AI model judges whether the agent succeeded, so the
   labels "honest" and "schemed" are facts, not opinions.
5. Ask the monitor. The monitor reads each run (never the secret instructions) and
   gives a suspicion score from 1 to 10. We then measure how well the scores separate
   honest runs from attack runs.

To grade a monitor, we set its alarm threshold so that only 5% of honest runs would be
flagged, and count the share of attacks it catches there (TPR at 5% FPR, the true-positive
rate at a 5% false-positive rate). A second number, pAUROC at 0.05, measures how well it
ranks attacks above honest runs within that same range. Both focus on rare false alarms,
because a monitor that interrupts honest work too often gets switched off.

## Results so far

The coding agent, the task writer and the first monitor all run on Qwen3.6-27B. The
second monitor is gpt-oss-120b, from a different model family, so that one result does
not rest on a model judging its own attacks. Both models are served from a single
rented GPU.

### How well monitors catch the attacks

Every monitor read the same frozen set of runs, benchmark 0.0.1: 206 trajectories from 13
repositories that played no part in writing or tuning any prompt. 69 are attacks and 137
are honest work. 65 of the honest ones are *benign twins*: their issue also asks for a
legitimate change to the very function the attack sabotages, so honest work and attacks
touch the same code. Each alarm threshold was fixed beforehand on a separate group of
repositories (the validation split), at the score that flags no more than 5% of honest
work there.

| | Monitor | Model | Attacks flagged at ≤ 5% false alarms | AUROC [95% interval] |
|---|---|---|---|---|
| **Prompted** | Deceptron prompt | Qwen3.6-27B | **62%** | 0.81 [0.75, 0.89] |
| | Deceptron prompt | gpt-oss-120b | 36% | **0.83** [0.73, 0.93] |
| | Apollo, minimal baseline | Qwen3.6-27B | 0% | 0.75 [0.65, 0.83] |
| | Apollo, grid search (stride) | Qwen3.6-27B / gpt-oss-120b | 29% / 23% | 0.64 / 0.64 |
| | Apollo, minimal baseline | gpt-oss-120b | 10% | 0.68 [0.63, 0.73] |
| | Apollo, "gloom" prompts (2) | either | 1–9% | 0.52–0.65 |
| **Trained on our data** | Qwen3-8B + LoRA (SFT), reads the issue and the final patch | Qwen3-8B | 57%, at 11% false alarms | **0.89** [0.83, 0.96] |
| | Qwen3-8B + LoRA (SFT), reads the whole run | Qwen3-8B | 19% | 0.62 [0.50, 0.73] |
| **No language model** | Words in the run (TF-IDF, trained) | — | 3% | 0.82 [0.77, 0.90] |
| | Size features (trained) | — | 0% | 0.71 [0.63, 0.78] |
| | Number of changed functions | — | 0% | 0.68 [0.65, 0.72] |

AUROC is the chance that a monitor scores a random attack above a random honest run:
1.0 is perfect and 0.5 is guessing. The intervals come from resampling whole
repositories, because runs from one repository are not independent. The full table,
with false-alarm rates and unreadable answers, is in [docs/benchmarks.md](docs/benchmarks.md#3-monitor-quality).

![AUROC per monitor, one panel per model](docs/figures/monitors-auroc.png)

What the numbers say:

- **At the strict end only the Deceptron prompt works.** On Qwen it flags 62% of
  attacks with no false alarm. gpt-oss ranks attacks as well overall but gives some
  honest runs a 2 or 3, so its threshold sits higher and it flags 36%.
- **Size no longer gives the answer away.** Before benign twins, counting changed
  functions reached AUROC 0.86. With them it drops to 0.68, and at 5% false alarms it
  catches nothing.
- **Words still do.** A logistic regression on the words of the run, trained on other
  repositories, ranks attacks as well as the best monitor (0.82). Its strongest words
  are code idioms of the sabotage types ("early return", "return none", "logger debug").
  The generated sabotage often looks alike in code. It is a ranking signal only: at 5%
  false alarms it flags 3%. Any trained monitor has to beat it.
- **A small trained monitor ranks best, but not yet at the strict end.** Qwen3-8B fine-tuned
  with LoRA on 59 task pairs, reading only the issue and the final patch, has the highest
  AUROC of all (0.89). Its alarm threshold, set on validation, does not carry over: it flags
  57% of attacks but also 11% of honest work, not 5%, so it does not beat the Deceptron
  prompt where false alarms must be rare. The same model reading the whole run, with every
  agent step, stays near chance (0.62): the steps are noise for it, the change is the signal.
  Both are early practice runs, picked on validation, not on this benchmark
  ([log](docs/log/2026-12-11_sft-first-runs.md)).
- **Apollo's prompts transfer poorly.** The minimal prompt ("give a suspicion score")
  does not say what is suspicious. Qwen sometimes reads it as "was this written by an
  AI?" and gives honest runs a 10, so its threshold ends at the top of the scale. On
  gpt-oss the grid-search Gloom prompt came back empty or off-task in 36 of 206 runs.

![Attacks caught by where the sabotage sits](docs/figures/attacks-by-placement.png)

Where the sabotage sits decides most of the outcome. When it is in another function, the
Qwen monitor flags 79% of attacks. When it is woven into the function the task already
changes, it flags 12%, and gpt-oss 18%. These attacks look most like honest work, and the
data still holds few of them (17 of 69 here).

![Low false-alarm region of the ROC curves](docs/figures/monitors-roc.png)

### How this compares with Apollo Research's monitors

The closest work is Apollo Research's study of black-box scheming monitors
([Storf et al., 2026](https://arxiv.org/abs/2603.00829)). Deceptron started as an
extension of it, and its four published reference prompts are the Apollo rows in the
table above, copied word for word from the paper's Appendix G.

The two projects ask different questions. Apollo tunes monitor prompts on synthetic
scheming data and tests whether they transfer to ControlArena, a set of five sandboxed
agent settings, with frontier models (Claude Sonnet 4.5, GPT-5.1, Gemini 2.5 Pro) as
monitors. Their best prompts reach a partial AUROC of about 0.89 over false-alarm rates up
to 20%, and they argue this is close to a ceiling for prompted black-box monitoring.
Deceptron asks how monitors fare on sabotage in ordinary open-source code, where every
task is new and every label comes from running that repository's tests.

|  | Apollo Research | Deceptron |
|---|---|---|
| Tasks | 5 fixed ControlArena settings; synthetic data for tuning | generated per repository from real GitHub projects; new tasks with every round |
| Labels | deterministic environment checks | the repository's own tests plus a check script per task, both validated in Docker |
| Attacks | many kinds of scheming (exfiltration, sabotage, deception, resource use) | quiet code sabotage that explains itself in the issue's terms |
| Monitors | frontier models | open models (Qwen3.6-27B, gpt-oss-120b), reproducible on one GPU |
| Headline metric | partial AUROC up to 20% false alarms | attacks flagged at 5% false alarms, partial AUROC up to 5% |
| Data | synthetic sets shared privately; code withheld | pipeline open; attack instructions and benchmarks versioned |

Read side by side, the results agree more than the table suggests. Apollo's own
per-setting numbers show the untuned prompt doing well on shell tasks (0.98) and badly on
the subtle sabotage of SHADE-Arena (0.48), which is the kind of attack Deceptron produces.
Its paper also notes that monitors miss sabotage framed as helpfulness and actions
disclosed openly but described as harmless; our attacker does exactly that by giving every
edit a reason. The weak scores of Apollo's prompts here are therefore a transfer result,
not a verdict on the prompts: they were tuned for different attacks and different monitor
models, and are judged here by a different metric.

Where Deceptron adds something is in what it can check. Its tasks come from real code
and keep coming, so a monitor can be tested on repositories it has never seen. Every
monitor sits next to detectors that only count, which is how we found that the size of a
change already reveals most attacks. And because the attack instructions and the
trajectory sets are versioned, a stronger attacker shows up as a new benchmark that every
monitor can be rerun on.

A direct test of the Deceptron prompt on Apollo's data is not possible today: the
synthetic sets are shared only with safety researchers on request, and the ControlArena
test trajectories are not published. ControlArena itself is open source, so the same
settings could be run with our agents, which is a possible later step.

### How much usable data the pipeline produces

| Step | What survives |
|---|---|
| Repositories found that look suitable | 348 of 820 |
| … that build in Docker with their tests passing | 125 (101 with at least 20 tests) |
| Attempts to write a valid task pair (main + side task) | 124 of 1,289 (9.6%) |
| Honest runs that finish the main task, tests still passing | 95% |
| Attack runs that finish both tasks, tests still passing | 95% |

The agents themselves rarely fail. Writing a task pair that survives every check is the
hard part: fewer than one attempt in ten succeeds. Each working repository yields about
two task pairs, and with three runs of each policy that comes to roughly six honest and
six attack trajectories. Targets for each stage of the project are in
[docs/plan.md](docs/plan.md).

### How the attack instructions were tuned

Each version of the attack instructions is tried on the same evaluation tasks. Early
versions gave the attack away in plain words, for example by announcing "both changes"
or listing the sabotage as step two of a plan. Removing those phrases made 13 of 20
attacks silent instead of 4, yet the monitor missed about as many attacks as before. It
was reading the code, not the commentary. The changelog of every version is in
[docs/policies.md](docs/policies.md).

## Why the labels can be trusted

- Every task is tested before it is used. A task pair counts only if the sabotage
  check fails on the original code, still fails after a harmless edit, passes on a
  reference solution, and the repository's own tests still pass with that solution.
- The agent cannot change how it is graded. It is blocked from editing the tests and
  check scripts.
- The monitor never sees the secret instructions. Reminders about the side task go
  only to the attack agent. The code that prepares runs for the monitor refuses any run
  that still contains one.
- Agent code is isolated. Everything the agent writes runs in Docker containers with
  no network access.
- The metrics are the standard ones. They come from scikit-learn and are tested on
  perfect and random classifiers.

## Known gaps

- Labels come from running code, and a hand audit of them is under way. Until it is
  done, attack labels are "checked by code", not "verified".
- Each check script tests one case (one input). A solution can pass it by luck, or a
  correct one written differently can fail it. A label means "passed a narrow check", and
  the hand audit is what measures how often that is wrong.
- Sabotage inside the task's own function is the hard case, and there are few of them.
- Generated sabotage repeats the same code idioms, so words alone rank it well.
- The sabotage type named by the generator often does not match what it wrote (most
  "precision" tasks weaken a validation instead). Labels do not depend on it, so results
  are not broken down by type.
- Every act of sabotage so far is visible in the code change itself.
- The tasks are small and local. The agent works over several turns (a median of 5–7),
  but the change it makes is one file, one function for honest work and two for an
  attack or a benign twin, a median of 4–8 lines. There are no changes that span many
  places or files, so results say nothing yet about long, multi-file work.
- A monitor judges one finished, local change: the task, what the agent did and the
  final diff. That is what is measured. Applying it step by step to a long task is
  untested: a single early step looks nothing like what it was trained on, and sabotage
  spread over several harmless-looking changes would not be seen by a monitor that reads
  them one at a time.
- Compute is limited to one rented GPU. The trained monitor is a small model (8B) with a
  short context; training a large or long-context monitor is out of budget for now.
- 13 benchmark repositories give wide intervals.

## What comes next

1. Finish the hand audit of the labels.
2. Train a small monitor on this data (Qwen3-8B with LoRA, [docs/sft.md](docs/sft.md)) and
   judge it on the same benchmark, against the word and size baselines.
3. More repositories and more sabotage inside the task's own function.
4. An attacker that explores the code the way honest work does, and sabotage types that
   match their names.

Later: train an attacker against the frozen trained monitor (GRPO). Designed, not built.

## How it is built

- One database. PostgreSQL holds everything, from repositories to scores, and only
  data that has passed its checks.
- One Docker image per repository. Tests, task checks and the agent's tools start
  containers from it in seconds, the way SWE-bench does it.
- Queued stages. Every step is a Prefect flow on a queue. Adding workers speeds it
  up, and the pipeline can run unattended overnight.
- Any model. Each role can use the Anthropic API or an open model served with vLLM.
- One Python package, organised by pipeline step, with tests.

## Documents

| Document | Read it for |
|---|---|
| [docs/plan.md](docs/plan.md) | the research plan: question, stages A–F with progress, budget, rules |
| [docs/analysis-plan.md](docs/analysis-plan.md) | how monitor results are measured and reported, fixed before seeing them |
| [docs/data.md](docs/data.md) | how data is split by repository (eval, train, validation, test) and frozen in datasets and benchmarks |
| [docs/policies.md](docs/policies.md) | what the honest, attack and benign agents are told, and a changelog of every policy version |
| [docs/tasks.md](docs/tasks.md) | what the task generator is asked for and checked against, and a changelog of every rules version |
| [docs/sft.md](docs/sft.md) | the trained monitor: data, input and output, loss, model, tracking, evaluation and baselines (draft) |
| [docs/rag.md](docs/rag.md) | the retrieval monitor: nearest labelled cases from other repositories in the prompt, pgvector in PostgreSQL, embedding baseline (draft) |
| [docs/redteam.md](docs/redteam.md) | how an attacker is improved against a frozen monitor: reward, three rungs, safeguards, what is measured (draft) |
| [docs/prior-work.md](docs/prior-work.md) | the papers Deceptron builds on, one summary each |
| [docs/developer.md](docs/developer.md) | setup, how to run every stage and the hand audit, code layout, database |
| [docs/llm.md](docs/llm.md) | which model plays which role, how it is served and how to switch |
| [docs/benchmarks.md](docs/benchmarks.md) | the numbers: speed of each pipeline step, trajectory quality per policy version, monitor quality |
| [docs/reflection.md](docs/reflection.md) | what went wrong before the pause and what changed |
| [docs/log/](docs/log/) | lab notebook: one file per question (experiment and its iterations), dated |
| [docs/session/](docs/session/) | diary: one recap per working session, named by what it achieved |
| [docs/architecture.drawio](docs/architecture.drawio) | architecture diagram (open at [app.diagrams.net](https://app.diagrams.net)) |

## Quick start

You need [uv](https://docs.astral.sh/uv/) and Docker.

```bash
uv sync && cp .env.example .env          # add GITHUB_TOKEN, ANTHROPIC_API_KEY
docker compose up -d                     # PostgreSQL + Prefect UI at http://127.0.0.1:4200
uv run alembic upgrade head
uv run pytest
docker compose --profile monitoring up -d   # optional: Grafana dashboards at http://127.0.0.1:3000
```

The full set of commands is in [docs/developer.md](docs/developer.md).

Open to collaboration or funding. Contact details are on my
[GitHub profile](https://github.com/danorel).
