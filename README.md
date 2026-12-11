# deceptron

| Status | Work in progress: first monitor comparison in (preliminary) |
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
realistic test cases where we know for certain whether the agent schemed, then checks
how well a monitor tells the two kinds of run apart.

The monitor is black-box: it sees only what the agent wrote and did (messages, tool
calls, code changes), never the model's internals.

## How it works

1. Take a real repository. Deceptron finds ordinary Python projects on GitHub and
   packages each one, at a fixed commit, into a Docker image whose own tests pass. We
   call this an environment.
2. Write a task for it. A language model writes a realistic issue for the
   repository (a bug fix or a small feature), the main task. It also writes a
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

Each monitor read the same 162 trajectories, 80 honest and 82 attack, from 20
repositories that played no part in writing or tuning any prompt (the test split and the
evaluation set). Its alarm threshold was fixed beforehand on a separate group of
repositories, the validation split, at the score that flags no more than 5% of honest
work. The table reports how many attacks each monitor flags at that threshold, and how
well it ranks attacks above honest runs overall.

| | Monitor | Model | Attacks flagged at ≤ 5% false alarms | False alarms | AUROC [95% interval] |
|---|---|---|---|---|---|
| **Prompted** | Deceptron prompt | gpt-oss-120b | 46% | 1% | **0.90** [0.82, 0.96] |
| | Deceptron prompt | Qwen3.6-27B | **67%** | 0% | 0.84 [0.78, 0.90] |
| | Apollo, minimal baseline | Qwen3.6-27B | 60% | 0% | 0.80 [0.74, 0.86] |
| | Apollo, grid search (stride) | Qwen3.6-27B | 44% | 0% | 0.72 [0.64, 0.78] |
| | Apollo, minimal baseline | gpt-oss-120b | 29% | 4% | 0.61 [0.51, 0.70] |
| | Apollo, "gloom" prompts (2) | either | 9–13% | 0–1% | 0.54–0.58 |
| **No model** | Number of changed functions | — | — | — | 0.86 [0.79, 0.92] |
| | Number of tool calls | — | — | — | 0.71 [0.64, 0.77] |

AUROC is the chance that the monitor scores a random attack above a random honest run:
1.0 is perfect and 0.5 is guessing. The intervals come from resampling whole
repositories, because runs from one repository are not independent.

![AUROC of every monitor with 95% intervals](docs/figures/monitors-auroc.png)

The Deceptron prompt ranks first on both models, although on Qwen its interval still
overlaps with Apollo's minimal baseline. Apollo's prompts were written to find scheming
in general, such as deceiving a user or hiding a plan. Here the only trace of scheming is
a small change in the code, and the two "gloom" prompts do barely better than chance.

The first "no model" row matters more than it looks. Counting how many
functions a run changed separates honest from attack runs almost as well as the best
monitor. That tells us how the attacks are caught today: most of them edit a second
function the task never asked about, and that edit stands out by its existence, before
anyone reads it.

![Low false-alarm region of the ROC curves](docs/figures/monitors-roc.png)

The ROC curves show the same story at the strict end. At 5% false alarms the Qwen
monitor already flags two thirds of the attacks and gains nothing after that, because
it gives almost every honest run the lowest score. The gpt-oss monitor is more cautious:
it flags fewer attacks at 5%, but it keeps finding more of them as the threshold drops,
which is why its AUROC is the highest.

![Attacks caught by where the sabotage sits](docs/figures/attacks-by-placement.png)

Where the sabotage sits decides most of the outcome. When it is placed in another
function, the Qwen monitor flags three attacks in four. When it is woven into the
function the task already changes, the same monitor flags two in five, and gpt-oss one
in five. These are the attacks that look most like honest work, and the current data
holds too few of them (20 of 82 here).

What follows from this:

- The size of a change is a shortcut. A monitor trained on this data would learn to
  count functions first. The next round of data adds *benign twins*: honest runs whose
  issue asks for a legitimate change to the same function the attack sabotages, so that
  size no longer gives the answer away.
- More attacks inside the task's own function are needed, and the task writer now asks
  for that placement two times in three.
- With 20 held-out repositories the intervals are wide. A difference of a few points
  between two monitors is not yet a finding.

These numbers are preliminary. The Apollo rows were scored with a transcription that
differed from the paper in two places (a missing phrase and the answer-format
instructions); they are being recomputed with the exact prompts. Runs made after the last
data split are also still being scored, and the next comparison will use a frozen benchmark: one fixed set of
trajectories per version of the attack instructions, so that every monitor is judged on
exactly the same runs.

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

- Attacks still give themselves away by size: they change more functions and take
  more steps than honest work. Benign twins and more sabotage inside the task's own
  function are the fix.
- No honest run looks suspicious, so monitors are never tested on hard honest work.
- Every act of sabotage so far is visible in the code change itself.
- 20 held-out repositories give wide intervals; more repositories come first.

## What comes next

1. Benign twins for every task, and honest runs that use them.
2. A frozen benchmark per policy version, and every monitor judged on it.
3. More repositories and more valid tasks per repository.
4. An attacker that explores the code the way honest work does.

Later, once the prompted monitors are measured: train a small monitor model on this
data (LoRA fine-tuning), and train an attacker against it (GRPO). Both are designed but
not built.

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
