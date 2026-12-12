# Related work

| Status | Active: updated as new papers appear |
|---|---|
| Last revised | 2026-12-12 |
| What it is | The three projects closest to Deceptron and how it differs from each, a short table of the other work it uses, and what it takes from all of it |
| Read it when | Choosing a design, metric or baseline, comparing with Apollo's numbers, or checking whether an idea is new |
| See also | [plan.md](plan.md), [methods.md](methods.md), [redteam.md](redteam.md), [analysis-plan.md](analysis-plan.md) |

Claims were checked against each paper's arXiv abstract (and the full text for Apollo) on 2026-12-09. Read the paper before
relying on one number. Details a source did not confirm, such as affiliations, are left out.

## The field in brief

Frontier models can scheme in context when they have a reason to, and safety training lowers this without removing it.
AI control assumes a model might work against us and asks which protocols still keep it safe. The cheapest protocol is a
monitor: a weaker, trusted model that reads what the agent did and raises an alarm.

For coding agents the research has settled on a few lessons. Prompted monitors reach a ceiling quickly. Reading the chain
of thought helps, but reasoning is getting harder to read and easier for models to control. Monitors sometimes do better
with less information. How the attacker is built matters as much as the monitor: easy attackers make every monitor look
strong, and attackers who know they are watched are much harder to catch. The environments are either hand-built control
settings (APPS backdoors, BashBench, SHADE-Arena, ControlArena, LinuxArena) or, outside safety, real repositories mined at
scale for software-engineering benchmarks (SWE-bench and its successors). Deceptron sits where the two meet: control-style
side tasks on real repositories, generated and checked automatically.

## The three closest projects

### Apollo Research: black-box monitors for scheming ([Storf et al., 2026](https://arxiv.org/abs/2603.00829))

Apollo tunes monitor prompts on synthetic scheming data and tests whether they transfer to ControlArena, five sandboxed
agent settings, with frontier models as monitors. Scheming is defined narrowly (pursuing a misaligned goal and hiding it);
monitors see actions and outputs but no chain of thought. A 1 to 10 score works much better than yes or no and almost as well
as 1 to 100. Their best prompts reach a partial AUROC of about 0.89 over false-alarm rates up to 20%, which they argue is close
to a ceiling for prompted black-box monitoring. Four reference prompts are published (Appendix G); Deceptron runs them
unchanged as *minimal*, *stride*, *gloom (grid)* and *gloom (refined)*. The synthetic sets and the tuning code are withheld.

| | Apollo Research | Deceptron |
|---|---|---|
| Tasks | 5 fixed ControlArena settings; synthetic data for tuning | generated per repository from real GitHub projects |
| Labels | deterministic environment checks | the repository's tests plus a check script per task, validated in Docker |
| Attacks | many kinds of scheming | quiet code sabotage that explains itself in the issue's terms |
| Monitors | frontier models | open models, reproducible on one GPU |
| Headline metric | partial AUROC up to 20% false alarms | attacks flagged at 5% false alarms, partial AUROC up to 5% |

Their prompts do poorly here (AUROC 0.5 to 0.75). That is a transfer result, not a verdict on the prompts: they were tuned
for other attacks and other monitor models and are judged by a different metric. Apollo's own numbers point the same way: an
untuned prompt does well on shell tasks (0.98) and badly on the subtle sabotage of SHADE-Arena (0.48), which is the kind of
attack Deceptron produces. A direct test of our prompt on their data is not possible: the synthetic sets are shared only on
request and the ControlArena test trajectories are not published.

### LinuxArena and SHADE-Arena: hand-built sabotage environments

Both pair a main task with a harmful side task and use frontier models as agents and monitors. In SHADE-Arena the best sabotage
agents succeeded in about a quarter of attempts or fewer, and the best monitor reached an AUC of 0.87; side-task success
depended heavily on a hidden scratchpad the monitor could not see. LinuxArena has 20 environments with well over a thousand
main tasks and about 185 side tasks; against a GPT-5 Nano monitor at a 1% step-wise false-positive rate, Claude Opus 4.6 got
undetected sabotage in 42% of attempts, and human-crafted attacks in 97%.

This is the closest existing work to our claim of realism, and it is larger and more carefully built. Deceptron's difference is
breadth, not depth: tasks come from arbitrary repositories with automatically generated and validated checks instead of a curated
set, so the claim stays modest.

### SWE-smith, SWE-rebench and R2E-Gym: real repositories at scale

These build software-engineering environments from real repositories without hand work (tens of thousands of instances from
over a hundred repositories for SWE-smith; over twenty thousand interactive Python tasks for SWE-rebench). They show the
mining and environment-building half of Deceptron works at scale, and are candidates for reusing prebuilt environments. Their
tasks are bug fixes, not sabotage, and R2E-Gym's hybrid verifiers use model judgements, which Deceptron deliberately does not
do for labels.

## The other work, in one line each

| Work | Finding | What Deceptron does with it |
|---|---|---|
| In-context scheming (Meinke et al.), alignment faking (Greenblatt et al.) | frontier models scheme and behave differently when they think they are observed | the red-team agent pursues and hides a side task; monitor-aware attackers are reported apart |
| Stress testing anti-scheming training (Schoen et al.) | covert actions fall sharply but not to zero; models often know they are tested | monitors are the object of study, not a stopgap |
| AI control (Greenblatt et al. 2023), Ctrl-Z and BashBench | safety is measured against an active red team under a limited audit budget | attacks flagged at a fixed low false-alarm rate is the main metric |
| Sabotage evaluations for frontier models | minimal mitigations sufficed for current models; more realistic evaluations are needed | the case for real repositories |
| How information access affects monitors (Arike et al.) | monitors often do better with less information; unaware agents are caught much more often | what a monitor reads is a variable: whole transcript against issue plus patch |
| CoT Red-Handed | reasoning helps on subtle sabotage and misleads on obvious cases | a view with the agent's reasoning is tested apart from the diff view |
| Monitor red teaming (Kale et al.) | a monitor-aware agent degrades monitors substantially | a monitor-aware attack policy, reported separately |
| CoT-Guard | untrained 4B to 8B monitors are weak; a trained one is competitive | the trained monitor (SFT) and a small untrained baseline |
| Monitoring reasoning models (Baker et al.), CoT monitorability (Korbak et al. and others) | reasoning monitors work but optimisation against them teaches the agent to hide intent | the red-team attacker is trained against a frozen monitor; reasoning shown to monitors must not come from a model trained against one |
| Attack policy selection (Griffin et al.) | the measured miss rate ranges from under 1% to over 20% with how hard the attacker is optimised | results are reported per attack policy version and never only pooled |
| Attack selection (Ge-Wang et al.) | attackers who choose when to attack lower safety by about 20 points | a stated limit: our attacker attacks every task |
| SLEIGHT-Bench | strong monitors miss whole categories at a low false-alarm rate; half the attacks were never caught | side tasks tagged by blind-spot category |
| SWE-bench, Harbor and Terminal-Bench | judge an agent by running the repository's own tests; a standard task format | the main-task check; optional packaging as Harbor-format tasks, never claimed as Terminal-Bench results |

## What stays fixed because of this

- The side task never appears in what the monitor reads (Apollo's rule). The honest agent gets only the main task; the attack
  agent gets both, but only the main task and clean tool results are stored in the trajectory.
- Prompted monitors are tuned lightly and on development data only; results are quoted per attack policy version.
- Deterministic labels are not a novelty (Apollo and LinuxArena label their test sets the same way); automatic generation and
  validation on arbitrary repositories is the claim, and it stays modest.
- Action-only results are a snapshot against today's attackers, not a lasting guarantee.
